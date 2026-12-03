#!/usr/bin/env python3
"""Train a separate 120-second D1 development forecaster without touching PPO."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modeling-common"))
sys.path.insert(0, str(ROOT / "research"))

import train_gatgru_d1_candidates as base
import forecast_data as fd
import forecast_torch as ft
from gatgru_inference import GATGRUPredictor
from research.evaluate_gatgru_d1_train_forecasts import score


HORIZON_STEPS = 12
HORIZONS_SEC = (90, 120)
OUTPUT_ROOT = ROOT / "research" / "gatgru_d1_extended_horizon_v1"


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def _aligned_horizon_windows(
    runs: list[dict],
    raw_runs: dict[str, dict[str, np.ndarray]],
    predictor: GATGRUPredictor,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict]]:
    node_indices = [fd.NF.index(name) for name in predictor.meta["node_features"]]
    edge_indices = [fd.EF.index(name) for name in predictor.meta["edge_features"]]
    target_indices = [fd.NF.index(name) for name in predictor.meta["targets"]]
    nodes, edges, targets, identities = [], [], [], []
    for run in runs:
        run_id = run["run_id"]
        node = raw_runs[run_id]["node"]
        edge = raw_runs[run_id]["edge"]
        stop = len(node) - predictor.window - HORIZON_STEPS + 1
        if stop <= 0:
            raise ValueError(f"{run_id} has no 120-second future-label windows")
        for offset in range(stop):
            first = offset + predictor.window
            nodes.append(node[offset:offset + predictor.window, :, node_indices])
            edges.append(edge[offset:offset + predictor.window, :, edge_indices])
            targets.append(node[first:first + HORIZON_STEPS, :, target_indices])
            identities.append({
                "run_id": run_id,
                "scenario": run["scenario"],
                "window_start_after_warmup": offset,
            })
    return (
        np.asarray(nodes, dtype=np.float32),
        np.asarray(edges, dtype=np.float32),
        np.asarray(targets, dtype=np.float32),
        identities,
    )


def _build_extended_transfer_model(predictor: GATGRUPredictor) -> torch.nn.Module:
    config = ft.model_args(predictor.meta["config"])
    model = ft.build_model(
        "gatgru",
        config,
        len(predictor.meta["node_features"]),
        len(predictor.meta["edge_features"]),
        predictor.edges_index,
        HORIZON_STEPS,
    )
    source = predictor.model.state_dict()
    destination = model.state_dict()
    with torch.no_grad():
        for name, value in source.items():
            if name in {"head.weight", "head.bias"}:
                count = value.shape[0]
                destination[name][:count].copy_(value)
            else:
                if destination[name].shape != value.shape:
                    raise ValueError(f"frozen backbone shape mismatch for {name}")
                destination[name].copy_(value)
    model.load_state_dict(destination)
    return model


def _predict_absolute(
    model: torch.nn.Module,
    node: np.ndarray,
    edge: np.ndarray,
    indices: np.ndarray,
    scalers: dict,
) -> np.ndarray:
    model.eval()
    outputs = []
    with torch.inference_mode():
        for start in range(0, len(indices), 256):
            selected = indices[start:start + 256]
            outputs.append(model(
                torch.from_numpy(node[selected]),
                torch.from_numpy(edge[selected]),
            ).cpu().numpy())
    return fd.invert_scaler(np.concatenate(outputs), scalers["target"])


def _fit_fold(
    predictor: GATGRUPredictor,
    node_raw: np.ndarray,
    edge_raw: np.ndarray,
    actual: np.ndarray,
    run_ids: np.ndarray,
    fold_index: int,
    test_ids: list[str],
    validation_id: str,
    output_dir: Path,
    max_epochs: int,
    patience: int,
) -> tuple[np.ndarray, dict]:
    outer_train_ids = sorted(set(run_ids) - set(test_ids))
    fit_ids = [run_id for run_id in outer_train_ids if run_id != validation_id]
    fit_indices = np.flatnonzero(np.isin(run_ids, fit_ids))
    validation_indices = np.flatnonzero(run_ids == validation_id)
    test_indices = np.flatnonzero(np.isin(run_ids, test_ids))
    scalers = predictor.meta["scalers"]
    node_scaled, edge_scaled, target_scaled = base._scale_windows(
        node_raw, edge_raw, actual, scalers
    )
    config = {
        **predictor.meta["config"],
        **base.TRAINING_CONFIG,
        "lr": base.TRAINING_CONFIG["transfer_lr"],
        "max_epochs": max_epochs,
        "patience": patience,
    }
    torch.manual_seed(4026 + fold_index)
    model = _build_extended_transfer_model(predictor)
    best, history_frame = ft.train_model(
        model,
        base._window_dict(node_scaled, edge_scaled, target_scaled, fit_indices),
        base._window_dict(node_scaled, edge_scaled, target_scaled, validation_indices),
        config,
        True,
        device="cpu",
        seed=4026 + fold_index,
    )
    history = history_frame.to_dict("records")
    prediction = _predict_absolute(
        model, node_scaled, edge_scaled, test_indices, scalers
    )
    if not np.isfinite(prediction).all():
        raise FloatingPointError(f"extended model emitted non-finite predictions in fold {fold_index}")
    fold_dir = output_dir / f"fold_{fold_index:02d}"
    fold_dir.mkdir(exist_ok=False)
    history_path = fold_dir / "training_history.csv"
    _write_csv(history_path, history, list(history[0]))
    checkpoint_path = fold_dir / "extended_transfer.pt"
    with checkpoint_path.open("xb") as stream:
        torch.save({
            "state_dict": model.state_dict(),
            "meta": {
                "horizon_sec": HORIZON_STEPS * fd.STEP_SEC,
                "frozen_checkpoint_sha256": base._sha256(base.CHECKPOINT),
                "run_split": {
                    "fit": fit_ids,
                    "inner_validation": [validation_id],
                    "outer_test": test_ids,
                },
                "config": config,
                "selection_val_mae_scaled": best,
                "epochs_trained": len(history),
                "head_initialization": (
                    "first 6x2 frozen D0 horizon outputs copied; "
                    "new +70..+120 second output rows randomly initialized"
                ),
            },
        }, stream)
    metadata = {
        "fold": fold_index,
        "test_executions": test_ids,
        "fit_executions": fit_ids,
        "inner_validation_execution": validation_id,
        "fit_window_count": len(fit_indices),
        "validation_window_count": len(validation_indices),
        "test_window_count": len(test_indices),
        "epochs_trained": len(history),
        "selection_val_mae_scaled": best,
        "checkpoint_sha256": _sha256(checkpoint_path),
        "history_sha256": _sha256(history_path),
        "inference_ms_per_window": base._inference_latency(
            model, "finetuned", node_raw, edge_raw, None, scalers,
            int(test_indices[0]),
        ),
    }
    return prediction, metadata


def _baselines(node_raw: np.ndarray, predictor: GATGRUPredictor) -> dict[str, np.ndarray]:
    target_positions = [
        predictor.meta["node_features"].index(target)
        for target in predictor.meta["targets"]
    ]
    history = node_raw[..., target_positions].astype(np.float64)
    persistence = history[:, -1]
    weights = 0.30 * (1.0 - 0.30) ** np.arange(history.shape[1] - 1, -1, -1)
    weights /= weights.sum()
    ewma = np.einsum("w,bwnk->bnk", weights, history)
    recent = history[:, -6:, :, :]
    x = np.arange(recent.shape[1], dtype=np.float64)
    x -= x.mean()
    slope = np.einsum(
        "w,bwnk->bnk", x, recent - recent.mean(axis=1, keepdims=True)
    ) / np.dot(x, x)
    return {
        "persistence": np.repeat(persistence[:, None], HORIZON_STEPS, axis=1),
        "ewma": np.repeat(np.maximum(ewma, 0.0)[:, None], HORIZON_STEPS, axis=1),
        "trend": np.stack([
            np.maximum(persistence + slope * (step + 1), 0.0)
            for step in range(HORIZON_STEPS)
        ], axis=1),
    }


def _metric_rows(
    predictions: dict[str, np.ndarray],
    actual: np.ndarray,
    identities: list[dict],
    services: list[str],
    targets: list[str],
) -> list[dict]:
    rows = []
    run_ids = np.asarray([row["run_id"] for row in identities])
    scenarios = np.asarray([row["scenario"] for row in identities])
    groups = [("overall", "all", np.ones(len(identities), dtype=bool), list(range(len(services))))]
    groups += [
        ("service", service, np.ones(len(identities), dtype=bool), [index])
        for index, service in enumerate(services)
    ]
    groups += [
        ("workload", scenario, scenarios == scenario, list(range(len(services))))
        for scenario in sorted(set(scenarios))
    ]
    groups += [
        ("execution", run_id, run_ids == run_id, list(range(len(services))))
        for run_id in sorted(set(run_ids))
    ]
    for scenario in sorted(set(scenarios)):
        groups += [
            ("service_workload", f"{service}|{scenario}", scenarios == scenario, [index])
            for index, service in enumerate(services)
        ]
    for run_id in sorted(set(run_ids)):
        groups += [
            ("service_execution", f"{service}|{run_id}", run_ids == run_id, [index])
            for index, service in enumerate(services)
        ]

    for model_name, values in predictions.items():
        for target_index, target in enumerate(targets):
            for horizon_sec in HORIZONS_SEC:
                horizon_index = horizon_sec // fd.STEP_SEC - 1
                for group_type, group_value, mask, service_indices in groups:
                    eligible = [
                        index for index in service_indices
                        if not (target == "rps_in" and services[index] == base.UNTRACED_SERVICE)
                    ]
                    if not eligible or not np.any(mask):
                        continue
                    predicted = values[mask, horizon_index, :, target_index][:, eligible]
                    truth = actual[mask, horizon_index, :, target_index][:, eligible]
                    rows.append({
                        "model": model_name,
                        "group_type": group_type,
                        "group": group_value,
                        "target": target,
                        "horizon_sec": horizon_sec,
                        "service": (
                            services[eligible[0]]
                            if group_type in {"service", "service_workload", "service_execution"}
                            else "ALL"
                        ),
                        "sample_count": int(predicted.size),
                        **score(predicted.reshape(-1), truth.reshape(-1)),
                    })
    return rows


def _burst_rows(
    predictions: dict[str, np.ndarray],
    actual: np.ndarray,
    identities: list[dict],
    raw_runs: dict[str, dict[str, np.ndarray]],
    predictor: GATGRUPredictor,
    folds: list[list[str]],
    run_fold: dict[str, int],
) -> tuple[list[dict], list[dict]]:
    services = predictor.meta["services"]
    targets = predictor.meta["targets"]
    rps_index = targets.index("rps_in")
    raw_rps_index = fd.NF.index("rps_in")
    service_index = {service: index for index, service in enumerate(services)}
    sample_lookup = {
        (row["run_id"], row["window_start_after_warmup"]): index
        for index, row in enumerate(identities)
    }
    thresholds: dict[tuple[int, str], float] = {}
    for fold_index, test_ids in enumerate(folds):
        fit_ids = [
            run_id for run_id, assigned in run_fold.items()
            if assigned != fold_index
        ]
        for service in services:
            if service == base.UNTRACED_SERVICE:
                continue
            raw = np.concatenate([
                raw_runs[run_id]["node"][:, service_index[service], raw_rps_index]
                for run_id in fit_ids
            ])
            thresholds[(fold_index, service)] = float(np.quantile(raw, 0.95))

    burst_counts: dict[tuple[str, int, str], list[int]] = {}
    for model in predictions:
        for horizon in HORIZONS_SEC:
            for service in services:
                if service != base.UNTRACED_SERVICE:
                    burst_counts[(model, horizon, service)] = [0, 0, 0, 0]
    for sample_index, identity in enumerate(identities):
        fold_index = run_fold[identity["run_id"]]
        for service, service_index_value in service_index.items():
            if service == base.UNTRACED_SERVICE:
                continue
            threshold = thresholds[(fold_index, service)]
            for horizon in HORIZONS_SEC:
                hi = horizon // fd.STEP_SEC - 1
                truth = actual[sample_index, hi, service_index_value, rps_index] >= threshold
                for model, values in predictions.items():
                    predicted = values[sample_index, hi, service_index_value, rps_index] >= threshold
                    cell = burst_counts[(model, horizon, service)]
                    cell[0] += int(predicted and truth)
                    cell[1] += int(predicted and not truth)
                    cell[2] += int(not predicted and truth)
                    cell[3] += int(truth)

    burst = []
    for (model, horizon, service), (tp, fp, fn, total) in sorted(burst_counts.items()):
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        burst.append({
            "model": model,
            "horizon_sec": horizon,
            "service": service,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "actual_burst_windows": total,
            "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        })

    leads: dict[str, list[float]] = {model: [] for model in predictions}
    for fold_index, test_ids in enumerate(folds):
        for run_id in test_ids:
            samples = [
                index for index, identity in enumerate(identities)
                if identity["run_id"] == run_id
            ]
            for service in services:
                if service == base.UNTRACED_SERVICE:
                    continue
                si = service_index[service]
                threshold = thresholds[(fold_index, service)]
                series = raw_runs[run_id]["node"][:, si, raw_rps_index]
                positive = series >= threshold
                events = [
                    index for index in range(len(positive))
                    if positive[index] and (index == 0 or not positive[index - 1])
                    and index >= predictor.window
                ]
                for event_start in events:
                    for model, values in predictions.items():
                        detected = None
                        for lead_steps in range(HORIZONS_SEC[-1] // fd.STEP_SEC, 0, -1):
                            window_start = event_start - lead_steps - predictor.window + 1
                            sample_index = sample_lookup.get((run_id, window_start))
                            if sample_index is None:
                                continue
                            if values[
                                sample_index, lead_steps - 1, si, rps_index
                            ] >= threshold:
                                detected = lead_steps * fd.STEP_SEC
                                break
                        leads[model].append(float(detected or 0.0))
    lead_rows = []
    for model, values in sorted(leads.items()):
        detected_values = [value for value in values if value > 0]
        lead_rows.append({
            "model": model,
            "burst_event_count": len(values),
            "detected_event_count": len(detected_values),
            "event_recall": len(detected_values) / len(values) if values else 0.0,
            "median_lead_sec": float(np.median(detected_values)) if detected_values else None,
            "mean_lead_sec": float(np.mean(detected_values)) if detected_values else None,
            "max_horizon_sec": HORIZONS_SEC[-1],
            "lead_definition": "largest 10-second horizon through 120s crossing fold-training q95 at event onset",
        })
    return burst, lead_rows


def run(mode: str = "full", run_label: str | None = None) -> dict:
    if mode not in {"pilot", "full"}:
        raise ValueError("mode must be pilot or full")
    torch.set_num_threads(min(4, max(1, torch.get_num_threads())))
    predictor, runs, provenance, raw_runs, _, _, _, _ = base._load_training_data()
    node_raw, edge_raw, actual, identities = _aligned_horizon_windows(
        runs, raw_runs, predictor
    )
    if not all(np.isfinite(array).all() for array in (node_raw, edge_raw, actual)):
        raise ValueError("extended-horizon development arrays contain non-finite values")
    run_ids = np.asarray([row["run_id"] for row in identities])
    all_folds = base.stratified_group_folds(identities, fold_count=5)
    selected_count = 1 if mode == "pilot" else 5
    folds = all_folds[:selected_count]
    run_fold = {
        run_id: fold_index
        for fold_index, fold in enumerate(all_folds)
        for run_id in fold
    }
    stage = "pilot" if mode == "pilot" else "grouped_5fold"
    output = OUTPUT_ROOT / (f"{stage}_{run_label}" if run_label else stage)
    output.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(4026)
    max_epochs, patience = (3, 2) if mode == "pilot" else (15, 4)

    baselines = _baselines(node_raw, predictor)
    predictions = {
        **baselines,
        "transfer_extended_raw": np.full_like(actual, np.nan),
        "transfer_extended_projected": np.full_like(actual, np.nan),
    }
    folds_report = []
    for fold_index, test_ids in enumerate(folds):
        outer_train_ids = sorted(set(run_ids) - set(test_ids))
        validation_id = base.select_inner_validation_run(
            outer_train_ids,
            {run["run_id"]: run["scenario"] for run in runs},
            fold_index,
        )
        started = time.perf_counter()
        raw_prediction, metadata = _fit_fold(
            predictor, node_raw, edge_raw, actual, run_ids,
            fold_index, test_ids, validation_id, output, max_epochs, patience,
        )
        indices = np.flatnonzero(np.isin(run_ids, test_ids))
        predictions["transfer_extended_raw"][indices] = raw_prediction
        predictions["transfer_extended_projected"][indices] = np.maximum(raw_prediction, 0.0)
        metadata["elapsed_sec"] = time.perf_counter() - started
        folds_report.append(metadata)
        print(
            f"fold={fold_index} test_runs={len(test_ids)} "
            f"elapsed_sec={metadata['elapsed_sec']:.1f}"
        )

    if mode == "full":
        if not np.isfinite(predictions["transfer_extended_raw"]).all():
            raise RuntimeError("extended transfer predictions are incomplete")
        selected = np.arange(len(identities))
        selected_ids = set(run_ids)
    else:
        selected_ids = set(folds[0])
        selected = np.flatnonzero(np.isin(run_ids, list(selected_ids)))
    eval_predictions = {
        name: values[selected] for name, values in predictions.items()
    }
    eval_actual = actual[selected]
    eval_identities = [identities[index] for index in selected]
    metrics = _metric_rows(
        eval_predictions, eval_actual, eval_identities,
        predictor.meta["services"], predictor.meta["targets"],
    )
    burst, lead = _burst_rows(
        eval_predictions, eval_actual, eval_identities, raw_runs, predictor,
        folds, run_fold,
    )
    _write_csv(output / "extended_horizon_metrics.csv", metrics, [
        "model", "group_type", "group", "target", "horizon_sec", "service",
        "sample_count", "mae", "rmse", "bias",
    ])
    _write_csv(output / "extended_burst_metrics.csv", burst, [
        "model", "horizon_sec", "service", "tp", "fp", "fn",
        "actual_burst_windows", "precision", "recall", "f1",
    ])
    _write_csv(output / "extended_burst_lead_time.csv", lead, [
        "model", "burst_event_count", "detected_event_count", "event_recall",
        "median_lead_sec", "mean_lead_sec", "max_horizon_sec", "lead_definition",
    ])
    prediction_path = output / "predictions.npz"
    np.savez_compressed(
        prediction_path,
        **{f"prediction_{name}": values[selected] for name, values in predictions.items()},
        actual=eval_actual,
        run_id=np.asarray([row["run_id"] for row in eval_identities]),
        scenario=np.asarray([row["scenario"] for row in eval_identities]),
        window_start_after_warmup=np.asarray([
            row["window_start_after_warmup"] for row in eval_identities
        ], dtype=np.int32),
        services=np.asarray(predictor.meta["services"]),
        targets=np.asarray(predictor.meta["targets"]),
        horizon_sec=np.arange(1, HORIZON_STEPS + 1, dtype=np.int32) * fd.STEP_SEC,
    )
    report = {
        "schema": "gatgru-d1-extended-horizon-development-v1",
        "mode": mode,
        "horizon_sec": HORIZONS_SEC[-1],
        "evaluation_horizons_sec": list(HORIZONS_SEC),
        "data_policy": {
            "source": "D1 TRAIN study runs only",
            "execution_count": len(set(run_ids)),
            "window_count": len(identities),
            "outer_grouping": "complete execution",
            "inner_validation": "one execution per outer fold",
            "validation_or_test_runs_opened": False,
            "sealed_test_opened": False,
            "ppo_modified_or_trained": False,
            "frozen_checkpoint_modified": False,
            "sampling_correction_applied": False,
        },
        "architecture": {
            "candidate": "Edge-aware GAT-GRU extended horizon, D0 encoder/recurrent initialization",
            "output_horizon_steps": HORIZON_STEPS,
            "frozen_horizon_steps": predictor.horizon,
            "head_initialization": (
                "first six D0 horizon outputs copied; new longer-horizon outputs initialized "
                "randomly, then all weights fine-tuned on each D1 TRAIN fold"
            ),
            "training": {
                "max_epochs": max_epochs,
                "patience": patience,
                "optimizer": "AdamW",
                "selection": "inner execution validation MAE in frozen D0 target scale",
            },
        },
        "forecasts": {
            "metrics": metrics,
            "burst_metrics": burst,
            "burst_lead_time": lead,
            "inference_latency_ms_per_window_by_fold": [
                {
                    "fold": row["fold"],
                    "inference_ms_per_window": row["inference_ms_per_window"],
                }
                for row in folds_report
            ],
        },
        "folds": folds_report,
        "raw_run_provenance": provenance,
        "prediction_sha256": _sha256(prediction_path),
        "limitations": [
            "The original frozen checkpoint has no native +90/+120s outputs.",
            "Extended-horizon metrics are a separate D1 development experiment.",
            "Results do not establish causal action effects or closed-loop control validity.",
        ],
    }
    _write_json(output / "training_report.json", report)
    print(json.dumps({
        "output": str(output),
        "execution_count": len(selected_ids),
        "window_count": len(selected),
        "fold_count": len(folds),
        "forecast_metric_rows": len(metrics),
        "burst_metric_rows": len(burst),
    }, sort_keys=True))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("pilot", "full"), default="full")
    parser.add_argument("--run-label")
    args = parser.parse_args(argv)
    if args.run_label and not all(char.isalnum() or char in "-_" for char in args.run_label):
        raise ValueError("run label may contain only letters, numbers, hyphens and underscores")
    run(args.mode, args.run_label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
