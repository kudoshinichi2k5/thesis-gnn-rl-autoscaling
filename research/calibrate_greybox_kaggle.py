#!/usr/bin/env python3
"""Fit D1 TRAIN observational grey-box models on Kaggle, never at import time."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

from greybox_performance import GreyboxPerformance, SCHEMA, SERVICES, action_key, features


def example(row):
    if not row["previous_completion_p95_available"] or row["scheduled_rate_previous_10s"] is None:
        return None
    actions = row["actions"]
    if len(actions) > 1:
        return None
    action = {}
    exposure = 0.0
    if actions:
        event = actions[0]
        action[event["service"]] = event["delta_replicas"]
        try:
            action_key(action)
        except ValueError:
            return None
        exposure = (row["end_epoch"] - event["epoch"]) / (row["end_epoch"] - row["start_epoch"])
    try:
        state = row["state"]
        cpu = {s: state[s]["cpu_cores"] for s in SERVICES}
        x = features(row["scheduled_rate_previous_10s"], row["previous_completion_p95_ms"], state, cpu, exposure)
    except (TypeError, KeyError, ValueError):
        return None
    outcome = row["outcome"]
    starts = outcome["operation_starts"]
    errors = outcome["http_errors"] + outcome["transport_errors"]
    if starts < 0 or errors < 0 or errors > starts:
        raise ValueError(f"invalid client counters: {row['execution_id']}")
    targets = {}
    if outcome["completion_p95_available"]:
        targets["completion_p95_ms"] = outcome["completion_p95_ms"]
    if starts and outcome["unfinished_starts"] == 0:
        targets["error_fraction"] = (errors + 0.5) / (starts + 1)
    slo = outcome.get("slo_500ms_start")
    if slo is not None and slo.get("fraction") is not None:
        targets["slo_500ms_start_fraction"] = (slo["violations_observed"] + 0.5) / (slo["starts"] + 1)
    for service in SERVICES:
        if state[service]["next_cpu_cores"] is not None:
            targets["cpu_" + service] = state[service]["next_cpu_cores"]
    return {"record": row, "x": x, "action": action, "exposure": exposure,
            "key": action_key(action), "targets": targets,
            "error_count": errors}


def fit_model(rows, target, alpha=10.0):
    chosen = [r for r in rows if target in r["targets"]]
    if target == "error_fraction" and not any(r["error_count"] > 0 for r in chosen):
        return None
    if target == "slo_500ms_start_fraction" and not any(
            r["record"]["outcome"]["slo_500ms_start"]["violations_observed"] > 0 for r in chosen):
        return None
    if not chosen:
        return None
    matrix = np.stack([r["x"] for r in chosen])
    mean = matrix.mean(axis=0)
    scale = matrix.std(axis=0)
    scale[scale == 0] = 1.0
    design = np.column_stack((np.ones(len(matrix)), (matrix - mean) / scale))
    rank = int(np.linalg.matrix_rank(design))
    if len(chosen) < 2:
        return None
    values = np.asarray([r["targets"][target] for r in chosen], dtype=float)
    if not np.isfinite(values).all() or np.any(values < 0):
        raise ValueError(f"invalid target: {target}")
    if target in {"error_fraction", "slo_500ms_start_fraction"}:
        if np.any(values <= 0) or np.any(values >= 1):
            raise ValueError("invalid smoothed error rate")
        y = np.log(values / (1 - values))
        transform = "logit"
    else:
        y = np.log1p(values)
        transform = "log1p"
    penalty = np.eye(design.shape[1]) * alpha
    penalty[0, 0] = 0
    gram = design.T @ design
    inverse = np.linalg.inv(gram + penalty)
    coef = inverse @ design.T @ y
    residual = y - design @ coef
    effective = inverse @ gram
    residual_df = float(len(y) - 2 * np.trace(effective) + np.trace(effective @ effective))
    if residual_df <= 0:
        return None
    variance = float(residual @ residual / residual_df)
    covariance = variance * inverse @ gram @ inverse
    return {
        "feature_mean": mean.tolist(), "feature_scale": scale.tolist(),
        "coefficients": coef.tolist(), "parameter_covariance": covariance.tolist(),
        "observation_noise_std": math.sqrt(variance), "transform": transform,
        "sample_count": len(chosen), "design_rank": rank,
        "residual_effective_df": residual_df,
        "trace_groups": len({r["record"]["trace_group"] for r in chosen}),
        "positive_error_operations": sum(r["error_count"] for r in chosen) if target == "error_fraction" else None,
        "uncertainty_caveat": "ridge residual covariance assumes independent windows; trace clustering not accounted for",
    }


def fit_strata(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["key"]].append(row)
    strata = {}
    targets = ["completion_p95_ms", "error_fraction", "slo_500ms_start_fraction"] + ["cpu_" + s for s in SERVICES]
    for key, group in groups.items():
        matrix = np.stack([r["x"] for r in group])
        models = {}
        for target in targets:
            fitted = fit_model(group, target)
            if fitted is not None:
                models[target] = fitted
        strata[key] = {
            "sample_count": len(group),
            "trace_groups": len({r["record"]["trace_group"] for r in group}),
            "scenarios": sorted({r["record"]["scenario"] for r in group}),
            "ready_vectors": [list(vector) for vector in sorted({
                tuple(int(r["record"]["state"][s]["ready"]) for s in SERVICES) for r in group
            })],
            "feature_min": matrix.min(axis=0).tolist(), "feature_max": matrix.max(axis=0).tolist(),
            "models": models,
            "support_status": ("SPARSE_UNSUPPORTED" if key != "hold" and
                               (len(group) <= np.linalg.matrix_rank(np.column_stack((np.ones(len(matrix)), matrix)))
                                or len({r["record"]["trace_group"] for r in group}) < 2)
                               else "OBSERVATIONAL_ONLY"),
        }
    return {"schema": SCHEMA, "training_population": "D1_TRAIN",
            "autonomous_training_eligible": False, "strata": strata,
            "limitations": ["observational strata are not causal",
                            "SLO fraction unavailable where raw cohort is unrecovered; per-Pod drain unavailable",
                            "marginal bounds do not prove multivariate support",
                            "ridge parameter covariance is not trace-clustered"]}


def context(item, previous=None, state=None):
    row = item["record"]
    if previous is None:
        previous = {"client_p95_ms": {"point": row["previous_completion_p95_ms"]},
                    "service_cpu_cores": {s: row["state"][s]["cpu_cores"] for s in SERVICES}}
    if state is None:
        state = row["state"]
    return {"elapsed_sec": 30, "state": {"lifecycle": state}, "previous_performance": previous,
            "workload": {"designed_rate_asof": row["scheduled_rate_previous_10s"], "scenario": row["scenario"]},
            "action": item["action"], "action_exposure": item["exposure"],
            "action_timing_source": ("retrospective_logged_command_epoch" if item["action"] else "no_action")}


def evaluate(rows):
    groups = sorted({r["record"]["trace_group"] for r in rows})
    predictions = []
    rollouts = []
    for trace in groups:
        train = [r for r in rows if r["record"]["trace_group"] != trace]
        test = [r for r in rows if r["record"]["trace_group"] == trace]
        fitted = GreyboxPerformance(fit_strata(train))
        pooled = fit_model(train, "completion_p95_ms")
        for item in test:
            record = item["record"]
            ctx = context(item)
            ctx["allow_scenario_extrapolation"] = True
            ctx["allow_sparse_diagnostic"] = True
            ok, reason = fitted.support(ctx)
            prediction = None
            if ok:
                try:
                    prediction = fitted.predict(ctx)
                except ValueError as exc:
                    if "numerically unstable model prediction" not in str(exc):
                        raise
                    ok, reason = False, str(exc)
            pooled_p95 = None
            if pooled:
                try:
                    pooled_p95 = GreyboxPerformance._predict_one(pooled, item["x"])[0]["point"]
                except ValueError as exc:
                    if "numerically unstable model prediction" not in str(exc):
                        raise
            predictions.append({
                "execution_id": record["execution_id"], "trace_group": trace,
                "start_epoch": record["start_epoch"], "stratum": item["key"],
                "scenario": record["scenario"], "extrapolation": "DEVELOPMENT_EXTRAPOLATION" in reason,
                "prediction_available": ok, "reason": reason,
                "within_scenario_support": ok and "DEVELOPMENT_EXTRAPOLATION" not in reason,
                "actual_p95_ms": item["targets"].get("completion_p95_ms"),
                "predicted_p95_ms": prediction["client_p95_ms"]["point"] if prediction else None,
                "persistence_p95_ms": record["previous_completion_p95_ms"],
                "pooled_ridge_p95_ms": pooled_p95,
                "actual_error_fraction": ((record["outcome"]["http_errors"] + record["outcome"]["transport_errors"])
                                          / record["outcome"]["operation_starts"])
                    if record["outcome"]["operation_starts"] and not record["outcome"]["unfinished_starts"] else None,
                "predicted_error_fraction": (prediction["client_error_fraction"]["point"]
                                             if prediction and prediction["client_error_fraction"] else None),
                "actual_cpu_cores": {s: record["state"][s]["next_cpu_cores"] for s in SERVICES},
                "predicted_cpu_cores": prediction["service_cpu_cores"] if prediction else {},
            })
        sequences = defaultdict(list)
        for item in test:
            sequences[item["record"]["execution_id"]].append(item)
        for sequence in sequences.values():
            sequence.sort(key=lambda item: item["record"]["start_epoch"])
            for start in range(len(sequence)):
                first = sequence[start]
                state = first["record"]["state"]
                if any(state[s]["pending"] != 0 or state[s]["desired"] != state[s]["ready"] for s in SERVICES):
                    continue
                previous = None
                for horizon, item in enumerate(sequence[start:start + 3], start=1):
                    if item["action"] or item["record"]["start_epoch"] != first["record"]["start_epoch"] + (horizon - 1) * 30:
                        break
                    ctx = context(item, previous=previous, state=state)
                    ctx["allow_scenario_extrapolation"] = True
                    ok, reason = fitted.support(ctx)
                    if not ok:
                        rollouts.append({"trace_group": trace, "execution_id": first["record"]["execution_id"],
                                         "start_epoch": first["record"]["start_epoch"], "horizon": horizon,
                                         "prediction_available": False, "reason": reason})
                        break
                    try:
                        prediction = fitted.predict(ctx)
                    except ValueError as exc:
                        if "numerically unstable model prediction" not in str(exc):
                            raise
                        rollouts.append({"trace_group": trace, "execution_id": first["record"]["execution_id"],
                                         "start_epoch": first["record"]["start_epoch"], "horizon": horizon,
                                         "prediction_available": False, "reason": str(exc)})
                        break
                    actual = item["targets"].get("completion_p95_ms")
                    rollouts.append({"trace_group": trace, "execution_id": first["record"]["execution_id"],
                                     "start_epoch": first["record"]["start_epoch"], "horizon": horizon,
                                     "prediction_available": True, "reason": reason, "actual_p95_ms": actual,
                                     "predicted_p95_ms": prediction["client_p95_ms"]["point"]})
                    if set(prediction["service_cpu_cores"]) != set(SERVICES):
                        break
                    previous = prediction
    scores = []
    for key in sorted({p["stratum"] for p in predictions}):
        selected = [p for p in predictions if p["stratum"] == key]
        matched = [p for p in selected if p["prediction_available"] and p["actual_p95_ms"] is not None]
        def mae(field):
            return (sum(abs(p[field] - p["actual_p95_ms"]) for p in matched) / len(matched)
                    if matched and all(p[field] is not None for p in matched) else None)
        errors = [p for p in selected if p["actual_error_fraction"] is not None and
                  p["predicted_error_fraction"] is not None]
        cpu_scores = {}
        for service in SERVICES:
            cpu_rows = [p for p in selected if p["actual_cpu_cores"][service] is not None and
                        service in p["predicted_cpu_cores"]]
            cpu_scores[service] = {
                "count": len(cpu_rows),
                "mae_cores": (sum(abs(p["actual_cpu_cores"][service] - p["predicted_cpu_cores"][service])
                                  for p in cpu_rows) / len(cpu_rows) if cpu_rows else None),
            }
        scores.append({"stratum": key, "heldout_rows": len(selected), "predicted_rows": len(matched),
                       "within_scenario_supported_rows": sum(p["within_scenario_support"] for p in matched),
                       "scenario_extrapolation_rows": sum(p["extrapolation"] for p in matched),
                       "greybox_mae_ms": mae("predicted_p95_ms"),
                       "persistence_mae_ms": mae("persistence_p95_ms"),
                       "pooled_ridge_mae_ms": mae("pooled_ridge_p95_ms"),
                       "error_count": len(errors),
                       "error_fraction_mae": (sum(abs(p["actual_error_fraction"] - p["predicted_error_fraction"])
                                                  for p in errors) / len(errors) if errors else None),
                       "cpu": cpu_scores})
    rollout_scores = []
    for horizon in (1, 2, 3):
        selected = [r for r in rollouts if r["horizon"] == horizon]
        matched = [r for r in selected if r["prediction_available"] and r["actual_p95_ms"] is not None]
        rollout_scores.append({
            "horizon_steps": horizon, "attempted": len(selected), "predicted": len(matched),
            "scenario_extrapolation": sum("DEVELOPMENT_EXTRAPOLATION" in r["reason"] for r in matched),
            "mae_ms": (sum(abs(r["actual_p95_ms"] - r["predicted_p95_ms"]) for r in matched) / len(matched)
                       if matched else None),
        })
    return predictions, scores, rollouts, rollout_scores


def diagnostic_summary(directory: Path):
    source = json.loads((directory / "source_provenance.json").read_text(encoding="utf-8"))
    files = ("d2_pilot_windows_enriched.csv", "v5_transitions_30s.jsonl", "v5_action_alignment.json")
    for name in files:
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != source["output_sha256"][name]:
            raise ValueError(f"diagnostic hash mismatch: {name}")
    with (directory / files[0]).open(encoding="utf-8-sig", newline="") as stream:
        d2_rows = sum(1 for _ in csv.DictReader(stream))
    v5_rows = [json.loads(line) for line in (directory / files[1]).read_text(encoding="utf-8").splitlines() if line]
    down = json.loads((directory / files[2]).read_text(encoding="utf-8"))["DOWN_2_TO_1"]["actual_action_10s"]
    return {
        "role": "D2/v5 diagnostic only, never fit or independent validation",
        "d2_completion_cohort_windows": d2_rows, "v5_start_cohort_windows": len(v5_rows),
        "v5_down_actual_action_10s_starts": down["operation_starts"],
        "v5_down_actual_action_10s_errors": down["http_errors"] + down["transport_errors"],
        "model_scoring": "not comparable: D2/v5 lack complete as-of features required by D1 model",
    }


def run(data: Path, manifest: Path, output: Path, diagnostics: Path | None = None):
    if not os.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
        raise RuntimeError("model fitting is permitted only on Kaggle")
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta["sealed_test_accessed"] is not False or hashlib.sha256(data.read_bytes()).hexdigest() != meta["aligned_sha256"]:
        raise ValueError("data hash or sealed TEST policy failed")
    raw = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line]
    eligible = [r for r in raw if r["fit_eligible"] and r["split"] == "train" and r["role"] == "study"]
    examples = [item for row in eligible if (item := example(row)) is not None]
    if not examples:
        raise ValueError("no eligible D1 TRAIN modeling examples")
    groups = {r["record"]["trace_group"] for r in examples}
    if len(groups) < 2:
        raise ValueError("trace-held-out evaluation requires at least two trace groups")
    output.mkdir(parents=True, exist_ok=False)
    predictions, scores, rollouts, rollout_scores = evaluate(examples)
    model = fit_strata(examples)
    model["data_sha256"] = meta["aligned_sha256"]
    model["source_manifest_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    (output / "greybox_parameters.json").write_text(json.dumps(model, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output / "heldout_predictions.jsonl").write_text(
        "".join(json.dumps(p, allow_nan=False) + "\n" for p in predictions), encoding="utf-8")
    (output / "conditional_hold_rollouts.jsonl").write_text(
        "".join(json.dumps(p, allow_nan=False) + "\n" for p in rollouts), encoding="utf-8")
    report = {
        "schema": "greybox-calibration-report-v1", "model_fitting": "Kaggle only",
        "fit_examples": len(examples), "eligible_panel_rows": len(eligible),
        "heldout_trace_groups": len(groups), "scores": scores,
        "validation_role": "D1 TRAIN trace-group held-out development; unseen scenario extrapolation flagged; not independent validation",
        "preprocessing": "as-of scheduled rate, completion p95, ready/pending and current CPU; no future realized arrivals",
        "conditional_rollout": {
            "scope": "hold-only performance recursion; no future factual CPU, p95 or replica state injected",
            "scores": rollout_scores,
            "limitation": "not full structural rollout: D1 physical inventory and counterfactual service workload unavailable",
        },
        "unavailable_targets": ["SLO violation fraction", "per-Pod drain", "memory and edge telemetry"],
        "diagnostics": diagnostic_summary(diagnostics) if diagnostics else "not supplied",
        "autonomous_training_eligible": False,
    }
    (output / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    result_manifest = {
        "schema": "greybox-calibration-results-v1",
        "input_sha256": meta["aligned_sha256"],
        "files_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(output.iterdir()) if path.is_file()
        },
        "autonomous_training_eligible": False,
    }
    (output / "result_manifest.json").write_text(
        json.dumps(result_manifest, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--diagnostics-dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.data, args.manifest, args.output, args.diagnostics_dir), indent=2))
