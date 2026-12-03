"""Descriptive, non-training analysis of the frozen D1 profile store."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import statistics


def _p95(row):
    values = sorted(request["latency_ms"] for request in row["client_requests"])
    return values[math.ceil(0.95 * len(values)) - 1]


def analyze(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (directory / "profiles.jsonl").read_text(encoding="utf-8").splitlines()]
    groups, scenarios, execution_sizes = defaultdict(list), defaultdict(set), Counter()
    usable = [r for r in rows if r["observed_ready_total"] <= 17 and r["outcome_complete"]]
    for row in rows:
        scenarios[row["scenario"]].add(row["trace_group"])
        execution_sizes[row["execution_id"]] += 1
    for row in usable:
        key = (row["scenario"], tuple(sorted(row["replica_vector"].items())), row["scheduled_rps_asof"])
        groups[key].append(row)
    by_time = {(r["execution_id"], r["start_epoch"]): r for r in usable}
    pairs, independent, execution_errors = [], 0, defaultdict(list)
    for group in groups.values():
        for row in group:
            donors = [r for r in group if r["execution_id"] != row["execution_id"]]
            if any(r["trace_group"] != row["trace_group"] for r in donors):
                independent += 1
            previous = by_time.get((row["execution_id"], row["start_epoch"] - 10))
            if not donors or previous is None or previous["replica_vector"] != row["replica_vector"]:
                continue
            observed = _p95(row)
            donor_prediction = statistics.median(_p95(d) for d in donors)
            persistence = _p95(previous)
            pair = {"execution_id": row["execution_id"], "trace_group": row["trace_group"],
                    "scenario": row["scenario"], "start_epoch": row["start_epoch"],
                    "actual_p95_ms": observed, "donor_p95_ms": donor_prediction,
                    "persistence_p95_ms": persistence}
            pairs.append(pair)
            execution_errors[row["execution_id"]].append(
                (abs(observed - donor_prediction), abs(observed - persistence)))
    missing_nodes, missing_edges = Counter(), Counter()
    for row in rows:
        for service, values in row["services"].items():
            for name, value in values.items():
                if value is None:
                    missing_nodes[f"{service}:{name}"] += 1
        for edge, values in row["edges"].items():
            for name, value in values.items():
                if value is None:
                    missing_edges[f"{edge}:{name}"] += 1
    def execution_mae(index):
        if not execution_errors:
            return None
        return statistics.mean(statistics.mean(v[index] for v in group)
                               for group in execution_errors.values())
    report = {
        "schema": "profile-descriptive-validation-v1", "training_eligible": False,
        "population": {k: manifest[k] for k in (
            "profiles", "executions", "trace_groups", "configurations", "predictor_complete",
            "complete_outcome", "observed_ready_above_budget")},
        "complete_outcome_and_ready_within_budget": len(usable),
        "physical_budget_verified": sum(r["physical_budget_verified"] for r in rows),
        "trace_groups_by_scenario": {k: sorted(v) for k, v in scenarios.items()},
        "profiles_per_execution": dict(execution_sizes),
        "diagnostic_adjacencies": len(manifest["edges"]),
        "matched_independent_trace_rows": independent,
        "execution_heldout_same_scenario_exact_rate_rows": len(pairs),
        "execution_weighted_donor_p95_mae_ms": execution_mae(0),
        "execution_weighted_persistence_p95_mae_ms": execution_mae(1),
        "missing_nodes": dict(missing_nodes), "missing_edges": dict(missing_edges),
        "limitations": [
            "Execution-held-out rows in the same trace are not independent validation.",
            "Complete-within-bin outcomes select against long-running operations and are diagnostic only.",
            "Ready counts do not verify physical Pods or drain.",
            "Configuration adjacency and workload range overlap do not establish action effects.",
            "No supported counterfactual or rollout is inferred.",
        ],
    }
    return report, pairs
