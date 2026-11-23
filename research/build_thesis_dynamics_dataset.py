#!/usr/bin/env python3
"""Build a development-only, provenance-preserving thesis dynamics dataset."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import io
import json
import math
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from analyze_continuous_requests import _number, _p95


ROOT = Path(__file__).resolve().parents[1]
D1 = ROOT / "research" / "fixed_step_expanded_dev_v1"
D2 = ROOT / "research" / "kaggle_packages" / "thesis_kienle_expanded_dynamics_v2.zip"
PILOT = ROOT / "dataset" / "continuous-intervention-v1" / "frontend-pilot-20261120-r3.zip"
SERVICES = (
    "frontend", "cartservice", "currencyservice", "productcatalogservice",
    "recommendationservice", "adservice", "checkoutservice", "emailservice",
    "paymentservice", "redis-cart", "shippingservice",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def zip_rows(archive: zipfile.ZipFile, name: str) -> list[dict]:
    with archive.open(name) as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")))


def zip_json(archive: zipfile.ZipFile, name: str) -> dict:
    return json.loads(archive.read(name))


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def parse_requests(rows: list[dict]) -> list[dict]:
    required = {"request_id", "t_start", "t_end", "status", "latency_ms", "error", "censored_at"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError("pilot request schema missing or empty")
    seen = set()
    result = []
    for row in rows:
        identity = row["request_id"]
        if not identity or identity in seen:
            raise ValueError("duplicate or empty request ID")
        seen.add(identity)
        start = _number(row["t_start"], "request start")
        end = _number(row["t_end"], "request end", optional=True)
        status = _number(row["status"], "status", optional=True)
        latency = _number(row["latency_ms"], "latency", optional=True)
        censored = _number(row["censored_at"], "censored", optional=True)
        if (end is None) != (censored is not None):
            raise ValueError("request must be complete or right-censored")
        if end is not None and (end < start or latency is None or latency < 0
                                or status is None or status < 0 or status != int(status)):
            raise ValueError("invalid completed request")
        if censored is not None and (censored < start or latency is not None):
            raise ValueError("invalid censored request")
        result.append({"request_id": identity, "start": start, "end": end,
                       "status": status, "latency_ms": latency,
                       "error": row["error"], "censored_at": censored})
    return result


def request_cohort(rows: list[dict], start: float, end: float, slo: float) -> dict:
    cohort = [row for row in rows if start <= row["start"] < end]
    latencies = sorted(row["latency_ms"] for row in cohort if row["latency_ms"] is not None)
    known = sum((r["latency_ms"] is not None and r["latency_ms"] > slo)
                or (r["censored_at"] is not None and
                    (r["censored_at"] - r["start"]) * 1000 > slo) for r in cohort)
    unknown = sum(r["censored_at"] is not None and
                  (r["censored_at"] - r["start"]) * 1000 <= slo for r in cohort)
    linear = None
    if len(latencies) >= 20:
        position = 0.95 * (len(latencies) - 1)
        low = int(position)
        high = min(low + 1, len(latencies) - 1)
        linear = latencies[low] + (latencies[high] - latencies[low]) * (position - low)
    return {
        "operation_starts": len(cohort),
        "http_errors": sum(r["status"] is not None and r["status"] >= 400 for r in cohort),
        "transport_errors": sum(r["status"] == 0 for r in cohort),
        "timeouts": sum("timeout" in r["error"].lower() for r in cohort),
        "censored": sum(r["censored_at"] is not None for r in cohort),
        "observed_latency_n": len(latencies),
        "p95_nearest_rank_ms": _p95(latencies),
        "p95_linear_min20_ms": linear,
        "slo_known_violations": known,
        "slo_unknown_censored": unknown,
        "slo_lower": known / len(cohort) if cohort else None,
        "slo_upper": (known + unknown) / len(cohort) if cohort else None,
    }


def asof_inventory(samples: list[tuple[float, dict]], target: float, max_age: float) -> dict | None:
    candidates = [(stamp, value) for stamp, value in samples if stamp <= target]
    if not candidates:
        return None
    stamp, value = max(candidates, key=lambda item: item[0])
    age = target - stamp
    if age > max_age:
        return None
    deployments = value["deployments"]
    if set(deployments) != set(SERVICES):
        raise ValueError("pilot inventory is incomplete")
    return {
        "observed_epoch_loadgen_clock": stamp,
        "age_sec": age,
        "physical_total": value["physical_total"],
        "deployments": {
            name: {key: deployments[name].get(key) for key in
                   ("desired", "ready", "physical", "pending", "terminating", "pod_uids")}
            for name in SERVICES
        },
    }


def sampled_pod_seconds(samples: list[tuple[float, dict]], start: float, end: float,
                        max_gap: float = 10.0) -> dict:
    total = coverage = 0.0
    for (left, first), (right, _) in zip(samples, samples[1:]):
        if right <= left:
            raise ValueError("pilot inventory timestamps are not strictly increasing")
        if right - left > max_gap:
            continue
        duration = max(0.0, min(end, right) - max(start, left))
        total += duration * first["physical_total"]
        coverage += duration
    return {"left_step_pod_seconds": total if coverage else None, "covered_sec": coverage,
            "method": "interpolation between consecutive observations <=10s apart"}


def cpu_asof(rows: list[dict], target: float) -> dict:
    candidates = []
    for row in rows:
        if row["service"] != "frontend":
            continue
        stamp = _number(row["timestamp"], "Prometheus timestamp")
        if stamp <= target:
            candidates.append((stamp, row))
    if not candidates:
        return {"available": False}
    stamp, row = max(candidates, key=lambda item: item[0])
    if target - stamp > 10:
        return {"available": False}
    return {"available": True, "timestamp": stamp, "age_sec": target - stamp,
            "cpu_cores": _number(row["cpu_cores"], "cpu", optional=True),
            "cpu_throttle_ratio": _number(row["cpu_throttle_ratio"], "throttling", optional=True),
            "clock_uncertainty": "not established for Prometheus clock"}


def v5_data(path: Path) -> tuple[list[dict], dict]:
    transitions = []
    summaries = {}
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError("duplicate archive member")
        root = "frontend-pilot-20261120-r3/"
        reg = zip_json(archive, root + "registration.json")
        manifest = zip_json(archive, root + "execution_manifest.json")
        if (manifest.get("status") != "COMPLETE_RESTORED"
                or manifest.get("restore_verified") is not True
                or manifest.get("lock_released") is not True
                or reg.get("duration_sec") != 420 or len(reg.get("arms", {})) != 4):
            raise ValueError("pilot execution does not meet completion contract")
        sys.path.insert(0, str(ROOT / "load-testing"))
        arrival_models = importlib.import_module("arrival_models")
        config = importlib.import_module(f"scenarios.{reg['scenario']}").CONFIG
        trace = arrival_models.build_trace(
            arrival_models.scaled_config(config, reg["load_multiplier"]),
            reg["duration_sec"], reg["seed"])
        if arrival_models.trace_identity(trace) != reg["trace_identity"]:
            raise ValueError("pilot registered trace identity cannot be reproduced")
        with tempfile.TemporaryDirectory() as temporary:
            arrival_models.write_trace(trace, temporary)
            expected_arrival = (Path(temporary) / "arrival_trace.csv").read_bytes()
            expected_rate = (Path(temporary) / "designed_rate.csv").read_bytes()
        seen_ids = set()
        common_trace = common_rate = None
        for arm in reg["order"]:
            directory = root + reg["arms"][arm] + "/"
            journal_path = root + reg["arms"][arm] + ".execution.jsonl"
            journal = [json.loads(line) for line in archive.read(journal_path).splitlines() if line.strip()]
            marker = zip_json(archive, directory + "driver_started.json")
            driver = zip_json(archive, directory + "driver_report.json")
            meta = zip_json(archive, directory + "meta.json")
            profile = meta["profiling"]
            execution_id = profile["execution_id"]
            if execution_id in seen_ids:
                raise ValueError("duplicate pilot execution identity")
            seen_ids.add(execution_id)
            if (marker.get("execution_id") != execution_id or driver.get("execution_id") != execution_id
                    or marker.get("trace_sha256") != reg["trace_identity"]
                    or profile.get("trace_identity") != reg["trace_identity"]
                    or profile.get("arm") != arm or marker.get("seed") != reg["seed"]
                    or driver.get("trace_start_epoch") != marker.get("trace_start_epoch")
                    or driver.get("duration") != reg["duration_sec"]
                    or driver.get("execution_logging_error") or meta.get("locust_exit_code") != 0
                    or meta.get("load_multiplier") != reg["load_multiplier"]):
                raise ValueError(f"pilot metadata mismatch: {arm}")
            arrival = archive.read(directory + "arrival_trace.csv")
            rate_bytes = archive.read(directory + "designed_rate.csv")
            if (arrival != expected_arrival or rate_bytes != expected_rate
                    or hashlib.sha256(arrival).hexdigest() != meta["trace_sha256"]
                    or (common_trace is not None and (common_trace != arrival or common_rate != rate_bytes))):
                raise ValueError("pilot traces differ between arms")
            common_trace, common_rate = arrival, rate_bytes
            trace_count = len(list(csv.DictReader(io.StringIO(arrival.decode("utf-8-sig")))))
            requests = parse_requests(zip_rows(archive, directory + "client_requests.csv"))
            if (driver["planned"] != trace_count or driver["planned"] != driver["started"] + driver["dropped"]
                    or driver["started"] != driver["completed"] + driver["failed"] + driver["unfinished"]
                    or driver["requests_started"] != len(requests)
                    or driver["requests_completed"] != sum(r["end"] is not None for r in requests)):
                raise ValueError(f"pilot counter mismatch: {arm}")
            started = next(x for x in journal if x["kind"] == "DRIVER_STARTED")
            action = next(x for x in journal if x["kind"] == "ACTION_REQUESTED")
            offset = float(started["clock_offset_sec"])
            uncertainty = float(started["clock_uncertainty_sec"])
            if not math.isfinite(offset) or not math.isfinite(uncertainty) or uncertainty < 0:
                raise ValueError("invalid pilot clock measurement")
            origin = float(marker["trace_start_epoch"])
            action_epoch = float(action["epoch"]) + offset
            samples = sorted(
                ((float(x["inventory"]["observed_epoch"]) + offset, x["inventory"])
                 for x in journal if x.get("kind") == "INVENTORY"),
                key=lambda sample: sample[0],
            )
            target = int(action["to"])
            ready = next((stamp for stamp, item in samples
                          if stamp >= action_epoch and
                          item["deployments"]["frontend"]["desired"] == target and
                          item["deployments"]["frontend"]["ready"] == target and
                          item["deployments"]["frontend"]["physical"] == target and
                          not item["deployments"]["frontend"]["pending"] and
                          not item["deployments"]["frontend"]["terminating"]), None)
            if ready is None:
                raise ValueError(f"missing post-action ready observation: {arm}")
            cpu = zip_rows(archive, directory + "node_metrics.csv")
            rate = list(csv.DictReader(io.StringIO(rate_bytes.decode("utf-8-sig"))))
            parsed_rate = [(float(row["t"]), _number(row["expected_rps"], "designed rps")) for row in rate]
            failures = [
                {"request_id": r["request_id"], "start_delta_sec": r["start"] - action_epoch,
                 "error": r["error"], "status": r["status"], "latency_ms": r["latency_ms"]}
                for r in requests if action_epoch <= r["start"] < action_epoch + 10
                and (r["error"] or r["status"] == 0 or (r["status"] is not None and r["status"] >= 400))
            ]
            summaries[arm] = {
                "execution_id": execution_id,
                "planned_10s": request_cohort(requests, origin + reg["planned_sec"],
                                               origin + reg["planned_sec"] + 10, reg["slo_ms"]),
                "actual_action_10s": request_cohort(requests, action_epoch, action_epoch + 10, reg["slo_ms"]),
                "first_observed_ready_10s": request_cohort(requests, ready, ready + 10, reg["slo_ms"]),
                "action_epoch_controller": action["epoch"], "action_epoch_loadgen": action_epoch,
                "clock_offset_sec": offset, "clock_uncertainty_sec": uncertainty,
                "first_observed_ready_epoch_loadgen": ready, "actual_action_10s_failures": failures,
            }
            trace_group = hashlib.sha256(
                (hashlib.sha256(arrival).hexdigest() + hashlib.sha256(rate_bytes).hexdigest()).encode()
            ).hexdigest()
            for step in range(int(reg["duration_sec"]) // 30):
                left, right = origin + step * 30, origin + (step + 1) * 30
                rate_before = [(t, r) for t, r in parsed_rate if t <= step * 30]
                if not rate_before:
                    raise ValueError("designed rate has no as-of sample")
                action_in_window = left <= action_epoch < right
                transitions.append({
                    "schema": "thesis-v5-transition-v1", "source": "v5",
                    "split": "pilot_development_diagnostic", "fit_eligible": False,
                    "execution_id": execution_id, "arm": arm, "trace_group": trace_group,
                    "canonical_trace_identity": reg["trace_identity"],
                    "window_index": step, "start_epoch_loadgen": left, "end_epoch_loadgen": right,
                    "workload": {"designed_expected_http_rps_asof": rate_before[-1][1],
                                 "scenario": reg["scenario"], "load_multiplier": reg["load_multiplier"]},
                    "state": asof_inventory(samples, left, max(0, 10 - uncertainty)),
                    "next_state": asof_inventory(samples, right, max(0, 10 - uncertainty)),
                    "frontend_cpu_asof": cpu_asof(cpu, left),
                    "action": ({"service": action["service"], "from": action["from"],
                                "to": action["to"], "requested_epoch_loadgen": action_epoch,
                                "offset_in_window_sec": action_epoch - left}
                               if action_in_window else None),
                    "action_observed_inside_window_not_known_at_window_start": action_in_window,
                    "outcome_start_cohort": request_cohort(requests, left, right, reg["slo_ms"]),
                    "physical_resource_cost": sampled_pod_seconds(samples, left, right),
                })
    return transitions, summaries


def verify_d1(root: Path) -> dict:
    manifest = json.loads((root / "expanded_panel_manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("schema") != "expanded-fixed-step-development-v1"
            or manifest["protocol"].get("sealed_TEST_opened") is not False
            or manifest["data_policy"].get("test_raw_payloads_opened") is not False):
        raise ValueError("D1 development-only manifest invalid")
    for name, digest in manifest["generated_file_sha256"].items():
        if sha256(root / name) != digest:
            raise ValueError(f"D1 derived file hash mismatch: {name}")
    for name, time_key in (("expanded_state_action_10s.csv", "timestamp_epoch"),
                           ("expanded_client_performance_30s.csv", "timestamp_epoch")):
        seen = set()
        with (root / name).open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if (row["source_split"], row["source_role"]) not in {
                    ("train", "study"), ("validation", "study"), ("control", "drift_control")
                }:
                    raise ValueError("D1 contains an unauthorized split or role")
                identity = (row["execution_id"], row[time_key])
                if identity in seen:
                    raise ValueError(f"duplicate D1 window: {identity}")
                seen.add(identity)
    return manifest


def write_train_gated_d1(source: Path, destination: Path) -> None:
    with source.open(encoding="utf-8-sig", newline="") as src, \
            destination.open("x", encoding="utf-8", newline="") as dst:
        reader = csv.DictReader(src)
        if not reader.fieldnames or "fit_population" not in reader.fieldnames:
            raise ValueError(f"missing original D1 fit population: {source}")
        fields = list(reader.fieldnames) + ["legacy_fit_population"]
        writer = csv.DictWriter(dst, fieldnames=fields)
        writer.writeheader()
        for row in reader:
            row["legacy_fit_population"] = row["fit_population"]
            split = row.get("source_split", row.get("split"))
            role = row.get("source_role", row.get("role"))
            row["fit_population"] = str(split == "train" and role == "study")
            writer.writerow(row)


def support_matrix(d1: Path, d2_data: bytes, v5: list[dict]) -> dict:
    grouped = {}
    seen = set()

    def add(source: str, split: str, service: str, before: int, after: int, basis: str,
            execution: str, trace: str | None, isolated: bool) -> None:
        key = (service, before, after, basis)
        item = grouped.setdefault(key, {})
        population = item.setdefault(source + ":" + split, {
            "events": 0, "isolated_single_service_events": 0,
            "executions": set(), "verified_trace_groups": set(),
        })
        population["events"] += 1
        population["isolated_single_service_events"] += int(isolated)
        population["executions"].add(execution)
        if trace:
            population["verified_trace_groups"].add(trace)

    with (d1 / "expanded_state_action_10s.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            for event in json.loads(row["action_events_json"]):
                identity = (row["execution_id"], event["action_group_id"], event["service"])
                if identity in seen:
                    raise ValueError(f"duplicate D1 action event: {identity}")
                seen.add(identity)
                add("D1", row["source_split"], event["service"], int(event["from_desired"]),
                    int(event["to_desired"]), "desired", row["execution_id"], row["workload_trace_group"],
                    event["isolated_single_service_action"] is True)
    for row in csv.DictReader(io.StringIO(d2_data.decode("utf-8-sig"))):
        if int(row["delta"]) != 0:
            add("D2", "diagnostic", row["service"], int(row["from_ready"]),
                int(row["target_ready"]), "ready", row["run_id"], None, True)
    for row in v5:
        action = row["action"]
        if action and action["from"] != action["to"]:
            add("v5", "diagnostic", action["service"], action["from"], action["to"],
                "desired", row["execution_id"], row["trace_group"], True)
    rows = []
    for (service, before, after, basis), populations in sorted(grouped.items()):
        rows.append({
            "service": service, "from": before, "to": after, "state_basis": basis,
            "populations": {key: {"events": item["events"],
                                  "isolated_single_service_events": item["isolated_single_service_events"],
                                  "execution_count": len(item["executions"]),
                                  "verified_trace_group_count": len(item["verified_trace_groups"])}
                            for key, item in populations.items()},
            "autonomous_action_supported": False,
            "reason": "observed commands alone do not identify counterfactual QoS, drain, or physical budget",
        })
    return {"schema": "thesis-action-evidence-v1", "transitions": rows,
            "d2_trace_identity": "unverified, not counted as independent trace",
            "eligibility": "evidence inventory only; no action is authorized for autonomous training"}


def build(output: Path, d1: Path = D1, d2: Path = D2, pilot: Path = PILOT) -> dict:
    d1_manifest = verify_d1(d1)
    transitions, summaries = v5_data(pilot)
    with zipfile.ZipFile(d2) as archive:
        package = zip_json(archive, "package_manifest.json")
        member_names = [
            "d2_pilot_development/dataset_manifest.json",
            "d2_pilot_development/action_events.csv",
            "d2_pilot_development/pilot_windows_enriched.csv",
            "d2_pilot_development/run_audit.csv",
        ]
        d2_data = {}
        for name in member_names:
            content = archive.read(name)
            if hashlib.sha256(content).hexdigest() != package["files_sha256"][name]:
                raise ValueError(f"D2 reference hash mismatch: {name}")
            d2_data[name] = content
        d2_manifest = json.loads(d2_data[member_names[0]])
        if d2_manifest.get("not_for_official_validation_or_sealed_test") is not True:
            raise ValueError("D2 must remain a development reference")
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(d1 / "expanded_panel_manifest.json", output / "d1_expanded_panel_manifest.json")
    for name in ("execution_summary.csv", "expanded_state_action_10s.csv",
                 "expanded_client_performance_30s.csv"):
        write_train_gated_d1(d1 / name, output / ("d1_" + name))
    for name, data in d2_data.items():
        (output / ("d2_" + Path(name).name)).write_bytes(data)
    with (output / "v5_transitions_30s.jsonl").open("x", encoding="utf-8") as stream:
        for row in transitions:
            stream.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
    write_json(output / "v5_action_alignment.json", summaries)
    write_json(output / "action_evidence.json", support_matrix(
        d1, d2_data["d2_pilot_development/action_events.csv"], transitions))
    report = {
        "schema": "thesis-dynamics-development-dataset-v1",
        "sealed_test_accessed": False, "model_fitting_performed": False,
        "sources": {
            "d1_panel_manifest_sha256": sha256(d1 / "expanded_panel_manifest.json"),
            "d2_package_sha256": sha256(d2), "v5_archive_sha256": sha256(pilot),
        },
        "d1": {"source_manifest": "d1_expanded_panel_manifest.json",
               "train_executions": 11, "historical_validation_executions": 8,
               "control_executions": 3, "trace_groups": d1_manifest["data_policy"]["primary_trace_group_count"],
               "fit_policy": "TRAIN only; historical VALIDATION is development not independent; CONTROL excluded",
               "panel_modification": "fit_population restricted to TRAIN; legacy_fit_population preserves original flag",
               "source_manifest_reference_only": True},
        "d2": {"windows": d2_manifest["statistics"]["client_windows"],
               "role": "development-only reference; completion-cohort, unverified trace identity; not fit"},
        "v5": {"arms": len(summaries), "transitions_30s": len(transitions),
               "trace_groups": 1, "role": "development-only intervention; not independent validation or fit"},
        "cohorts": "D1 panel contains both start and completion p95; v5 uses start cohort; D2 uses completion cohort; select explicit columns and do not pool without raw reconciliation",
        "uncertainty": "v5 inventory timestamps corrected controller->loadgen; Prometheus clock bound unknown",
        "limitations": ["D1 physical inventory incomplete", "D2 trace identity and full physical state unverified",
                        "v5 action inside fixed window is not known at window start",
                        "v5 resource cost interpolated only over sampled inventory",
                        "request completion after window retained in start-cohort outcome",
                        "per-Pod request drain unverified", "no independent validation trace"],
    }
    report["output_sha256"] = {p.name: sha256(p) for p in sorted(output.iterdir()) if p.is_file()}
    write_json(output / "provenance.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
