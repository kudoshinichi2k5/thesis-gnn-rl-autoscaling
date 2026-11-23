"""Kaggle-only descriptive matched-trace calibration, never PPO training.

Inputs must be explicitly classified as calibration or untouched independent
validation before this script is run. Existing D2/v5 diagnostic data do not
become independent validation simply because they are in separate files.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
from collections import defaultdict
from pathlib import Path


TARGETS = ("client_p95_ms", "client_error_fraction", "slo_violation_fraction")


def validate_pairs(rows: list[dict]) -> None:
    seen = set()
    executions = {}
    pair_windows = set()
    groups: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        split = row.get("split")
        if split not in {"calibration", "independent_validation"}:
            raise ValueError("only prespecified calibration and independent validation pairs are allowed")
        for key in ("trace_group", "workload_support_id", "baseline_vector_sha256", "pair_id"):
            if not isinstance(row.get(key), str) or not row[key]:
                raise ValueError(f"missing {key}")
        if not re.fullmatch(r"[0-9a-f]{64}", row["trace_group"]) or not re.fullmatch(
                r"[0-9a-f]{64}", row["baseline_vector_sha256"]):
            raise ValueError("trace group and baseline vector must be SHA-256 identities")
        if row["pair_id"] in seen:
            raise ValueError("duplicate pair identity")
        seen.add(row["pair_id"])
        groups[split].add(row["trace_group"])
        action = row.get("action")
        if (not isinstance(action, dict) or not isinstance(action.get("service"), str)
                or not action["service"] or type(action.get("from")) is not int
                or type(action.get("to")) is not int or action["from"] < 1
                or abs(action["to"] - action["from"]) != 1):
            raise ValueError("pair requires a single-service, single-step action")
        if row.get("cohort") != "client_operation_start" or row.get("window_sec") not in (10, 30):
            raise ValueError("pair cohort or window contract differs")
        tolerance = row.get("registered_alignment_tolerance_sec")
        offset = row.get("actual_action_alignment_difference_sec")
        if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float))
                or not math.isfinite(tolerance) or tolerance < 0
                or isinstance(offset, bool) or not isinstance(offset, (int, float))
                or not math.isfinite(offset) or abs(offset) > tolerance):
            raise ValueError("pair actual action alignment exceeds its registered tolerance")
        for arm in ("hold", "intervention"):
            data = row.get(arm)
            if (not isinstance(data, dict) or data.get("trace_group") != row["trace_group"]
                    or data.get("baseline_vector_sha256") != row["baseline_vector_sha256"]
                    or not isinstance(data.get("execution_id"), str) or not data["execution_id"]):
                raise ValueError("pair trace, baseline or execution identity differs")
            if not isinstance(data.get("source_artifact_sha256"), str) or not re.fullmatch(
                    r"[0-9a-f]{64}", data["source_artifact_sha256"]):
                raise ValueError("missing source artifact SHA-256")
            starts, errors = data.get("operation_starts"), data.get("error_operations")
            violations, censored = data.get("slo_violations"), data.get("censored")
            if (any(type(value) is not int for value in (starts, errors, violations, censored))
                    or starts <= 0 or not 0 <= errors <= starts
                    or not 0 <= violations <= starts or censored != 0):
                raise ValueError("invalid or censored start-cohort counters")
            for name in TARGETS:
                value = data.get(name)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or value < 0
                        or (name != "client_p95_ms" and value > 1)):
                    raise ValueError(f"invalid {arm} {name}")
            if (not math.isclose(data["client_error_fraction"], errors / starts, abs_tol=1e-12)
                    or not math.isclose(data["slo_violation_fraction"], violations / starts, abs_tol=1e-12)):
                raise ValueError("reported fractions differ from start-cohort counters")
        hold_id, action_id = row["hold"]["execution_id"], row["intervention"]["execution_id"]
        if hold_id == action_id:
            raise ValueError("hold and intervention must use distinct executions")
        signature = (hold_id, action_id, row["trace_group"], split, row["baseline_vector_sha256"],
                     action["service"], action["from"], action["to"])
        if (signature, row["window_sec"]) in pair_windows:
            raise ValueError("execution identity is reused for the same pair and horizon")
        pair_windows.add((signature, row["window_sec"]))
        for execution in (hold_id, action_id):
            if execution in executions and executions[execution] != signature:
                raise ValueError("execution identity is reused across distinct pairs")
            executions[execution] = signature
    if groups["calibration"] & groups["independent_validation"]:
        raise ValueError("trace group crosses calibration and validation")


def calibrate(rows: list[dict], *, repetitions: int = 1000, seed: int = 20261120) -> dict:
    if not os.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
        raise RuntimeError("calibration is permitted only in Kaggle")
    validate_pairs(rows)
    if repetitions < 100:
        raise ValueError("at least 100 bootstrap replicates are required")
    partitions: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        action = row["action"]
        key = (action["service"], action["from"], action["to"],
               row["baseline_vector_sha256"], row["workload_support_id"], row["window_sec"])
        partitions[key][row["split"]].append(row)
    results = []
    rng = random.Random(seed)
    for key, splits in sorted(partitions.items()):
        train = splits["calibration"]
        valid = splits["independent_validation"]
        trace_groups = sorted({row["trace_group"] for row in train})
        if len(trace_groups) < 2 or not valid:
            results.append({"context": key, "status": "BLOCKED_INSUFFICIENT_INDEPENDENT_TRACE_GROUPS"})
            continue
        effects = {}
        for target in TARGETS:
            by_trace = {
                trace: sum(row["intervention"][target] - row["hold"][target]
                           for row in train if row["trace_group"] == trace)
                       / sum(row["trace_group"] == trace for row in train)
                for trace in trace_groups
            }
            mean = sum(by_trace.values()) / len(by_trace)
            boot = sorted(sum(by_trace[rng.choice(trace_groups)] for _ in trace_groups) / len(trace_groups)
                          for _ in range(repetitions))
            validation_error = sum(
                abs((row["intervention"][target] - row["hold"][target]) - mean) for row in valid
            ) / len(valid)
            effects[target] = {"point": mean, "bootstrap_low": boot[int(repetitions * 0.025)],
                               "bootstrap_high": boot[min(repetitions - 1, int(repetitions * 0.975))],
                               "validation_effect_mae": validation_error}
        results.append({"context": key, "status": "DESCRIPTIVE_DEVELOPMENT_ONLY",
                        "calibration_trace_groups": len(trace_groups),
                        "validation_trace_groups": len({r["trace_group"] for r in valid}),
                        "effects": effects, "autonomous_training_eligible": False})
    return {"schema": "paired-trace-response-calibration-v1", "results": results,
            "interpretation": "matched descriptive contrasts; not causal identification or autonomous rollout validation",
            "provenance_limitation": "input identities and counters are schema-checked, not independently verified against source artifacts"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.pairs.read_text(encoding="utf-8").splitlines() if line.strip()]
    result = calibrate(rows)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
