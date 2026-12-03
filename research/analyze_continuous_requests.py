#!/usr/bin/env python3
"""Analyze request cohorts from four registered continuous-intervention arms."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.util
import json
import math
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOAD_TESTING = ROOT / "load-testing"
ARMS = ("HOLD_1", "UP_1_TO_2", "HOLD_2", "DOWN_2_TO_1")


def _number(value: str, name: str, *, optional: bool = False) -> float | None:
    if value == "" and optional:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name}: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def read_requests(path: Path) -> list[dict]:
    required = {"request_id", "t_start", "t_end", "status", "latency_ms", "error", "censored_at"}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"missing client request columns: {path}")
        rows = list(reader)
    ids = set()
    parsed = []
    for row in rows:
        request_id = row["request_id"]
        if not request_id or request_id in ids:
            raise ValueError("request IDs must be nonempty and unique within each arm")
        ids.add(request_id)
        start = _number(row["t_start"], "t_start")
        end = _number(row["t_end"], "t_end", optional=True)
        latency = _number(row["latency_ms"], "latency_ms", optional=True)
        censored = _number(row["censored_at"], "censored_at", optional=True)
        status = _number(row["status"], "status", optional=True)
        if (end is None) != (censored is not None):
            raise ValueError("request must be completed or explicitly censored")
        if (end is not None and (end < start or latency is None or latency < 0 or status is None)
                or censored is not None and (censored < start or latency is not None)
                or status is not None and (status < 0 or status != int(status))):
            raise ValueError("inconsistent request timing or status")
        parsed.append({"start": start, "end": end, "latency": latency, "censored": censored,
                       "status": status, "error": row["error"]})
    return parsed


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def summarize(rows: list[dict], start: float, end: float, slo_ms: float) -> dict:
    starts = [r for r in rows if start <= r["start"] < end]
    completions = [r for r in rows if r["end"] is not None and start <= r["end"] < end]
    latency = [r["latency"] for r in starts if r["latency"] is not None]
    completed_latency = [r["latency"] for r in completions]
    known = sum(
        (r["latency"] is not None and r["latency"] > slo_ms)
        or (r["censored"] is not None and (r["censored"] - r["start"]) * 1000 > slo_ms)
        for r in starts
    )
    unknown = sum(
        r["censored"] is not None and (r["censored"] - r["start"]) * 1000 <= slo_ms
        for r in starts
    )
    count = len(starts)
    http_errors = sum(r["status"] is not None and r["status"] >= 400 for r in starts)
    transport_errors = sum(r["status"] == 0 for r in starts)
    return {
        "operation_starts": count,
        "operation_completions": len(completions),
        "start_cohort_observed_latency_n": len(latency),
        "start_cohort_p95_ms": _p95(latency),
        "completion_cohort_p95_ms": _p95(completed_latency),
        "http_errors_by_start": http_errors,
        "transport_errors_by_start": transport_errors,
        "observed_error_fraction_of_starts": (http_errors + transport_errors) / count if count else None,
        "timeouts_by_start": sum("timeout" in r["error"].lower() for r in starts),
        "censored_by_start": sum(r["censored"] is not None for r in starts),
        "slo_known_violations": known,
        "slo_unknown_censored": unknown,
        "slo_fraction_lower": known / count if count else None,
        "slo_fraction_upper": (known + unknown) / count if count else None,
    }


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _raw_rows(path: Path, required: set[str]) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"missing raw evidence columns: {path}")
        return list(reader)


def _jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"invalid execution journal {path}:{line_number}") from exc
    if not rows:
        raise ValueError(f"empty execution journal: {path}")
    return rows


def _validate_execution(root: Path, registration: dict) -> dict:
    manifest = json.loads((root / "execution_manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("schema") != "continuous-intervention-execution-v1"
            or manifest.get("status") != "COMPLETE_RESTORED"
            or manifest.get("restore_verified") is not True
            or manifest.get("lock_released") is not True):
        raise ValueError("execution did not complete with verified restoration and lock release")
    if manifest.get("per_pod_request_drain_attribution") != "UNAVAILABLE_NOT_REQUIRED":
        raise ValueError("per-Pod drain attribution status is missing or overstated")
    expected_background = None
    arms = {}
    for arm in ARMS:
        initial, target = {
            "HOLD_1": (1, 1), "UP_1_TO_2": (1, 2),
            "HOLD_2": (2, 2), "DOWN_2_TO_1": (2, 1),
        }[arm]
        journal = _jsonl(root / f"{registration['arms'][arm]}.execution.jsonl")
        initialized = next((row for row in journal if row.get("kind") == "ARM_INITIALIZED"), None)
        started = next((row for row in journal if row.get("kind") == "DRIVER_STARTED"), None)
        requested = next((row for row in journal if row.get("kind") == "ACTION_REQUESTED"), None)
        if not initialized or not started or not requested:
            raise ValueError(f"missing initialization, driver, or action evidence in {arm}")
        inventory = initialized.get("inventory", {})
        focal = inventory.get("deployments", {}).get("frontend", {})
        if (focal.get("desired"), focal.get("ready"), focal.get("physical")) != (initial, initial, initial):
            raise ValueError(f"arm initialization is not physically stable: {arm}")
        if focal.get("pending") or focal.get("terminating"):
            raise ValueError(f"arm initialization contains lifecycle overlap: {arm}")
        background = {
            name: {
                key: item.get(key) for key in (
                    "uid", "template_sha256", "ownership_sha256", "desired", "ready", "physical"
                )
            }
            for name, item in inventory.get("deployments", {}).items()
            if name != "frontend"
        }
        if expected_background is None:
            expected_background = background
        elif background != expected_background:
            raise ValueError("background baseline is not equivalent across arms")
        if (requested.get("from"), requested.get("to")) != (initial, target):
            raise ValueError(f"requested intervention differs from arm registration: {arm}")
        origin = float(started["origin"])
        elapsed = float(requested["epoch"]) + float(started["clock_offset_sec"]) - origin
        if not registration["planned_sec"] <= elapsed <= (
            registration["planned_sec"] + registration["max_lateness_sec"]
        ):
            raise ValueError(f"actual action timestamp missed its registered boundary: {arm}")
        required_kind = "ACTION_HOLD" if initial == target else "ACTION_COMMAND_ACCEPTED"
        accepted = next((row for row in journal if row.get("kind") == required_kind), None)
        if not accepted:
            raise ValueError(f"actual action outcome is not durably accepted: {arm}")
        observations = [row for row in journal if row.get("kind") in ("INVENTORY", "DRAIN_INVENTORY")]
        achieved = None
        lifecycle_rows = 0
        last_unready = None
        requested_epoch = _number(requested.get("epoch"), "action request epoch")
        for row in observations:
            item = row.get("inventory", {}).get("deployments", {}).get("frontend", {})
            lifecycle = row.get("lifecycle")
            if isinstance(lifecycle, dict) and isinstance(lifecycle.get("pods"), list) \
                    and isinstance(lifecycle.get("endpoint_slices"), list):
                lifecycle_rows += 1
            stamp = _number(row.get("inventory", {}).get("observed_epoch"), "inventory observed epoch")
            if stamp < requested_epoch:
                continue
            if (item.get("desired") == target and item.get("ready") == target
                    and item.get("physical") == target and not item.get("pending")
                    and not item.get("terminating")):
                if achieved is None:
                    achieved = stamp
            elif achieved is None:
                last_unready = stamp
        if achieved is None:
            raise ValueError(f"target replica state was never physically observed: {arm}")
        if lifecycle_rows == 0:
            raise ValueError(f"Pod/EndpointSlice lifecycle evidence is absent: {arm}")
        if not any(row.get("kind") == "ARM_COLLECTED" for row in journal):
            raise ValueError(f"artifact collection was not durably committed: {arm}")
        arms[arm] = {
            "initial_replicas": initial, "target_replicas": target,
            "actual_action_elapsed_sec": elapsed,
            "action_requested_epoch_controller": requested_epoch,
            "action_accepted_epoch_controller": accepted.get("epoch"),
            "first_observed_target_ready_epoch_controller": achieved,
            "observed_ready_delay_sec": achieved - requested_epoch,
            "last_observed_not_ready_delay_sec": (
                last_unready - requested_epoch if last_unready is not None else None
            ),
            "readiness_delay_interpretation": (
                "first observed target state; polling does not prove first attainment between samples"
            ),
            "lifecycle_observation_count": lifecycle_rows,
            "target_physically_observed": True,
        }
    return {
        "manifest_status": manifest["status"],
        "restore_verified": True,
        "lock_released": True,
        "baseline_equivalent_across_arms": True,
        "arms": arms,
        "per_pod_request_drain_attribution": "UNAVAILABLE; EndpointSlice removal is not treated as proof of drain",
    }


def _sampled_physical_pod_seconds(journal: list[dict], start: float, end: float) -> dict:
    samples = []
    for row in journal:
        if row.get("kind") != "INVENTORY":
            continue
        inventory = row.get("inventory", {})
        stamp = _number(inventory.get("observed_epoch"), "inventory observed epoch")
        count = inventory.get("physical_total")
        if type(count) is not int or count < 0:
            raise ValueError("invalid physical pod count")
        if start <= stamp <= end:
            samples.append((stamp, count))
    samples.sort()
    if any(a[0] == b[0] for a, b in zip(samples, samples[1:])):
        raise ValueError("duplicate physical inventory timestamps")
    covered = sum(b[0] - a[0] for a, b in zip(samples, samples[1:]))
    estimate = sum((b[0] - a[0]) * a[1] for a, b in zip(samples, samples[1:]))
    return {
        "left_step_estimate": estimate if covered else None,
        "covered_sec": covered,
        "period_sec": end - start,
        "sample_count": len(samples),
        "method": "left-step interpolation only between observed samples; not exact Pod-seconds",
    }


def _cpu_summary(path: Path, origin: float, intervals: dict) -> dict:
    if not path.is_file():
        return {"status": "UNAVAILABLE", "reason": "node_metrics.csv absent"}
    rows = _raw_rows(path, {"timestamp", "service", "cpu_cores", "cpu_throttle_ratio"})
    result = {}
    for name, (start, end) in intervals.items():
        values = {"cpu_cores": [], "cpu_throttle_ratio": []}
        for row in rows:
            timestamp = _number(row["timestamp"], "node timestamp")
            if row["service"] != "frontend" or not origin + start <= timestamp < origin + end:
                continue
            for key in values:
                value = _number(row[key], key, optional=True)
                if value is not None:
                    values[key].append(value)
        result[name] = {key: {"sample_count": len(items),
                              "sample_mean": sum(items) / len(items) if items else None}
                        for key, items in values.items()}
    return {"status": "AVAILABLE_SAMPLES", "intervals": result,
            "interpretation": "sample means, not time-weighted or causal estimates"}


def analyze(root: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError(output)
    registration = json.loads((root / "registration.json").read_text(encoding="utf-8"))
    if registration.get("schema") != "continuous-intervention-registration-v1":
        raise ValueError("invalid registration schema")
    if set(registration["arms"]) != set(ARMS):
        raise ValueError("registration must include exactly four arms")
    scenario = registration["scenario"]
    if scenario not in ("nhpp", "mmpp", "onoff", "pareto"):
        raise ValueError("unknown scenario")
    duration = int(registration["duration_sec"])
    boundary = int(registration["planned_sec"])
    stable = int(registration["stable_offset_sec"])
    slo = float(registration["slo_ms"])
    if not 0 <= boundary < boundary + 120 <= boundary + stable < duration or slo <= 0:
        raise ValueError("invalid planned response intervals or SLO")
    sources = registration["source_sha256"]
    for name, expected in sources.items():
        path = ROOT / name
        if not path.is_file() or _sha(path) != expected:
            raise ValueError(f"registered execution source mismatch: {name}")
    sys.path.insert(0, str(LOAD_TESTING))
    arrival = importlib.import_module("arrival_models")
    config = importlib.import_module(f"scenarios.{scenario}").CONFIG
    trace = arrival.build_trace(arrival.scaled_config(config, registration["load_multiplier"]),
                                duration, int(registration["seed"]))
    if arrival.trace_identity(trace) != registration["trace_identity"]:
        raise ValueError("registered trace does not match canonical generator")
    with tempfile.TemporaryDirectory() as temp:
        arrival.write_trace(trace, temp)
        expected_arrivals = (Path(temp) / "arrival_trace.csv").read_bytes()
        expected_rate = (Path(temp) / "designed_rate.csv").read_bytes()
    spec = importlib.util.spec_from_file_location(
        "continuous_cross_scenario_validator", LOAD_TESTING / "cross_scenario_live_executor.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load session emission validator")
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)

    execution_validation = _validate_execution(root, registration)
    metrics = {}
    for arm in ARMS:
        directory = root / registration["arms"][arm]
        if directory.resolve().parent != root.resolve():
            raise ValueError("each arm directory must be a direct child of the input directory")
        marker = json.loads((directory / "driver_started.json").read_text(encoding="utf-8"))
        driver = json.loads((directory / "driver_report.json").read_text(encoding="utf-8"))
        health = json.loads((directory / "latest_health.json").read_text(encoding="utf-8"))
        if (marker["trace_sha256"] != registration["trace_identity"]
                or marker["scenario"] != scenario or marker["seed"] != registration["seed"]
                or driver["scenario"] != scenario or driver["seed"] != registration["seed"]
                or driver["duration"] != duration
                or driver["trace_start_epoch"] != marker["trace_start_epoch"]):
            raise ValueError(f"driver identity mismatch in {arm}")
        if ((directory / "arrival_trace.csv").read_bytes() != expected_arrivals
                or (directory / "designed_rate.csv").read_bytes() != expected_rate):
            raise ValueError(f"executed trace serialization differs from registration in {arm}")
        if (driver["planned"] != len(trace["events"])
                or driver["planned"] != driver["started"] + driver["dropped"]
                or driver["started"] != driver["completed"] + driver["failed"] + driver["unfinished"]
                or driver.get("execution_logging_error")):
            raise ValueError(f"driver conservation failed in {arm}")
        if (
            health.get("schema") != "continuous-loadgen-health-v1"
            or health.get("status") != "STOPPED_VERIFIED"
            or health.get("recorder_closed") is not True
            or health.get("requests_started") != driver.get("requests_started")
            or health.get("requests_completed") != driver.get("requests_completed")
            or health.get("sessions_started") != driver.get("started")
            or health.get("sessions_completed") != driver.get("completed")
        ):
            raise ValueError(f"driver health contract mismatch in {arm}")
        origin = float(marker["trace_start_epoch"])
        requests = read_requests(directory / "client_requests.csv")
        raw_requests = _raw_rows(directory / "client_requests.csv", {"session_id", "request_id", "t_start"})
        sessions = _raw_rows(directory / "sessions.csv", {
            "session_id", "scheduled_ts", "actual_start_ts", "planned_size", "actual_size",
            "dropped", "kind", "source", "planned_requests", "lag_ms", "outcome", "censored_at",
        })
        session_counts = validator.validate_session_emission(
            {"scenario": scenario, "seed": registration["seed"]},
            trace, sessions, raw_requests, driver, origin,
        )
        request_counts = {
            "requests_started": len(requests),
            "requests_completed": sum(row["end"] is not None for row in requests),
            "request_censored": sum(row["censored"] is not None for row in requests),
        }
        if any(driver.get(key) != value for key, value in request_counts.items()):
            raise ValueError(f"driver/request operation conservation failed in {arm}")
        intervals = {f"first_{seconds}s": (boundary, boundary + seconds)
                     for seconds in (10, 30, 60, 120)}
        intervals["pretreatment"] = (0, boundary)
        intervals["recovered_planned"] = (boundary + stable, duration)
        intervals["full_period"] = (0, duration)
        journal = _jsonl(root / f"{registration['arms'][arm]}.execution.jsonl")
        offset = float(next(row for row in journal if row.get("kind") == "DRIVER_STARTED")["clock_offset_sec"])
        metrics[arm] = {
            "driver_dropped": driver["dropped"],
            "driver_unfinished_sessions": driver["unfinished"],
            "session_conservation": session_counts,
            "request_conservation": request_counts,
            "physical_pod_seconds": _sampled_physical_pod_seconds(
                journal, origin - offset, origin - offset + duration,
            ),
            "frontend_cpu": _cpu_summary(directory / "node_metrics.csv", origin, intervals),
            "intervals": {
                name: summarize(requests, origin + start, origin + end, slo)
                for name, (start, end) in intervals.items()
            },
        }
    comparisons = {}
    additional_comparisons = {}
    for name, control, intervention in (
        ("up_vs_hold_1", "HOLD_1", "UP_1_TO_2"),
        ("down_vs_hold_2", "HOLD_2", "DOWN_2_TO_1"),
    ):
        comparisons[name] = {}
        additional_comparisons[name] = {}
        for interval in metrics[control]["intervals"]:
            a = metrics[intervention]["intervals"][interval]["start_cohort_p95_ms"]
            b = metrics[control]["intervals"][interval]["start_cohort_p95_ms"]
            comparisons[name][interval] = None if a is None or b is None else a - b
            additional_comparisons[name][interval] = {}
            for key in ("observed_error_fraction_of_starts", "slo_fraction_lower", "slo_fraction_upper"):
                a = metrics[intervention]["intervals"][interval][key]
                b = metrics[control]["intervals"][interval][key]
                additional_comparisons[name][interval][key] = None if a is None or b is None else a - b
    result = {
        "schema": "continuous-request-analysis-v1",
        "status": "VALIDATED_ENGINEERING_MEASUREMENT_PILOT",
        "trace_identity": registration["trace_identity"],
        "planned_boundary_sec": boundary,
        "execution_validation": execution_validation,
        "arms": metrics,
        "start_cohort_p95_differences_ms": comparisons,
        "matched_hold_rate_differences": additional_comparisons,
        "limitations": [
            "Recovered interval is defined by planned time, not measured readiness.",
            "A single trace block is engineering evidence and cannot establish statistical power.",
            "Latency is request-level; no window-p95 average is presented as period p95.",
            "Per-Pod request-drain attribution is unavailable; EndpointSlice removal is not proof of complete drain.",
            "Physical Pod-seconds use left-step interpolation over observed samples only.",
        ],
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(analyze(args.input, args.output), indent=2))
