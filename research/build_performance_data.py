#!/usr/bin/env python3
"""Align existing development panels into 30-second modeling records; no fitting."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


SERVICES = ("frontend", "cartservice", "currencyservice", "productcatalogservice", "recommendationservice")


def number(value):
    if value in ("", None):
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"nonfinite panel value: {value}")
    return result


def read_panel(dataset: Path, name: str, expected: str) -> list[dict]:
    path = dataset / name
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"panel hash mismatch: {name}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def build(dataset: Path, output: Path) -> dict:
    provenance = json.loads((dataset / "provenance.json").read_text(encoding="utf-8"))
    if provenance["sealed_test_accessed"] is not False:
        raise ValueError("development source has opened sealed TEST")
    hashes = provenance["output_sha256"]
    ten = read_panel(dataset, "d1_expanded_state_action_10s.csv", hashes["d1_expanded_state_action_10s.csv"])
    thirty = read_panel(dataset, "d1_expanded_client_performance_30s.csv", hashes["d1_expanded_client_performance_30s.csv"])
    by_id = {}
    for row in ten:
        key = (row["execution_id"], row["timestamp_epoch"])
        if key in by_id:
            raise ValueError(f"duplicate 10s panel identity: {key}")
        by_id[key] = row
    records = []
    seen = set()
    for row in thirty:
        key = (row["execution_id"], row["timestamp_epoch"])
        if key in seen or key not in by_id:
            raise ValueError(f"duplicate or unaligned 30s panel identity: {key}")
        seen.add(key)
        history = by_id[key]
        if (row["source_split"], row["source_role"]) not in {
            ("train", "study"), ("validation", "study"), ("control", "drift_control")
        } or row["workload_trace_group"] != history["workload_trace_group"]:
            raise ValueError(f"split or trace mismatch: {key}")
        events = json.loads(row["action_events_json"])
        start = number(row["timestamp_epoch"])
        end = number(row["window_end_epoch"])
        for event in events:
            if not start <= float(event["epoch"]) < end:
                raise ValueError(f"action event outside panel window: {key}")
        state = {}
        for service in SERVICES:
            state[service] = {
                "desired": number(row["current_desired_" + service]),
                "ready": number(row["current_ready_" + service]),
                "pending": number(row["current_pending_" + service]),
                "cpu_cores": number(row["current_cpu_cores_" + service]),
                "next_cpu_cores": number(row["next_cpu_cores_" + service]),
            }
        records.append({
            "execution_id": key[0], "trace_group": row["workload_trace_group"],
            "split": row["source_split"], "role": row["source_role"],
            "fit_eligible": row["source_split"] == "train" and row["source_role"] == "study",
            "scenario": row["scenario"], "start_epoch": start, "end_epoch": end,
            "scheduled_rate_previous_10s": number(history["designed_rps_previous_10s"]),
            "scheduled_rate_next_30s_diagnostic_only": number(row["oracle_future_designed_rps_30s"]),
            "previous_completion_p95_ms": number(row["previous_30s_client_p95_ms"]),
            "previous_completion_p95_available": row["previous_30s_client_p95_available"] == "True",
            "state": state, "physical_inventory_complete": row["current_physical_inventory_complete"] == "True",
            "physical_replicas": None, "actions": events,
            "outcome": {
                "completion_p95_ms": number(row["client_completion_cohort_p95_ms"]),
                "completion_p95_available": row["client_completion_cohort_p95_available"] == "True",
                "start_p95_ms": number(row["client_start_cohort_p95_ms"]),
                "start_p95_available": row["client_start_cohort_p95_available"] == "True",
                "operation_starts": int(row["client_operation_starts"]),
                "http_errors": int(row["client_http_errors"]),
                "transport_errors": int(row["client_transport_errors"]),
                "timeouts": int(row["client_timeouts"]),
                "unfinished_starts": int(row["client_unfinished_start_cohort"]),
                "slo_violation_fraction": None,
            },
        })
    output.mkdir(parents=True, exist_ok=False)
    path = output / "d1_aligned_30s.jsonl"
    with path.open("x", encoding="utf-8") as stream:
        for row in records:
            stream.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
    result = {
        "schema": "d1-aligned-performance-data-v1", "records": len(records),
        "fit_records": sum(row["fit_eligible"] for row in records),
        "fit_trace_groups": len({row["trace_group"] for row in records if row["fit_eligible"]}),
        "source_provenance_sha256": hashlib.sha256((dataset / "provenance.json").read_bytes()).hexdigest(),
        "aligned_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "cohort": "completion p95 for sequential model; start cohort retained separately",
        "censoring": "unfinished start count retained; no inferred SLO fraction",
        "physical_inventory": "unavailable rather than inferred from desired/ready",
        "sealed_test_accessed": False, "model_fitting_performed": False,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.dataset, args.output), indent=2))
