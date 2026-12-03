#!/usr/bin/env python3
"""Execution-held-out D1 TRAIN comparison for the frozen forecaster and simple baselines."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modeling-common"))

import forecast_data as fd  # noqa: E402
from gatgru_inference import GATGRUPredictor  # noqa: E402
from research.evaluate_gatgru_d1_train_forecasts import (  # noqa: E402
    build_aligned_windows,
    score,
)
from research.verify_gatgru_d1_train_inference import (  # noqa: E402
    ARTIFACT_ROOT,
    D1_ROOT,
    load_d1_train_runs,
    sha256_file,
    verify_candidate_inputs,
)


CANDIDATE_PATH = ROOT / "research" / "p2" / "twin_candidate_v11_10.json"
CHECKPOINT = ARTIFACT_ROOT / "gatgru_selected_model_seed_4.pt"
REPORT_PATH = ROOT / "research" / "forecast_transfer_comparison.json"
EWMA_ALPHA = 0.30
TREND_HISTORY = 6
UNTRACED_SERVICE = "redis-cart"


def _fit_residual_calibrator(
    frozen: np.ndarray,
    persistence: np.ndarray,
    actual: np.ndarray,
    identities: list[dict],
) -> tuple[np.ndarray, dict]:
    result = np.empty_like(frozen)
    coefficients = []
    run_ids = sorted({row["run_id"] for row in identities})
    for held_out in run_ids:
        test = np.asarray([row["run_id"] == held_out for row in identities])
        train = ~test
        if not np.any(test) or not np.any(train):
            raise ValueError(f"invalid execution split for held-out run {held_out}")
        for horizon_index in range(frozen.shape[1]):
            for service_index in range(frozen.shape[2]):
                delta = (
                    frozen[train, horizon_index, service_index]
                    - persistence[train, service_index]
                ).astype(np.float64)
                residual = (
                    actual[train, horizon_index, service_index]
                    - persistence[train, service_index]
                ).astype(np.float64)
                x_mean = float(delta.mean())
                y_mean = float(residual.mean())
                centered = delta - x_mean
                variance = float(np.dot(centered, centered))
                beta = (
                    float(np.dot(centered, residual - y_mean) / variance)
                    if variance > 1e-12 else 0.0
                )
                alpha = y_mean - beta * x_mean
                test_delta = (
                    frozen[test, horizon_index, service_index]
                    - persistence[test, service_index]
                )
                result[test, horizon_index, service_index] = (
                    persistence[test, service_index]
                    + alpha + beta * test_delta
                )
                coefficients.append({
                    "held_out_run": held_out,
                    "horizon_sec": (horizon_index + 1) * fd.STEP_SEC,
                    "alpha": alpha,
                    "beta": beta,
                })
    return result, {"fold_count": len(run_ids), "coefficients": coefficients}


def _simple_baselines(
    node_windows: np.ndarray,
    predictor: GATGRUPredictor,
) -> dict[str, np.ndarray]:
    services = len(predictor.meta["services"])
    result = {}
    trend_axis = np.arange(TREND_HISTORY, dtype=np.float64)
    centered_axis = trend_axis - trend_axis.mean()
    denominator = float(np.dot(centered_axis, centered_axis))
    for target in predictor.meta["targets"]:
        feature_index = predictor.meta["node_features"].index(target)
        history = node_windows[..., feature_index].astype(np.float64)
        alpha = EWMA_ALPHA
        weights = alpha * (1 - alpha) ** np.arange(history.shape[1] - 1, -1, -1)
        weights /= weights.sum()
        ewma = np.einsum("w,bwn->bn", weights, history)
        recent = history[:, -TREND_HISTORY:, :]
        recent_center = recent - recent.mean(axis=1, keepdims=True)
        slope = np.einsum("w,bwn->bn", centered_axis, recent_center) / denominator
        last = recent[:, -1, :]
        result[f"ewma_{target}"] = np.repeat(
            np.maximum(ewma, 0)[:, None, :],
            predictor.horizon,
            axis=1,
        )
        result[f"trend_{target}"] = np.stack([
            np.maximum(last + slope * (step + 1), 0)
            for step in range(predictor.horizon)
        ], axis=1)
    if services != node_windows.shape[2]:
        raise ValueError("node window service dimension differs from checkpoint")
    return result


def _binary_metrics(predicted: np.ndarray, actual: np.ndarray) -> dict:
    predicted = predicted.astype(bool)
    actual = actual.astype(bool)
    tp = int(np.count_nonzero(predicted & actual))
    fp = int(np.count_nonzero(predicted & ~actual))
    fn = int(np.count_nonzero(~predicted & actual))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "actual_burst_count": int(np.count_nonzero(actual)),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall)
        if precision + recall else 0.0,
    }


def _evaluate(
    predictions: dict[str, np.ndarray],
    actual: np.ndarray,
    persistence: np.ndarray,
    identities: list[dict],
    predictor: GATGRUPredictor,
    residual_fit: dict,
) -> dict:
    targets = predictor.meta["targets"]
    services = predictor.meta["services"]
    output = {"targets": {}, "residual_calibrator": residual_fit}
    for target_index, target in enumerate(targets):
        output["targets"][target] = {}
        for horizon_sec in (30, 60):
            horizon_index = horizon_sec // fd.STEP_SEC - 1
            service_indices = [
                i for i, service in enumerate(services)
                if not (target == "rps_in" and service == UNTRACED_SERVICE)
            ]
            baseline_prediction = dict(predictions)
            baseline_prediction["persistence"] = np.repeat(
                persistence[:, None, :, :],
                predictor.horizon,
                axis=1,
            )
            target_result = {}
            for name, values in baseline_prediction.items():
                service_result = {}
                all_prediction = []
                all_truth = []
                per_run_mae = {}
                for service_index in service_indices:
                    service = services[service_index]
                    pred_values = values[
                        :, horizon_index, service_index, target_index
                    ]
                    truth = actual[:, horizon_index, service_index, target_index]
                    all_prediction.append(pred_values)
                    all_truth.append(truth)
                    service_result[service] = {
                        "n": int(len(truth)),
                        "metrics": score(pred_values, truth),
                    }
                for run_id in sorted({row["run_id"] for row in identities}):
                    selected = np.asarray([row["run_id"] == run_id for row in identities])
                    service_maes = [
                        score(
                            values[
                                selected, horizon_index, service_index, target_index
                            ],
                            actual[selected, horizon_index, service_index, target_index],
                        )["mae"]
                        for service_index in service_indices
                    ]
                    per_run_mae[run_id] = float(np.mean(service_maes))
                run_values = np.asarray(list(per_run_mae.values()), dtype=np.float64)
                pooled_prediction = np.concatenate(all_prediction)
                pooled_truth = np.concatenate(all_truth)
                service_macro = {
                    metric: float(np.mean([
                        service_result[service]["metrics"][metric]
                        for service in service_result
                    ]))
                    for metric in ("mae", "rmse", "bias")
                }
                service_result["__summary__"] = {
                    "pooled": score(pooled_prediction, pooled_truth),
                    "service_macro": service_macro,
                    "execution_service_macro_mae": per_run_mae,
                    "execution_mae_mean": float(run_values.mean()),
                    "execution_mae_sd": float(run_values.std(ddof=1)),
                }
                target_result[name] = service_result
            if target == "rps_in":
                burst_by_service = {}
                run_ids = sorted({row["run_id"] for row in identities})
                for service_index in service_indices:
                    service = services[service_index]
                    service_burst = {}
                    for held_out in run_ids:
                        test = np.asarray([row["run_id"] == held_out for row in identities])
                        train = ~test
                        threshold = float(np.quantile(
                            actual[train, :, service_index, target_index], 0.95
                        ))
                        truth = actual[test, horizon_index, service_index, target_index]
                        service_burst[held_out] = {
                            "threshold_from_other_d1_train_executions": threshold,
                            "models": {
                                name: _binary_metrics(
                                    values[
                                        test, horizon_index, service_index, target_index
                                    ] >= threshold,
                                    truth >= threshold,
                                )
                                for name, values in baseline_prediction.items()
                            },
                        }
                    burst_by_service[service] = service_burst
                target_result["burst_detection"] = {
                    "definition": (
                        "At each outer held-out execution, burst means target rps_in "
                        "at the forecast endpoint >= the other ten D1 TRAIN executions' "
                        "95th percentile for that service."
                    ),
                    "by_service_and_execution": burst_by_service,
                }
            output["targets"][target][str(horizon_sec)] = target_result
    return output


def run() -> dict:
    candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
    verified_source_hashes = verify_candidate_inputs(candidate)
    graph_metadata = json.loads(
        (ROOT / "configs" / "gatgru" / "graph_metadata.json").read_text(
            encoding="utf-8"
        )
    )
    predictor = GATGRUPredictor(
        CHECKPOINT,
        edges_named=[tuple(edge) for edge in graph_metadata["edges"]],
        device="cpu",
    )
    d1_runs, provenance = load_d1_train_runs(D1_ROOT / "campaign_order.json")
    fd.prepare_runs(d1_runs)
    for run in d1_runs:
        report = run["report"]
        expected = set(fd.SERVICES) - {UNTRACED_SERVICE}
        if (set(report.get("jaeger_services", {})) != expected
                or report.get("jaeger_failed_queries")
                or report.get("jaeger_truncated_windows", 0)):
            raise ValueError(f"{run['run_id']} failed D1 TRAIN query coverage")
    node, edge, actual, persistence, identities = build_aligned_windows(
        d1_runs, predictor
    )
    if len(identities) != actual.shape[0] or len(identities) != 2002:
        raise ValueError("unexpected D1 TRAIN aligned future-label population")

    frozen_raw = predictor.predict(node, edge)
    residual_fit = {}
    predictions: dict[str, np.ndarray] = {
        "gatgru_raw": frozen_raw,
        "gatgru_nonnegative": np.maximum(frozen_raw, 0),
    }
    residual_prediction = np.empty_like(frozen_raw)
    baselines = _simple_baselines(node, predictor)
    ewma_prediction = np.zeros_like(frozen_raw)
    trend_prediction = np.zeros_like(frozen_raw)
    for target_index, target in enumerate(predictor.meta["targets"]):
        calibrated, fit = _fit_residual_calibrator(
            frozen_raw[..., target_index],
            persistence[..., target_index],
            actual[..., target_index],
            identities,
        )
        residual_prediction[..., target_index] = calibrated
        residual_fit[target] = fit
        ewma_prediction[..., target_index] = baselines[f"ewma_{target}"]
        trend_prediction[..., target_index] = baselines[f"trend_{target}"]
    predictions["residual_to_persistence_calibrated"] = np.maximum(
        residual_prediction, 0
    )
    predictions["ewma"] = ewma_prediction
    predictions["trend"] = trend_prediction

    evaluation = _evaluate(
        predictions, actual, persistence, identities, predictor, residual_fit,
    )
    return {
        "schema": "d1-train-execution-held-out-forecast-comparison-v1",
        "checkpoint_sha256": sha256_file(CHECKPOINT),
        "candidate": candidate.get("candidate"),
        "candidate_source_hashes_verified": verified_source_hashes,
        "data_policy": {
            "runs": len(d1_runs),
            "forecast_windows": len(identities),
            "outer_validation": "leave one complete TRAIN execution out",
            "D1_validation_or_test_opened": False,
            "D0_TEST_read": False,
            "P2_outcomes_read": False,
            "frozen_checkpoint_modified": False,
            "scalers_refit": False,
            "measurement_correction": "none; D0 effective sampling is not identifiable",
            "residual_candidate": (
                "post-hoc OLS residual interpolation around persistence using frozen "
                "edge-aware GAT-GRU output; one intercept and slope per service/target/"
                "horizon, refit on the other ten executions in each outer fold"
            ),
            "baselines": {
                "persistence": "last observed target value",
                "ewma": f"fixed alpha={EWMA_ALPHA}; no target tuning",
                "trend": f"OLS linear trend over last {TREND_HISTORY} observed ticks; nonnegative projection",
            },
            "burst_threshold": "fold-specific 95th percentile from the other ten D1 TRAIN executions",
        },
        "execution_provenance": provenance,
        "evaluation": evaluation,
    }


if __name__ == "__main__":
    report = run()
    REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    summary = {}
    for target, horizons in report["evaluation"]["targets"].items():
        summary[target] = {}
        for horizon, models in horizons.items():
            summary[target][horizon] = {
                model: data["__summary__"]["service_macro"]
                for model, data in models.items()
                if isinstance(data, dict) and "__summary__" in data
            }
    print(json.dumps({
        "report": str(REPORT_PATH),
        "summary": summary,
        "folds": report["evaluation"]["residual_calibrator"],
    }, indent=2))
