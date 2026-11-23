"""Offline analysis boundary for future matched real-system controller runs.

This module does not launch a workload, operate Kubernetes, or authorize a run.
"""
from __future__ import annotations

import importlib.util
import csv
import json
import math
import sys
from pathlib import Path

from research.analyze_continuous_requests import read_requests, summarize

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from control_oriented_simulator import SERVICES

_spec = importlib.util.spec_from_file_location(
    "cross_scenario_live_executor", ROOT / "load-testing" / "cross_scenario_live_executor.py")
_executor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_executor)

IDENTITY_FIELDS = ("uid", "template_sha256", "ownership_sha256")
COUNT_FIELDS = ("desired", "ready", "physical", "pending", "terminating")


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return float(value)


def _inventory(snapshot, budget, *, stable):
    timestamp = _number(snapshot["observed_epoch"], "inventory timestamp")
    deployments = snapshot["deployments"]
    if not isinstance(deployments, dict) or not set(SERVICES) <= set(deployments):
        raise ValueError("inventory must include all Online Boutique deployments")
    total = 0
    for service, row in deployments.items():
        if any(not isinstance(row.get(k), str) or not row[k] for k in IDENTITY_FIELDS):
            raise ValueError(f"deployment identity missing: {service}")
        if any(type(row.get(k)) is not int or row[k] < 0 for k in COUNT_FIELDS):
            raise ValueError(f"invalid Pod inventory: {service}")
        if row["ready"] + row["pending"] + row["terminating"] > row["physical"]:
            raise ValueError(f"inconsistent physical inventory: {service}")
        if stable and (row["desired"] != row["ready"] or row["ready"] != row["physical"]
                       or row["pending"] or row["terminating"]):
            raise ValueError(f"inventory not restored and stable: {service}")
        total += row["physical"]
    if type(snapshot.get("physical_total")) is not int or snapshot["physical_total"] != total:
        raise ValueError("physical Pod total differs from per-deployment inventory")
    if total > budget:
        raise ValueError("observed physical Pod budget exceeded")
    if deployments["redis-cart"]["desired"] != 1:
        raise ValueError("redis-cart must remain at one replica")
    return timestamp


def _equivalent(left, right, fields):
    return (set(left["deployments"]) == set(right["deployments"])
            and all(all(left["deployments"][s][field] == right["deployments"][s][field]
                        for field in fields) for s in left["deployments"]))


def _client_summary(rows, start, end, slo):
    result = summarize(rows, start, end, slo)
    starts = [r for r in rows if start <= r["start"] < end]
    known = 0
    unknown = 0
    for row in starts:
        if row["latency"] is not None:
            known += int(row["latency"] > slo or
                         ("timeout" in row["error"].lower() and row["latency"] >= slo))
        elif row["censored"] is not None:
            elapsed = (row["censored"] - row["start"]) * 1000
            known += int(elapsed >= slo)
            unknown += int(elapsed < slo)
    result["slo_known_violations"] = known
    result["slo_unknown_censored"] = unknown
    result["slo_fraction_lower"] = known / len(starts) if starts else None
    result["slo_fraction_upper"] = (known + unknown) / len(starts) if starts else None
    result["status"] = "TRAFFIC" if starts else "NO_TRAFFIC"
    return result


def _trace_and_driver(registry, pair, root, execution_id):
    trace, trace_hash, started = _executor._canonical_trace_evidence(registry, pair, root)
    driver = json.loads((root / "driver_report.json").read_text(encoding="utf-8"))
    meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
    sessions = _executor.read_client_rows(root / "sessions.csv")
    requests = _executor.read_client_rows(root / "client_requests.csv")
    duration = pair["trace_identity"]["duration_sec"]
    if (meta.get("scenario") != pair["scenario"] or meta.get("seed") != pair["seed"]
            or meta.get("duration_sec") != duration
            or meta.get("load_multiplier") != pair["load_multiplier"]
            or meta.get("profiling", {}).get("execution_id") != execution_id
            or meta.get("locust_exit_code") != 0
            or driver.get("scenario") != pair["scenario"] or driver.get("seed") != pair["seed"]
            or driver.get("duration") != duration or driver.get("trace_events_total") != len(trace["events"])):
        raise ValueError("profile or execution identity mismatch")
    origin = _number(driver["trace_start_epoch"], "driver origin")
    if (origin != started.get("trace_start_epoch") or meta.get("start") != math.floor(origin)
            or started.get("scenario") != pair["scenario"] or started.get("seed") != pair["seed"]):
        raise ValueError("driver start evidence mismatch")
    required = {"locustfile.py", "arrival_models.py", "collect_metrics.py",
                "run-profile-loadgen.sh", pair["scenario"] + ".py"}
    hashes = meta.get("code_sha256", {})
    if set(hashes) != required:
        raise ValueError("missing loadgen source hashes")
    for name, actual in hashes.items():
        if actual not in [value for path, value in registry["source_hashes"].items()
                          if Path(path).name == name]:
            raise ValueError(f"loadgen source hash mismatch: {name}")
    _executor.validate_session_emission(pair, trace, sessions, requests, driver, origin)
    if (len(requests) != driver.get("requests_started")
            or driver.get("requests_started") != driver.get("requests_completed", 0)
            + driver.get("request_censored", 0)
            or driver.get("dropped") != 0 or driver.get("unfinished") != 0
            or driver.get("request_censored") != sum(bool(r.get("censored_at")) for r in requests)):
        raise ValueError("driver and request counters do not reconcile or workload was dropped")
    return trace_hash, origin, read_requests(root / "client_requests.csv"), len(trace["events"])


def _cpu_request_seconds(path, services, start, end, gap, offset, uncertainty):
    if offset is None or uncertainty is None:
        return {"status": "UNAVAILABLE", "reason": "Prometheus clock offset or uncertainty not verified"}
    offset = _number(offset, "Prometheus clock offset")
    if _number(uncertainty, "Prometheus clock uncertainty") < 0:
        raise ValueError("Prometheus clock uncertainty must be nonnegative")
    if not path.is_file():
        return {"status": "UNAVAILABLE", "reason": "node_metrics.csv missing"}
    by_time = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"timestamp", "service", "cpu_request_cores"} <= set(reader.fieldnames or ()):
            raise ValueError("CPU request telemetry schema incomplete")
        for row in reader:
            if row["service"] not in services:
                continue
            timestamp = _number(float(row["timestamp"]), "Prometheus timestamp") + offset
            if not start <= timestamp <= end:
                continue
            values = by_time.setdefault(timestamp, {})
            if row["service"] in values:
                raise ValueError("duplicate CPU request telemetry")
            value = row["cpu_request_cores"]
            values[row["service"]] = None if not value else _number(float(value), "CPU request")
            if values[row["service"]] is not None and values[row["service"]] < 0:
                raise ValueError("negative CPU request")
    complete = [(t, sum(values.values())) for t, values in sorted(by_time.items())
                if set(values) == services and all(value is not None for value in values.values())]
    intervals = [(b[0] - a[0], a[1]) for a, b in zip(complete, complete[1:]) if b[0] - a[0] <= gap]
    coverage = sum(duration for duration, _ in intervals)
    return {"status": "SAMPLED_ESTIMATE" if coverage else "UNAVAILABLE",
            "request_core_seconds": sum(duration * cores for duration, cores in intervals) if coverage else None,
            "covered_sec": coverage,
            "interpretation": "left-step estimate using nominal clock offset; not exact allocation",
            "clock_uncertainty_sec": uncertainty}


def evaluate_block(registry, pair, arms, *, controlled_services, reference_controller, budget=17,
                   window_sec=30, slo_ms=500, max_inventory_gap_sec=10):
    """Validate matched artifacts and calculate client metrics, without live operations."""
    if (type(budget) is not int or budget <= 0 or type(window_sec) is not int or window_sec <= 0
            or _number(slo_ms, "SLO") <= 0 or _number(max_inventory_gap_sec, "inventory gap") <= 0):
        raise ValueError("invalid evaluation bounds")
    if not arms or len({a["controller"] for a in arms}) != len(arms):
        raise ValueError("controller arms must be nonempty and unique")
    if reference_controller not in {a["controller"] for a in arms}:
        raise ValueError("reference controller is missing")
    if len({a["execution_id"] for a in arms}) != len(arms):
        raise ValueError("execution identities must be unique")
    duration = pair["trace_identity"]["duration_sec"]
    if type(duration) is not int or duration <= 0 or duration % window_sec:
        raise ValueError("duration must consist of complete analysis windows")
    controlled = set(controlled_services)
    if not controlled or len(controlled) != len(controlled_services) or "redis-cart" in controlled:
        raise ValueError("invalid controlled service scope")
    reference = None
    results = []
    for arm in arms:
        baseline, restored = arm["baseline_inventory"], arm["restored_inventory"]
        initial_time = _inventory(baseline, budget, stable=True)
        restored_time = _inventory(restored, budget, stable=True)
        if not controlled <= set(baseline["deployments"]):
            raise ValueError("controlled service absent from inventory")
        if not _equivalent(baseline, restored, IDENTITY_FIELDS + COUNT_FIELDS):
            raise ValueError("original snapshot not restored")
        if reference is None:
            reference = baseline
        elif not _equivalent(reference, baseline, IDENTITY_FIELDS + COUNT_FIELDS):
            raise ValueError("initial vector or deployment identity differs across arms")
        lock_epoch = _number(arm["lock_acquired_epoch"], "lock timestamp")
        offset = _number(arm["controller_to_driver_offset_sec"], "clock offset")
        uncertainty = _number(arm["clock_uncertainty_sec"], "clock uncertainty")
        stopped = _number(arm["workload_stopped_epoch"], "workload stop")
        if uncertainty < 0 or arm["workload_stop_verified"] is not True:
            raise ValueError("workload stop or clock bound unverified")
        trace_hash, origin, rows, scheduled_arrivals = _trace_and_driver(
            registry, pair, Path(arm["artifact_dir"]), arm["execution_id"])
        if (lock_epoch > initial_time or initial_time + offset + uncertainty > origin
                or stopped < origin + duration
                or restored_time + offset - uncertainty < stopped):
            raise ValueError("snapshot, workload stop, or restore timing is invalid")
        samples = []
        for inventory in arm["inventory_history"]:
            stamp = _inventory(inventory, budget, stable=False) + offset
            if not _equivalent(baseline, inventory, IDENTITY_FIELDS):
                raise ValueError("deployment identity changed")
            for name in set(baseline["deployments"]) - controlled:
                if any(inventory["deployments"][name][field] != baseline["deployments"][name][field]
                       for field in COUNT_FIELDS):
                    raise ValueError("background Deployment inventory changed")
            if origin <= stamp <= origin + duration:
                samples.append((stamp, inventory["physical_total"]))
        if any(a[0] >= b[0] for a, b in zip(samples, samples[1:])):
            raise ValueError("inventory timestamps must strictly increase")
        intervals = [(b[0] - a[0], a[1]) for a, b in zip(samples, samples[1:])
                     if b[0] - a[0] <= max_inventory_gap_sec]
        coverage = sum(gap for gap, _ in intervals)
        windows = [_client_summary(rows, origin + i * window_sec, origin + (i + 1) * window_sec, slo_ms)
                   for i in range(duration // window_sec)]
        period = _client_summary(rows, origin, origin + duration, slo_ms)
        results.append({
            "controller": arm["controller"], "execution_id": arm["execution_id"],
            "trace_sha256": trace_hash,
            "period": period,
            "windows": windows,
            "first_15_windows": {"status": "AVAILABLE" if len(windows) >= 15 else "INSUFFICIENT_WINDOWS",
                                 "windows": windows[:15]},
            "scheduled_arrival_events": scheduled_arrivals,
            "top_level_operation_starts_per_sec": period["operation_starts"] / duration,
            "operation_completions_in_period_per_sec": period["operation_completions"] / duration,
            "physical_pod_seconds": sum(gap * total for gap, total in intervals) if coverage else None,
            "physical_inventory_covered_sec": coverage,
            "inventory_coverage_fraction": coverage / duration,
            "physical_accounting": "left-step estimate between observed samples, not exact Pod-seconds",
            "cpu_request_accounting": _cpu_request_seconds(
                Path(arm["artifact_dir"]) / "node_metrics.csv", set(baseline["deployments"]),
                origin, origin + duration, max_inventory_gap_sec,
                arm.get("prometheus_to_driver_offset_sec"), arm.get("prometheus_clock_uncertainty_sec")),
        })
    reference_result = next(r for r in results if r["controller"] == reference_controller)
    comparisons = []
    for arm in results:
        if arm["controller"] == reference_controller:
            continue
        current, reference_period = arm["period"], reference_result["period"]
        def difference(field):
            return (current[field] - reference_period[field]
                    if current[field] is not None and reference_period[field] is not None else None)
        slo_lower, slo_upper = None, None
        if current["slo_fraction_lower"] is not None and reference_period["slo_fraction_lower"] is not None:
            slo_lower = current["slo_fraction_lower"] - reference_period["slo_fraction_upper"]
            slo_upper = current["slo_fraction_upper"] - reference_period["slo_fraction_lower"]
        comparisons.append({
            "controller": arm["controller"], "reference_controller": reference_controller,
            "period_p95_difference_ms": difference("start_cohort_p95_ms"),
            "observed_error_fraction_difference": difference("observed_error_fraction_of_starts"),
            "slo_difference_lower": slo_lower, "slo_difference_upper": slo_upper,
            "physical_pod_seconds_difference": (
                arm["physical_pod_seconds"] - reference_result["physical_pod_seconds"]
                if arm["inventory_coverage_fraction"] == 1
                and reference_result["inventory_coverage_fraction"] == 1 else None),
        })
    return {
        "status": "OFFLINE_EVIDENCE_ANALYSIS_ONLY", "arms": results,
        "duration_sec": duration, "window_sec": window_sec, "slo_ms": slo_ms,
        "controlled_services": list(controlled_services), "comparisons": comparisons,
        "matched_trace_verified": True,
        "live_readiness": False,
        "limitations": [
            "controller identity, lock ownership and workload-stop claims require authoritative runtime evidence",
            "sampled inventory cannot prove server-side global admission enforcement",
            "no online abort, cluster operation, or independent validation is provided",
        ],
    }
