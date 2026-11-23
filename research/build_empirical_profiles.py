#!/usr/bin/env python3
"""Build coherent D1 TRAIN donor bins; descriptive preprocessing only."""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import io
import json
import math
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from control_oriented_simulator import SERVICES, SERVICE_EDGES, CONTROLLED_SERVICES
import forecast_data as fd
from empirical_profile_env import NODE_FEATURES, EDGE_FEATURES

RAW_SHA = "c0a2274dd1242f842ea7366a226ce82d7d00e2b2c5de7760fa98c67bf112b7ee"
ALIGNED_SHA = "2adc3bbd69033521d9f0527f9b7dca936429239720a4d63b8040f8e545db5dad"
V5_SHA = "f536a5a6ef58ebe55b633e381e0a3d24270f4e95842f5be54958dbe538ac8951"
NODE_FIELDS = ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps", "replicas",
               "replicas_desired", "cpu_request_cores", "cpu_limit_cores")


def _read_csv(archive, member, manifest):
    payload = archive.read(member)
    if hashlib.sha256(payload).hexdigest() != manifest[member]:
        raise ValueError(f"source hash mismatch: {member}")
    return list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline="")))


def _read_json(archive, member, manifest):
    payload = archive.read(member)
    if hashlib.sha256(payload).hexdigest() != manifest[member]:
        raise ValueError(f"source hash mismatch: {member}")
    return json.loads(payload)


def _predictor_arrays(meta, report, node, svc, edges):
    run = {"key": "D1_TRAIN", "meta": meta, "node": pd.DataFrame(node),
           "svc": pd.DataFrame(svc), "edge": pd.DataFrame(edges),
           "locust": pd.DataFrame(), "report": report, "scenario": meta["scenario"]}
    for key in ("node", "svc", "edge"):
        for field in run[key].columns:
            if field not in ("service", "source", "target"):
                run[key][field] = pd.to_numeric(run[key][field], errors="raise")
    fd.prepare_runs([run])
    node_values, edge_values, _, _ = fd.build_run_arrays(run, fd.STATIC_EDGES, correct_coverage=False)
    node_idx = [fd.NF.index(x) for x in NODE_FEATURES]
    edge_idx = [fd.EF.index(x) for x in EDGE_FEATURES]
    start = int(meta["start"] - meta["start"] % fd.STEP_SEC) + fd.WARMUP_DROP * fd.STEP_SEC
    return start, node_values[:, :, node_idx], edge_values[:, :, edge_idx]


def _number(value):
    if value in ("", None):
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite telemetry")
    return result


def _index(rows, keys):
    index = {}
    for row in rows:
        key = tuple(row[name] for name in keys)
        if key in index:
            raise ValueError(f"duplicate telemetry key {key}")
        index[key] = row
    return index


def _node(row):
    return {field: _number(row[field]) for field in NODE_FIELDS}


def _same_state(row, expected):
    for name in CONTROLLED_SERVICES:
        state = row["state"][name]
        if (state["desired"] != expected[name] or state["ready"] != expected[name]
                or state["pending"] != 0):
            return False
    return True


def build(raw_zip: Path, aligned: Path, output: Path, *, v5_zip: Path, washout_sec=30):
    if hashlib.sha256(raw_zip.read_bytes()).hexdigest() != RAW_SHA:
        raise ValueError("D1 TRAIN archive hash differs")
    if hashlib.sha256(aligned.read_bytes()).hexdigest() != ALIGNED_SHA:
        raise ValueError("aligned D1 hash differs")
    if hashlib.sha256(v5_zip.read_bytes()).hexdigest() != V5_SHA:
        raise ValueError("v5 archive hash differs")
    if type(washout_sec) is not int or washout_sec < 0:
        raise ValueError("washout must be a nonnegative integer")
    rows = [json.loads(line) for line in aligned.read_text(encoding="utf-8").splitlines() if line]
    grouped = defaultdict(list)
    for row in rows:
        if row["fit_eligible"]:
            if row["split"] != "train" or row["role"] != "study":
                raise ValueError("non-TRAIN or non-study row")
            grouped[row["execution_id"]].append(row)
    profiles = []
    with zipfile.ZipFile(raw_zip) as archive:
        package = json.loads(archive.read("package_manifest.json"))
        policy = package["dataset_policy"]
        if (set(policy["execution_ids"]) != set(grouped)
                or policy["permitted_split"] != "D1 TRAIN"
                or policy["validation_or_test_raw_payloads_included"] is not False):
            raise ValueError("raw TRAIN identity or policy mismatch")
        for execution, records in grouped.items():
            records.sort(key=lambda r: r["start_epoch"])
            starts = [r["start_epoch"] for r in records]
            events = sorted(event["action_epoch"] for row in records for event in row["actions"])
            prefix = f"dataset/digital-twin-calibration-v2-official-v6-2-rsync/{execution}/"
            files = package["files_sha256"]
            node_rows = _read_csv(archive, prefix + "node_metrics.csv", files)
            svc_rows = _read_csv(archive, prefix + "service_metrics.csv", files)
            edge_rows = _read_csv(archive, prefix + "edge_metrics.csv", files)
            meta = _read_json(archive, prefix + "meta.json", files)
            report = _read_json(archive, prefix + "collect_report.json", files)
            encoded_start, encoded_nodes, encoded_edges = _predictor_arrays(
                meta, report, node_rows, svc_rows, edge_rows)
            healthy_collector = not (report["jaeger_failed_queries"] or
                                     report["prometheus_query_failures"] or
                                     report["jaeger_truncated_windows"])
            node = _index(node_rows,
                          ("timestamp", "service"))
            svc = _index(svc_rows,
                         ("timestamp", "service"))
            edges = _index(edge_rows,
                           ("timestamp", "source", "target"))
            rate = _read_csv(archive, prefix + "designed_rate.csv", files)
            rate = {int(row["t"]): _number(row["expected_rps"]) for row in rate}
            driver_bytes = archive.read(prefix + "driver_report.json")
            if hashlib.sha256(driver_bytes).hexdigest() != files[prefix + "driver_report.json"]:
                raise ValueError("driver hash mismatch")
            origin = json.loads(driver_bytes)["trace_start_epoch"]
            clients = defaultdict(list)
            completions = defaultdict(list)
            for request in _read_csv(archive, prefix + "client_requests.csv", files):
                start = _number(request["t_start"])
                stamp = int(math.floor(start / 10) * 10)
                item = {
                    "start_epoch": start,
                    "end_epoch": _number(request["t_end"]),
                    "latency_ms": _number(request["latency_ms"]),
                    "status": _number(request["status"]),
                    "error": request["error"],
                    "censored": bool(request["censored_at"]),
                    "censored_at": _number(request["censored_at"]),
                }
                clients[stamp].append(item)
                if item["end_epoch"] is not None:
                    completions[int(math.floor(item["end_epoch"] / 10) * 10)].append(item)
            timestamps = sorted({int(float(t)) for t, _ in node})
            for t in timestamps:
                index = bisect.bisect_right(starts, t) - 1
                last = bisect.bisect_left(starts, t + 10) - 1
                if index < 0 or last >= len(records) or t + 10 > records[last]["end_epoch"]:
                    continue
                if any(t - washout_sec <= stamp < t + 10 for stamp in events):
                    continue
                encoded_index = (t - encoded_start) // 10
                if t < encoded_start or (t - encoded_start) % 10 or encoded_index >= len(encoded_nodes):
                    continue
                start_rows = [node.get((str(t), name)) for name in SERVICES]
                end_rows = [node.get((str(t + 10), name)) for name in SERVICES]
                if any(row is None for row in start_rows + end_rows):
                    continue
                current = {name: _node(row) for name, row in zip(SERVICES, start_rows)}
                following = {name: _node(row) for name, row in zip(SERVICES, end_rows)}
                if any(current[name]["replicas"] is None or
                       current[name]["replicas"] != current[name]["replicas_desired"] or
                       current[name]["replicas"] != following[name]["replicas"] or
                       current[name]["replicas_desired"] != following[name]["replicas_desired"] or
                       current[name]["replicas"] < 1 or current[name]["replicas"] % 1
                       for name in SERVICES):
                    continue
                config = {name: int(current[name]["replicas"]) for name in SERVICES}
                if not all(_same_state(row, config) for row in records[index:last + 1]):
                    continue
                workload_index = math.floor(t - origin)
                preceding = [rate.get(i) for i in range(workload_index - 10, workload_index)]
                if any(value is None for value in preceding):
                    continue
                services = {}
                for name in SERVICES:
                    metric = svc.get((str(t), name), {})
                    prior = svc.get((str(t - 10), name), {})
                    count, before = _number(metric.get("request_count")), _number(prior.get("request_count"))
                    services[name] = {
                        "rps_in": count / 10 if count is not None else None,
                        "rps_in_delta": (count - before) / 10 if count is not None and before is not None else None,
                        "rps_per_replica": count / 10 / config[name] if count is not None else None,
                        "latency_p50_ms": _number(metric.get("latency_p50_ms")),
                        "latency_p95_ms": _number(metric.get("latency_p95_ms")),
                        "cpu_cores": current[name]["cpu_cores"],
                        "mem_mib": current[name]["mem_bytes"] / 2**20 if current[name]["mem_bytes"] is not None else None,
                        "net_rx_kBps": current[name]["net_rx_bps"] / 1024 if current[name]["net_rx_bps"] is not None else None,
                        "net_tx_kBps": current[name]["net_tx_bps"] / 1024 if current[name]["net_tx_bps"] is not None else None,
                        "replicas": config[name],
                        "cpu_request_cores": current[name]["cpu_request_cores"],
                        "cpu_limit_cores": current[name]["cpu_limit_cores"],
                    }
                graph = {}
                for source, target in SERVICE_EDGES:
                    metric = edges.get((str(t), source, target), {})
                    calls = _number(metric.get("call_count"))
                    denominator = _number(svc.get((str(t), source), {}).get("request_count"))
                    graph[f"{source}->{target}"] = {
                        "call_rate": calls / 10 if calls is not None else None,
                        "call_ratio": calls / denominator if calls is not None and denominator else None,
                        "edge_latency_p95_ms": _number(metric.get("latency_p95_ms")),
                    }
                requests = clients.get(t, [])
                completed = completions.get(t, [])
                if any(request["censored"] or request["end_epoch"] is None
                       or request["end_epoch"] > t + 10 or request["end_epoch"] < request["start_epoch"]
                       or request["latency_ms"] is None or request["status"] is None
                       for request in requests):
                    complete_outcome = False
                else:
                    complete_outcome = bool(requests)
                predictor_node_fields = ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
                                         "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
                                         "net_tx_kBps", "replicas")
                complete_telemetry = all(services[s][key] is not None for s in SERVICES for key in predictor_node_fields)
                complete_telemetry &= all(value is not None for edge in graph.values() for value in edge.values())
                profiles.append({
                    "execution_id": execution, "trace_group": records[index]["trace_group"],
                    "split": "train", "scenario": records[index]["scenario"],
                    "start_epoch": t, "end_epoch": t + 10,
                    "scheduled_rps_asof": sum(preceding) / 10, "replica_vector": config,
                    "state_vector": {
                        name: {"desired": config[name], "ready": config[name],
                               "pending": None, "terminating": None, "physical": None}
                        for name in SERVICES},
                    "lifecycle_kind": "steady_desired_available_only",
                    "action_context": "steady_after_30s_screen",
                    "lifecycle": "observed_available_equals_desired; physical and terminating unknown",
                    "last_action_washout_sec": washout_sec,
                    "services": services, "edges": graph, "client_requests": requests,
                    "client_completions": completed,
                    "completion_cohort_usable": bool(completed) and all(
                        not r["censored"] and r["latency_ms"] is not None and r["status"] is not None
                        and r["start_epoch"] <= r["end_epoch"] for r in completed),
                    "predictor_nodes": encoded_nodes[encoded_index].tolist(),
                    "predictor_edges": encoded_edges[encoded_index].tolist(),
                    "predictor_encoding_eligible": (healthy_collector
                        and bool(np.isfinite(encoded_nodes[encoded_index]).all())
                        and bool(np.isfinite(encoded_edges[encoded_index]).all())),
                    "predictor_missingness": {
                        "collector_query_or_truncation_failure": not healthy_collector,
                        "missing_sampled_service_rows": [s for s in SERVICES if (str(t), s) not in svc],
                        "missing_edge_samples": [f"{a}->{b}" for a, b in SERVICE_EDGES
                                                 if (str(t), a, b) not in edges],
                        "missing_gauges": {s: [k for k in ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps")
                                                if current[s][k] is None] for s in SERVICES
                                           if any(current[s][k] is None for k in
                                                  ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps"))},
                        "redis_server_spans": "structurally_unobserved",
                        "redis_edge": "unobserved_not_measured_zero",
                    },
                    "outcome_complete": complete_outcome, "predictor_telemetry_complete": bool(complete_telemetry),
                    "observed_ready_total": sum(config.values()),
                    "physical_budget_verified": False,
                    "diagnostic_reasons": (["physical_inventory_unverified"] +
                                           (["observed_ready_exceeds_budget"] if sum(config.values()) > 17 else [])),
                })
    inventories = []
    with zipfile.ZipFile(v5_zip) as archive:
        manifest_name = next(n for n in archive.namelist() if n.endswith("/execution_manifest.json"))
        manifest = json.loads(archive.read(manifest_name))
        if manifest["status"] != "COMPLETE_RESTORED":
            raise ValueError("v5 execution was not completed and restored")
        prefix = manifest_name.rsplit("/", 1)[0] + "/"
        for arm in manifest["arms"]:
            for line in archive.read(prefix + arm["journal"]).splitlines():
                event = json.loads(line)
                inventory = event.get("inventory")
                if event.get("kind") not in {"INVENTORY", "READINESS_OBSERVATION", "DRAIN_INVENTORY"} or not inventory:
                    continue
                deployments = inventory["deployments"]
                if not set(SERVICES) <= set(deployments):
                    raise ValueError("v5 inventory lacks canonical deployments")
                counts = {s: {k: deployments[s][k] for k in
                              ("desired", "ready", "pending", "terminating", "physical", "pod_uids")}
                          for s in SERVICES}
                if sum(x["physical"] for x in counts.values()) != inventory["physical_total"]:
                    raise ValueError("v5 physical inventory total mismatch")
                inventories.append({"arm": arm["arm"], "execution_id": arm["profile"]["execution_id"],
                                    "trace_group": arm["profile"]["trace_identity"], "kind": event["kind"],
                                    "journal_epoch": event["epoch"], "observed_epoch": inventory["observed_epoch"],
                                    "state_vector": counts, "physical_total": inventory["physical_total"]})
    output.mkdir(parents=True, exist_ok=False)
    profile_file = output / "profiles.jsonl"
    with profile_file.open("x", encoding="utf-8") as stream:
        for row in profiles:
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
    inventory_file = output / "v5_inventory.jsonl"
    with inventory_file.open("x", encoding="utf-8") as stream:
        for row in inventories:
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
    group = defaultdict(list)
    for row in profiles:
        if row["observed_ready_total"] <= 17:
            group[(row["scenario"], tuple(row["replica_vector"][s] for s in SERVICES))].append(row)
    links = []
    for (scenario, left), left_rows in sorted(group.items()):
        for (scenario2, right), right_rows in sorted(group.items()):
            if scenario != scenario2 or left >= right:
                continue
            diffs = [(SERVICES[i], right[i] - left[i]) for i in range(len(SERVICES)) if left[i] != right[i]]
            if len(diffs) != 1 or abs(diffs[0][1]) != 1 or diffs[0][0] not in CONTROLLED_SERVICES:
                continue
            lo = max(min(r["scheduled_rps_asof"] for r in left_rows),
                     min(r["scheduled_rps_asof"] for r in right_rows))
            hi = min(max(r["scheduled_rps_asof"] for r in left_rows),
                     max(r["scheduled_rps_asof"] for r in right_rows))
            if lo <= hi:
                links.append({"scenario": scenario, "left": list(left), "right": list(right),
                              "service": diffs[0][0], "overlap_bounds": [lo, hi],
                              "left_trace_groups": sorted({r["trace_group"] for r in left_rows}),
                              "right_trace_groups": sorted({r["trace_group"] for r in right_rows}),
                              "role": "diagnostic only; overlap bounds do not establish matched interventions or drain"})
    report = {
        "schema": "d1-empirical-profile-store-v2", "raw_sha256": RAW_SHA, "aligned_sha256": ALIGNED_SHA,
        "profiles_sha256": hashlib.sha256(profile_file.read_bytes()).hexdigest(),
        "v5_sha256": V5_SHA, "v5_inventory_sha256": hashlib.sha256(inventory_file.read_bytes()).hexdigest(),
        "v5_inventory_observations": len(inventories),
        "profiles": len(profiles), "executions": len({r["execution_id"] for r in profiles}),
        "trace_groups": len({r["trace_group"] for r in profiles}),
        "configurations": len({tuple(r["replica_vector"][s] for s in SERVICES) for r in profiles}),
        "predictor_complete": sum(r["predictor_telemetry_complete"] for r in profiles),
        "predictor_encoded_eligible": sum(r["predictor_encoding_eligible"] for r in profiles),
        "complete_outcome": sum(r["outcome_complete"] for r in profiles),
        "completion_cohort_usable": sum(r["completion_cohort_usable"] for r in profiles),
        "observed_ready_above_budget": sum(r["observed_ready_total"] > 17 for r in profiles),
        "washout_sec": washout_sec, "edges": links, "autonomous_training_eligible": False,
        "limitations": ["physical inventory unverified", "washout is a screen not proof of steady state",
                        "historical zero encoding is not measured zero", "overlap is not causal evidence",
                        "complete within-bin start cohorts exclude longer-running requests and are selection-biased"],
    }
    (output / "manifest.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-zip", type=Path, required=True)
    parser.add_argument("--aligned", type=Path, required=True)
    parser.add_argument("--v5-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.raw_zip, args.aligned, args.output, v5_zip=args.v5_zip)
    print(json.dumps({key: value for key, value in result.items() if key != "edges"}, indent=2))
