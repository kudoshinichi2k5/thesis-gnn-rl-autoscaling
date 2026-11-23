#!/usr/bin/env python3
"""Kaggle-only comparison of observational grey-box candidates."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

from calibrate_greybox_kaggle import context, diagnostic_summary, example, fit_model, fit_strata
from greybox_performance import GreyboxPerformance, SERVICES


TARGETS = ("completion_p95_ms", "error_fraction", "slo_500ms_start_fraction", *("cpu_" + s for s in SERVICES))


def audit(rows):
    results = []
    observed = {row["key"] for row in rows}
    for action in sorted(observed | {s + ":-1" for s in SERVICES}):
        group = [row for row in rows if row["key"] == action]
        for target in TARGETS:
            selected = [row for row in group if target in row["targets"]]
            if not selected:
                results.append({"action": action, "target": target, "windows": 0,
                                "intervention_events": 0, "executions": 0, "trace_groups": 0,
                                "design_rank": None, "ridge_effective_df": None})
                continue
            matrix = np.stack([row["x"] for row in selected])
            rank = int(np.linalg.matrix_rank(np.column_stack((np.ones(len(matrix)), matrix))))
            scale = matrix.std(axis=0)
            scale[scale == 0] = 1
            design = np.column_stack((np.ones(len(matrix)), (matrix - matrix.mean(axis=0)) / scale))
            gram = design.T @ design
            penalty = np.eye(design.shape[1]) * 10
            penalty[0, 0] = 0
            ridge_df = float(np.trace(np.linalg.solve(gram + penalty, gram)))
            events = {(r["record"]["execution_id"], e["action_group_id"], e["service"])
                      for r in selected for e in r["record"]["actions"]}
            results.append({
                "action": action, "target": target, "windows": len(selected),
                "intervention_events": len(events),
                "executions": len({r["record"]["execution_id"] for r in selected}),
                "trace_groups": len({r["record"]["trace_group"] for r in selected}),
                "design_columns": matrix.shape[1] + 1, "design_rank": rank,
                "unregularized_residual_df": len(selected) - rank,
                "ridge_effective_df_alpha_10": ridge_df,
                "positive_error_operations": sum(r["error_count"] for r in selected),
                "interpretation": "windows are not independent; rank is descriptive, not statistical power",
            })
    return results


def compact(item, action_conditioned):
    x = item["x"]
    base = [x[0], x[1], x[2], sum(x[2:7]), sum(x[7:12]), x[12]]
    if action_conditioned:
        base.append(x[-1])
    return np.asarray(base, dtype=float)


def fit_compact(rows, conditioned):
    transformed = [{**item, "x": compact(item, conditioned)} for item in rows]
    return fit_model(transformed, "completion_p95_ms")


def metrics(records, field):
    groups = {}
    for unit in ("trace_group", "execution_id"):
        grouped = defaultdict(list)
        for row in records:
            grouped[row[unit]].append(abs(row[field] - row["actual"]))
        groups[unit + "_weighted_mae"] = (
            sum(sum(values) / len(values) for values in grouped.values()) / len(grouped)
            if grouped else None)
    return groups


def compare(rows):
    predictions = []
    traces = sorted({r["record"]["trace_group"] for r in rows})
    for trace in traces:
        train = [r for r in rows if r["record"]["trace_group"] != trace]
        test = [r for r in rows if r["record"]["trace_group"] == trace]
        blind = fit_compact(train, False)
        shared = fit_compact(train, True)
        strata = GreyboxPerformance(fit_strata(train))
        for item in test:
            record = item["record"]
            actual = item["targets"].get("completion_p95_ms")
            ctx = context(item)
            ctx.update(allow_scenario_extrapolation=True, allow_sparse_diagnostic=True)
            supported, reason = strata.support(ctx)
            out = {"execution_id": record["execution_id"], "trace_group": trace,
                   "scenario": record["scenario"], "start_epoch": record["start_epoch"],
                   "action": item["key"], "actual": actual, "support_reason": reason,
                   "timing": "retrospective_logged_command_epoch" if item["action"] else "no_action",
                   "action_exposure": item["exposure"], "comparable": False}
            if supported and blind is not None and shared is not None and actual is not None:
                try:
                    strat_prediction = strata.predict(ctx)
                    strat = strat_prediction["client_p95_ms"]
                    blind_interval = GreyboxPerformance._predict_one(blind, compact(item, False))[0]
                    shared_interval = GreyboxPerformance._predict_one(shared, compact(item, True))[0]
                except ValueError as exc:
                    if "numerically unstable model prediction" not in str(exc):
                        raise
                    out["support_reason"] = str(exc)
                else:
                    out.update(comparable=True, persistence=record["previous_completion_p95_ms"],
                               action_blind=blind_interval["point"], shared_action=shared_interval["point"],
                               stratified=strat["point"], action_blind_interval=blind_interval,
                               shared_action_interval=shared_interval, stratified_interval=strat,
                               stratified_error_interval=strat_prediction["client_error_fraction"],
                               stratified_slo_500ms_start_interval=strat_prediction["slo_violation_fraction"],
                               actual_slo_500ms_start=record["outcome"].get("slo_500ms_start"),
                               actual_error_count=item["error_count"],
                               actual_start_count=record["outcome"]["operation_starts"],
                               predicted_cpu_cores=strat_prediction["service_cpu_cores"],
                               sparse_diagnostic=item["key"] != "hold",
                               scenario_extrapolation="DEVELOPMENT_EXTRAPOLATION" in reason)
                    out["residuals_ms"] = {
                        name: out[name] - actual
                        for name in ("persistence", "action_blind", "shared_action", "stratified")
                    }
                    observations = {
                        "error_fraction": (item["error_count"] / record["outcome"]["operation_starts"]
                                           if "error_fraction" in item["targets"] else None),
                        "slo_500ms_start_fraction": (
                            record["outcome"]["slo_500ms_start"]["fraction"]
                            if "slo_500ms_start_fraction" in item["targets"] else None),
                        **{name: item["targets"].get(name) for name in TARGETS if name.startswith("cpu_")},
                    }
                    models = strata.artifact["strata"][item["key"]]["models"]
                    out["target_predictions"] = {}
                    for target, observed in observations.items():
                        if observed is None or target not in models:
                            continue
                        try:
                            interval, _ = GreyboxPerformance._predict_one(models[target], item["x"])
                        except ValueError as exc:
                            if "numerically unstable model prediction" not in str(exc):
                                raise
                            out["target_predictions"][target] = {"error": str(exc)}
                            continue
                        out["target_predictions"][target] = {
                            "actual": observed, "interval": interval,
                            "residual": interval["point"] - observed,
                        }
            predictions.append(out)
    summary = []
    for action in sorted({r["action"] for r in predictions}):
        for extrap in (False, True):
            population = [r for r in predictions if r["action"] == action and r["comparable"]
                          and r["scenario_extrapolation"] == extrap]
            report = {"action": action, "scenario_extrapolation": extrap,
                      "comparable_windows": len(population),
                      "heldout_windows": sum(r["action"] == action for r in predictions),
                      "interpretation": "sparse action strata are unsupported diagnostics" if action != "hold"
                      else "within marginal support, not causal"}
            for name in ("persistence", "action_blind", "shared_action", "stratified"):
                result = metrics(population, name)
                if name != "persistence":
                    result["interval_coverage"] = (
                        sum(r[name + "_interval"]["lower"] <= r["actual"] <=
                            r[name + "_interval"]["upper"] for r in population) / len(population)
                        if population else None)
                report[name] = result
            report["other_targets"] = {}
            for target in TARGETS[1:]:
                target_population = []
                for row in population:
                    value = row["target_predictions"].get(target)
                    if value is not None and "interval" in value:
                        target_population.append({
                            "trace_group": row["trace_group"], "execution_id": row["execution_id"],
                            "actual": value["actual"], "prediction": value["interval"]["point"],
                            "interval": value["interval"],
                        })
                details = metrics(target_population, "prediction")
                details["windows"] = len(target_population)
                details["interval_coverage"] = (
                    sum(r["interval"]["lower"] <= r["actual"] <= r["interval"]["upper"]
                        for r in target_population) / len(target_population)
                    if target_population else None)
                report["other_targets"][target] = details
            summary.append(report)
    return predictions, summary


def run(data: Path, manifest: Path, diagnostics: Path, output: Path):
    if not os.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
        raise RuntimeError("model fitting is permitted only on Kaggle")
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta["sealed_test_accessed"] is not False or hashlib.sha256(data.read_bytes()).hexdigest() != meta["aligned_sha256"]:
        raise ValueError("input hash or sealed TEST policy failed")
    raw = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line]
    eligible = [r for r in raw if r["fit_eligible"] and r["split"] == "train" and r["role"] == "study"]
    items = [result for row in eligible if (result := example(row)) is not None]
    if len({r["record"]["trace_group"] for r in items}) < 2:
        raise ValueError("held-out evaluation requires multiple trace groups")
    output.mkdir(parents=True, exist_ok=False)
    predictions, scores = compare(items)
    artifact = fit_strata(items)
    artifact["data_sha256"] = meta["aligned_sha256"]
    blind, shared = fit_compact(items, False), fit_compact(items, True)
    (output / "greybox_parameters.json").write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output / "shared_candidate.json").write_text(json.dumps({
        "action_blind": blind, "shared_upscale": shared, "autonomous_training_eligible": False,
        "base_features": ["log1p_scheduled_rate_asof", "log1p_previous_completion_p95",
                          "frontend_ready", "total_controlled_ready", "total_controlled_pending",
                          "frontend_previous_cpu_cores"],
        "shared_extra_feature": "retrospective_upscale_exposure",
        "caveat": "shared action exposure assumes transfer across services; association, not causal",
    }, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output / "heldout_predictions.jsonl").write_text(
        "".join(json.dumps(row, allow_nan=False) + "\n" for row in predictions), encoding="utf-8")
    action_rows = [r for r in predictions if r["action"] != "hold"]
    (output / "conditional_action_windows.jsonl").write_text(
        "".join(json.dumps(row, allow_nan=False) + "\n" for row in action_rows), encoding="utf-8")
    report = {
        "schema": "greybox-calibration-report-v2", "fit_examples": len(items),
        "audit": audit(items), "same_rows_comparison": scores,
        "diagnostics": diagnostic_summary(diagnostics),
        "conditional_action_scope": "one-step with retrospective logged command timestamp; not policy-available or exact API acceptance",
        "multi_step_action_rollout": "unavailable: D1 physical inventory incomplete; no verified lifecycle model for action",
        "uncertainty": "Ridge residual and parameter intervals assume independent windows; trace clustering and sparse-action uncertainty underestimated",
        "baselines": "persistence, pooled ridge without exposure, shared single upscale exposure, stratified ridge",
        "baseline_comparison_population": "completion-cohort p95 only; error and SLO models reported separately",
        "validation": "D1 TRAIN trace-group held-out development; not independent validation",
        "autonomous_training_eligible": False,
    }
    (output / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    result = {"schema": "greybox-calibration-results-v2", "input_sha256": meta["aligned_sha256"],
              "autonomous_training_eligible": False,
              "files_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(output.iterdir()) if p.is_file()}}
    (output / "result_manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--diagnostics-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.data, args.manifest, args.diagnostics_dir, args.output), indent=2))
