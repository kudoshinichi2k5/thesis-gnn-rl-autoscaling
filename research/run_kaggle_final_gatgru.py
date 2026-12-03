#!/usr/bin/env python3
"""Kaggle-only fixed-epoch final D1 GAT-GRU fit and paired edge ablation.

Importing this module does not train. Call the explicit functions only in the
Kaggle notebook; local validation should be limited to syntax and data checks.
"""
from __future__ import annotations

import copy
import csv
import datetime
import hashlib
import json
import math
import os
import statistics
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from research import train_gatgru_d1_candidates as candidates
import forecast_data as fd
import forecast_torch as ft
from gatgru_inference import GATGRUPredictor


FINAL_EPOCHS_EXPECTED = 14
FINAL_SEED = 2026


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"refusing to write an empty result: {path}")
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def _append_training_log(path: Path, event: str, **fields) -> None:
    record = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "event": event,
        **fields,
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")


def _device(value: str) -> torch.device:
    if value == "auto":
        value = "cuda" if torch.cuda.is_available() else "cpu"
    selected = torch.device(value)
    if selected.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but is unavailable in this Kaggle session")
    return selected


def _cv_report_and_epoch() -> tuple[dict, list[dict], list[int], int]:
    grouped = candidates.OUTPUT_ROOT / "grouped_5fold"
    report_path = grouped / "training_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    folds = report.get("folds", [])
    if len(folds) != 5 or report.get("data_policy", {}).get("source") != "D1 TRAIN study runs only":
        raise ValueError("the five-fold D1 TRAIN development report is missing or incompatible")
    manifest = json.loads(
        (candidates.D1_ROOT / "campaign_order.json").read_text(encoding="utf-8")
    )
    run_ids = {
        row["cell_id"] for row in manifest.get("executions", [])
        if row.get("split") == "train" and row.get("role") == "study"
    }
    _validate_development_folds(folds, run_ids)
    selected_fit_epochs = []
    for fold_index in range(5):
        history_path = (
            grouped / f"fold_{fold_index:02d}"
            / f"finetuned_fold_{fold_index:02d}_history.csv"
        )
        with history_path.open("r", encoding="utf-8-sig", newline="") as stream:
            history = list(csv.DictReader(stream))
        if not history or not {"epoch", "val_mae"} <= set(history[0]):
            raise ValueError(f"invalid inner-validation history: {history_path}")
        best_row = min(history, key=lambda row: (float(row["val_mae"]), int(row["epoch"])))
        selected_fit_epochs.append(int(best_row["epoch"]) + 1)
    # Median over all five inner-validation selections; never choose an outer fold.
    selected_epochs = int(statistics.median(selected_fit_epochs))
    if selected_epochs != FINAL_EPOCHS_EXPECTED:
        raise ValueError(
            f"development histories imply {selected_epochs} epochs, "
            f"expected frozen rule result {FINAL_EPOCHS_EXPECTED}"
        )
    return report, folds, selected_fit_epochs, selected_epochs


def _validate_development_folds(folds: list[dict], expected_run_ids: set[str]) -> None:
    if len(expected_run_ids) != 11:
        raise ValueError("the D1 TRAIN manifest must contain 11 unique executions")
    outer_test_ids = []
    for index, fold in enumerate(folds):
        test = fold.get("outer_test_executions", [])
        outer_train = fold.get("outer_train_executions", [])
        fit = fold.get("fit_executions", [])
        validation = fold.get("inner_validation_execution")
        if (
            len(test) != len(set(test))
            or len(outer_train) != len(set(outer_train))
            or len(fit) != len(set(fit))
            or not isinstance(validation, str)
        ):
            raise ValueError(f"fold {index} contains duplicate or malformed execution IDs")
        test_ids, train_ids, fit_ids = set(test), set(outer_train), set(fit)
        validation_ids = {validation}
        if (
            test_ids & train_ids
            or test_ids | train_ids != expected_run_ids
            or validation_ids & fit_ids
            or validation_ids | fit_ids != train_ids
        ):
            raise ValueError(f"fold {index} has overlapping or incomplete execution partitions")
        outer_test_ids.extend(test)
    if len(outer_test_ids) != len(expected_run_ids) or set(outer_test_ids) != expected_run_ids:
        raise ValueError("outer test folds must cover each D1 TRAIN execution exactly once")


def _training_signature(
    predictor: GATGRUPredictor,
    provenance: list[dict],
    selected_epochs: int,
    device: torch.device,
) -> dict:
    return {
        "schema": "kaggle-gatgru-d1-final-fit-v1",
        "seed": FINAL_SEED,
        "selected_epochs": selected_epochs,
        "device": str(device),
        "frozen_d0_checkpoint_sha256": _sha256(candidates.CHECKPOINT),
        "d1_train_input_provenance": provenance,
        "training_config": {
            **candidates.TRAINING_CONFIG,
            "lr": candidates.TRAINING_CONFIG["transfer_lr"],
            "batch_size": 32,
            "loss": "Huber(delta=1) on D0-scaled targets",
            "scalers": "frozen D0 scalers; no D1 refit",
        },
        "feature_contract": {
            "node_features": predictor.meta["node_features"],
            "edge_features": predictor.meta["edge_features"],
            "targets": predictor.meta["targets"],
            "services": predictor.meta["services"],
            "correct_coverage": False,
        },
    }


def _atomic_torch_save(payload: dict, destination: Path) -> None:
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    torch.save(payload, temporary)
    os.replace(temporary, destination)


def _rng_state() -> dict:
    return {
        "numpy": np.random.get_state(),
        "torch_cpu": torch.get_rng_state(),
        "torch_cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }


def _restore_rng_state(state: dict) -> None:
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch_cpu"])
    if state.get("torch_cuda") is not None:
        if not torch.cuda.is_available():
            raise RuntimeError("resume checkpoint contains CUDA RNG state but CUDA is unavailable")
        torch.cuda.set_rng_state_all(state["torch_cuda"])


def _predict_native(
    model: nn.Module,
    node: np.ndarray,
    edge: np.ndarray,
    indices: np.ndarray,
    scalers: dict,
    device: torch.device,
) -> np.ndarray:
    model.eval()
    outputs = []
    with torch.inference_mode():
        for start in range(0, len(indices), 256):
            selected = indices[start:start + 256]
            xb = torch.from_numpy(node[selected]).to(device)
            eb = torch.from_numpy(edge[selected]).to(device)
            outputs.append(model(xb, eb).cpu().numpy())
    if not outputs:
        return np.empty(
            (0, fd.HORIZON, len(fd.SERVICES), len(fd.TARGETS)),
            dtype=np.float32,
        )
    return fd.invert_scaler(
        np.concatenate(outputs, axis=0), scalers["target"]
    )


def run_final_fit(
    output_dir: str | Path,
    device: str = "auto",
    resume: bool = True,
) -> dict:
    """Fine-tune D0 GAT-GRU on all D1 TRAIN windows for the frozen 14 epochs."""
    device_obj = _device(device)
    torch.set_num_threads(min(4, max(1, torch.get_num_threads())))
    torch.manual_seed(FINAL_SEED)
    np.random.seed(FINAL_SEED)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(FINAL_SEED)
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True

    predictor, runs, provenance, _, node_raw, edge_raw, actual, identities = (
        candidates._load_training_data()
    )
    if len(runs) != 11 or len({row["run_id"] for row in identities}) != 11:
        raise ValueError("final fit requires exactly 11 D1 TRAIN executions")
    cv_report, _, inner_selected_epochs, selected_epochs = _cv_report_and_epoch()
    scalers = predictor.meta["scalers"]
    x_scaled, e_scaled, y_scaled = candidates._scale_windows(
        node_raw, edge_raw, actual, scalers
    )
    train_data = {"X": x_scaled, "E": e_scaled, "Y": y_scaled}
    config = {
        **predictor.meta["config"],
        **candidates.TRAINING_CONFIG,
        "lr": candidates.TRAINING_CONFIG["transfer_lr"],
        "max_epochs": selected_epochs,
        "batch_size": 32,
        "patience": candidates.TRAINING_CONFIG["patience"],
    }
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    log_path = output / "training.log"
    _append_training_log(
        log_path, "fit_started", device=str(device_obj),
        selected_epochs=selected_epochs, resume=resume,
    )
    signature = _training_signature(predictor, provenance, selected_epochs, device_obj)
    signature["development_selection"] = {
        "training_report_sha256": _sha256(
            candidates.OUTPUT_ROOT / "grouped_5fold" / "training_report.json"
        ),
        "inner_fold_history_sha256": [
            _sha256(
                candidates.OUTPUT_ROOT / "grouped_5fold" / f"fold_{fold:02d}"
                / f"finetuned_fold_{fold:02d}_history.csv"
            )
            for fold in range(5)
        ],
        "inner_validation_best_epoch_counts": inner_selected_epochs,
        "median_selected_epoch_count": selected_epochs,
    }
    signature_path = output / "run_config.json"
    latest_path = output / "latest_training_state.pt"
    if signature_path.exists():
        prior = json.loads(signature_path.read_text(encoding="utf-8"))
        if prior != signature:
            raise ValueError("existing Kaggle output was produced by a different data/config signature")
        if latest_path.exists() and not resume:
            raise FileExistsError("checkpoint exists; set resume=True or choose a new output directory")
    else:
        _write_json(signature_path, signature)

    model = copy.deepcopy(predictor.model).to(device_obj)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config["lr"],
        weight_decay=config["weight_decay"],
    )
    history = []
    completed_epochs = 0
    if latest_path.is_file():
        if not resume:
            raise FileExistsError(latest_path)
        saved = torch.load(latest_path, map_location=device_obj, weights_only=False)
        if saved.get("signature") != signature:
            raise ValueError("resume checkpoint signature does not match this run")
        model.load_state_dict(saved["state_dict"], strict=True)
        optimizer.load_state_dict(saved["optimizer_state_dict"])
        history = saved["history"]
        completed_epochs = int(saved["completed_epochs"])
        if "rng_state" not in saved:
            raise ValueError("resume checkpoint predates exact RNG restoration; use a new output directory")
        _restore_rng_state(saved["rng_state"])
        _append_training_log(
            log_path, "checkpoint_resumed", completed_epochs=completed_epochs,
        )

    loader_loss = nn.HuberLoss(delta=1.0)
    for epoch in range(completed_epochs, selected_epochs):
        model.train()
        loader = ft.loader(
            train_data, True, config["batch_size"], True, seed=FINAL_SEED + epoch
        )
        loss_sum = 0.0
        count = 0
        started = time.perf_counter()
        for xb, eb, yb in loader:
            xb, eb, yb = xb.to(device_obj), eb.to(device_obj), yb.to(device_obj)
            optimizer.zero_grad(set_to_none=True)
            loss = loader_loss(model(xb, eb), yb)
            if not torch.isfinite(loss):
                raise FloatingPointError(f"non-finite training loss at epoch {epoch}")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), config["grad_clip"])
            optimizer.step()
            loss_sum += float(loss.detach().item()) * len(xb)
            count += len(xb)
        if count != len(train_data["X"]):
            raise RuntimeError("training loader did not visit every TRAIN window exactly once")
        history.append({
            "epoch": epoch,
            "train_huber_scaled": loss_sum / count,
            "training_window_count": count,
            "elapsed_sec": time.perf_counter() - started,
        })
        _atomic_torch_save({
            "signature": signature,
            "completed_epochs": epoch + 1,
            "state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "history": history,
            "rng_state": _rng_state(),
        }, latest_path)
        message = (
            f"epoch={epoch + 1}/{selected_epochs} "
            f"train_huber_scaled={history[-1]['train_huber_scaled']:.6f}"
        )
        print(message)
        _append_training_log(
            log_path, "epoch_completed", epoch=epoch + 1,
            training_huber_scaled=history[-1]["train_huber_scaled"],
            elapsed_sec=history[-1]["elapsed_sec"],
        )

    if completed_epochs > selected_epochs:
        raise ValueError("resume checkpoint has more epochs than the frozen training rule")
    if len(history) != selected_epochs:
        raise RuntimeError("final fit did not complete the frozen epoch count")
    if not all(math.isfinite(row["train_huber_scaled"]) for row in history):
        raise FloatingPointError("training curve contains a non-finite value")

    model_meta = copy.deepcopy(predictor.meta)
    model_meta["config"] = {
        **model_meta["config"],
        **config,
    }
    model_meta["training"] = {
        **signature,
        "selection_rule": "median number of epochs at minimum inner-validation val_mae across all five grouped folds",
        "inner_fold_selected_fit_epochs": inner_selected_epochs,
        "selected_epoch_count": selected_epochs,
        "fit_execution_ids": sorted({row["run_id"] for row in identities}),
        "no_independent_evaluation_claim": True,
        "projection": "projected=max(raw,0); raw predictions are preserved",
        "sampling_correction_applied": False,
        "ppo_modified_or_trained": False,
    }
    final_checkpoint = output / "final_gatgru_finetuned.pt"
    _atomic_torch_save(
        {"state_dict": model.state_dict(), "meta": model_meta}, final_checkpoint
    )
    _write_csv(output / "training_curve.csv", history)

    graph_metadata = json.loads(
        candidates.GRAPH_METADATA_PATH.read_text(encoding="utf-8")
    )
    final_predictor = GATGRUPredictor(
        final_checkpoint, edges_named=graph_metadata["edges"], device=str(device_obj)
    )
    raw_predictions = final_predictor.predict(node_raw, edge_raw)
    projected_predictions = np.maximum(raw_predictions, 0.0)
    if not np.isfinite(raw_predictions).all():
        raise FloatingPointError("final inference emitted non-finite raw forecasts")
    np.savez_compressed(
        output / "d1_train_predictions_raw_and_projected.npz",
        raw=raw_predictions,
        projected=projected_predictions,
        actual=actual,
        run_id=np.asarray([row["run_id"] for row in identities]),
        scenario=np.asarray([row["scenario"] for row in identities]),
        window_start_after_warmup=np.asarray([
            row["window_start_after_warmup"] for row in identities
        ], dtype=np.int32),
        services=np.asarray(final_predictor.meta["services"]),
        targets=np.asarray(final_predictor.meta["targets"]),
        horizon_sec=np.arange(1, final_predictor.horizon + 1, dtype=np.int32) * fd.STEP_SEC,
    )
    result = {
        "schema": "kaggle-gatgru-d1-final-fit-result-v1",
        "training_report_sha256": _sha256(
            candidates.OUTPUT_ROOT / "grouped_5fold" / "training_report.json"
        ),
        "run_config": signature,
        "training_epochs_completed": len(history),
        "training_curve": history,
        "model_artifact": final_checkpoint.name,
        "model_artifact_sha256": _sha256(final_checkpoint),
        "prediction_artifact": "d1_train_predictions_raw_and_projected.npz",
        "prediction_artifact_sha256": _sha256(
            output / "d1_train_predictions_raw_and_projected.npz"
        ),
        "prediction_use": "TRAIN-window descriptive predictions only; not independent evaluation",
        "frozen_d0_checkpoint_sha256": _sha256(candidates.CHECKPOINT),
        "edge_contribution_evaluation": "run run_edge_ablation separately; no superiority claim from the final fit",
        "outer_fold_results_are_development_only": True,
        "ppo_modified_or_trained": False,
    }
    _write_json(output / "final_fit_report.json", result)
    _append_training_log(
        log_path, "fit_completed", model_sha256=result["model_artifact_sha256"],
        prediction_sha256=result["prediction_artifact_sha256"],
    )
    return result


def _predict_selected(
    model: nn.Module,
    x: np.ndarray,
    e: np.ndarray,
    indices: np.ndarray,
    scalers: dict,
    device: torch.device,
) -> np.ndarray:
    return _predict_native(model, x, e, indices, scalers, device)


def _historical_finetuned_fold_config(fold_index: int, fold: dict) -> dict:
    checkpoint_path = (
        candidates.OUTPUT_ROOT / "grouped_5fold" / f"fold_{fold_index:02d}"
        / f"finetuned_fold_{fold_index:02d}.pt"
    )
    saved = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    meta = saved.get("meta", {})
    split = meta.get("run_split", {})
    if (
        meta.get("candidate") != "finetuned"
        or meta.get("fold") != fold_index
        or set(split.get("outer_test", [])) != set(fold["outer_test_executions"])
        or split.get("inner_validation") != [fold["inner_validation_execution"]]
        or set(split.get("fit", [])) != set(fold["fit_executions"])
    ):
        raise ValueError(f"historical fine-tuning checkpoint does not match fold {fold_index}")
    config = meta.get("config")
    if not isinstance(config, dict):
        raise ValueError(f"historical fold {fold_index} has no training config")
    expected = {
        "lr": candidates.TRAINING_CONFIG["transfer_lr"],
        "weight_decay": candidates.TRAINING_CONFIG["weight_decay"],
        "batch_size": candidates.TRAINING_CONFIG["batch_size"],
        "max_epochs": candidates.TRAINING_CONFIG["max_epochs"],
        "patience": candidates.TRAINING_CONFIG["patience"],
        "grad_clip": candidates.TRAINING_CONFIG["grad_clip"],
    }
    if any(config.get(name) != value for name, value in expected.items()):
        raise ValueError(f"historical fold {fold_index} training budget/config changed")
    return config


def run_edge_ablation(
    output_dir: str | Path,
    device: str = "auto",
) -> dict:
    """Fine-tune paired no-edge-feature GAT-GRU models on the same five folds."""
    device_obj = _device(device)
    torch.set_num_threads(min(4, max(1, torch.get_num_threads())))
    predictor, runs, _, _, node_raw, edge_raw, actual, identities = (
        candidates._load_training_data()
    )
    cv_report, cv_folds, _, selected_epochs = _cv_report_and_epoch()
    run_ids_per_window = np.asarray([row["run_id"] for row in identities])
    all_run_ids = set(run_ids_per_window)
    scalers = predictor.meta["scalers"]
    x_scaled, e_scaled, y_scaled = candidates._scale_windows(
        node_raw, edge_raw, actual, scalers
    )
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(
            f"edge-ablation output directory is not empty: {output}"
        )
    output.mkdir(parents=True, exist_ok=True)
    raw_all = np.full_like(actual, np.nan, dtype=np.float32)
    projected_all = np.full_like(actual, np.nan, dtype=np.float32)
    edge_aware_raw_all = np.full_like(actual, np.nan, dtype=np.float32)
    edge_aware_projected_all = np.full_like(actual, np.nan, dtype=np.float32)
    edge_rows = []
    history_summaries = []
    edge_keys = {
        key for key in predictor.model.state_dict()
        if key.endswith("lin_edge.weight")
    }
    if not edge_keys:
        raise ValueError("frozen checkpoint has no edge-feature parameters to ablate")

    for fold_index, fold in enumerate(cv_folds):
        test_ids = sorted(fold["outer_test_executions"])
        outer_train_ids = sorted(all_run_ids - set(test_ids))
        inner_val_id = fold["inner_validation_execution"]
        fit_ids = [run_id for run_id in outer_train_ids if run_id != inner_val_id]
        historical_config = _historical_finetuned_fold_config(fold_index, fold)
        model_config = {
            **predictor.meta["config"],
            **historical_config,
            "use_edge_features": False,
        }
        fit_indices = np.flatnonzero(np.isin(run_ids_per_window, fit_ids))
        val_indices = np.flatnonzero(run_ids_per_window == inner_val_id)
        test_indices = np.flatnonzero(np.isin(run_ids_per_window, test_ids))
        if not len(fit_indices) or not len(val_indices) or not len(test_indices):
            raise ValueError(f"fold {fold_index} has an empty partition")

        paired_seed = FINAL_SEED + fold_index
        edge_aware_model = copy.deepcopy(predictor.model)
        torch.manual_seed(paired_seed)
        edge_best, edge_history_frame = ft.train_model(
            edge_aware_model,
            candidates._window_dict(x_scaled, e_scaled, y_scaled, fit_indices),
            candidates._window_dict(x_scaled, e_scaled, y_scaled, val_indices),
            {**model_config, "use_edge_features": True},
            device=str(device_obj),
            seed=paired_seed,
        )
        edge_aware_model.to(device_obj)
        edge_raw_prediction = _predict_selected(
            edge_aware_model, x_scaled, e_scaled, test_indices, scalers, device_obj
        )
        edge_aware_raw_all[test_indices] = edge_raw_prediction
        edge_aware_projected_all[test_indices] = np.maximum(edge_raw_prediction, 0.0)
        _write_csv(
            output / f"fold_{fold_index:02d}_edge_aware_history.csv",
            edge_history_frame.to_dict("records"),
        )
        _atomic_torch_save({
            "state_dict": edge_aware_model.state_dict(),
            "meta": {
                "model_kind": "gatgru",
                "edge_features_removed": False,
                "fold": fold_index,
                "paired_seed": paired_seed,
                "config": {**model_config, "use_edge_features": True},
                "scalers": scalers,
                "run_split": {
                    "fit": fit_ids,
                    "inner_validation": [inner_val_id],
                    "outer_test": test_ids,
                },
            },
        }, output / f"fold_{fold_index:02d}_edge_aware.pt")
        edge_aware_model.cpu()

        model = ft.build_model(
            "gatgru",
            ft.model_args(model_config),
            len(predictor.meta["node_features"]),
            len(predictor.meta["edge_features"]),
            predictor.edges_index,
            predictor.horizon,
        )
        incompatible = model.load_state_dict(
            predictor.model.state_dict(), strict=False
        )
        if set(incompatible.missing_keys) != edge_keys or incompatible.unexpected_keys:
            raise ValueError(
                "edge ablation checkpoint mismatch outside the intentionally removed edge projections: "
                f"missing={incompatible.missing_keys}, unexpected={incompatible.unexpected_keys}"
            )
        torch.manual_seed(paired_seed)
        best, history_frame = ft.train_model(
            model,
            candidates._window_dict(x_scaled, e_scaled, y_scaled, fit_indices),
            candidates._window_dict(x_scaled, e_scaled, y_scaled, val_indices),
            model_config,
            False,
            device=str(device_obj),
            seed=paired_seed,
        )
        model.to(device_obj)
        raw_prediction = _predict_selected(
            model, x_scaled, e_scaled, test_indices, scalers, device_obj
        )
        projected_prediction = np.maximum(raw_prediction, 0.0)
        raw_all[test_indices] = raw_prediction
        projected_all[test_indices] = projected_prediction
        history = history_frame.to_dict("records")
        history_summaries.append({
            "fold": fold_index,
            "fit_executions": fit_ids,
            "inner_validation_execution": inner_val_id,
            "outer_test_executions": test_ids,
            "training_budget_max_epochs": historical_config["max_epochs"],
            "early_stopping_patience": historical_config["patience"],
            "best_inner_validation_mae_scaled": best,
            "edge_aware_best_inner_validation_mae_scaled": edge_best,
            "epochs_trained": len(history),
            "edge_aware_epochs_trained": len(edge_history_frame),
            "paired_seed": paired_seed,
        })
        _write_csv(output / f"fold_{fold_index:02d}_history.csv", history)
        _atomic_torch_save({
            "state_dict": model.state_dict(),
            "meta": {
                "model_kind": "gatgru",
                "edge_features_removed": True,
                "graph_topology_preserved": True,
                "fold": fold_index,
                "paired_seed": paired_seed,
                "config": model_config,
                "scalers": scalers,
                "run_split": {
                    "fit": fit_ids,
                    "inner_validation": [inner_val_id],
                    "outer_test": test_ids,
                },
            },
        }, output / f"fold_{fold_index:02d}_no_edge_features.pt")
        model.cpu()

    if not (
        np.isfinite(raw_all).all()
        and np.isfinite(projected_all).all()
        and np.isfinite(edge_aware_raw_all).all()
        and np.isfinite(edge_aware_projected_all).all()
    ):
        raise RuntimeError("paired edge-ablation predictions do not cover every D1 TRAIN window")
    no_edge_rows = []
    paired_rows = []
    for run_id in sorted(all_run_ids):
        selected = np.asarray([row["run_id"] == run_id for row in identities])
        for target_index, target in enumerate(predictor.meta["targets"]):
            for horizon_sec in (30, 60):
                horizon_index = horizon_sec // fd.STEP_SEC - 1
                for service_index, service in enumerate(predictor.meta["services"]):
                    if target == "rps_in" and service == "redis-cart":
                        continue
                    pred = projected_all[
                        selected, horizon_index, service_index, target_index
                    ]
                    truth = actual[selected, horizon_index, service_index, target_index]
                    metrics = candidates.score(pred, truth)
                    key = (f"{service}|{run_id}", target, horizon_sec, service)
                    reference = candidates.score(
                        edge_aware_projected_all[
                            selected, horizon_index, service_index, target_index
                        ],
                        truth,
                    )
                    no_edge_rows.append({
                        "model": "finetuned_no_edge_features_projected",
                        "group_type": "service_execution",
                        "group": key[0],
                        "execution_id": run_id,
                        "target": target,
                        "horizon_sec": horizon_sec,
                        "service": service,
                        "sample_count": len(pred),
                        **metrics,
                    })
                    paired_rows.append({
                        "execution_id": run_id,
                        "target": target,
                        "horizon_sec": horizon_sec,
                        "service": service,
                        "edge_aware_mae": reference["mae"],
                        "no_edge_mae": metrics["mae"],
                        "no_edge_minus_edge_aware_mae": (
                            metrics["mae"] - reference["mae"]
                        ),
                        "interpretation": "paired development-CV difference; no causal or inferential claim",
                    })
    _write_csv(output / "no_edge_feature_metrics.csv", no_edge_rows)
    _write_csv(output / "paired_edge_feature_differences.csv", paired_rows)
    np.savez_compressed(
        output / "no_edge_feature_predictions_raw_and_projected.npz",
        raw=raw_all,
        projected=projected_all,
        actual=actual,
        run_id=np.asarray([row["run_id"] for row in identities]),
        scenario=np.asarray([row["scenario"] for row in identities]),
        window_start_after_warmup=np.asarray([
            row["window_start_after_warmup"] for row in identities
        ], dtype=np.int32),
        services=np.asarray(predictor.meta["services"]),
        targets=np.asarray(predictor.meta["targets"]),
        horizon_sec=np.arange(1, predictor.horizon + 1, dtype=np.int32) * fd.STEP_SEC,
    )
    np.savez_compressed(
        output / "edge_aware_paired_predictions_raw_and_projected.npz",
        raw=edge_aware_raw_all,
        projected=edge_aware_projected_all,
        actual=actual,
        run_id=np.asarray([row["run_id"] for row in identities]),
        scenario=np.asarray([row["scenario"] for row in identities]),
        services=np.asarray(predictor.meta["services"]),
        targets=np.asarray(predictor.meta["targets"]),
        horizon_sec=np.arange(1, predictor.horizon + 1, dtype=np.int32) * fd.STEP_SEC,
    )
    directional = {}
    for target in predictor.meta["targets"]:
        for horizon_sec in (30, 60):
            values = [
                row["no_edge_minus_edge_aware_mae"]
                for row in paired_rows
                if row["target"] == target and row["horizon_sec"] == horizon_sec
            ]
            directional[f"{target}_{horizon_sec}s"] = {
                "paired_service_execution_count": len(values),
                "no_edge_lower_mae_count": sum(value < 0 for value in values),
                "edge_aware_lower_mae_count": sum(value > 0 for value in values),
                "median_no_edge_minus_edge_aware_mae": float(np.median(values)),
                "mean_no_edge_minus_edge_aware_mae": float(np.mean(values)),
            }
    report = {
        "schema": "kaggle-gatgru-edge-feature-ablation-v1",
        "data_policy": {
            "execution_count": len(runs),
            "fold_count": 5,
            "same_outer_test_executions_as_finetuned_candidate": True,
            "validation_or_test_split_opened": False,
            "p2_outcomes_read": False,
            "ppo_modified_or_trained": False,
            "scalers": "frozen D0 scalers, same as fine-tuned candidate",
        },
        "ablation": "paired refit on the historical folds with identical frozen D0 initialization/scalers, per-fold 15-epoch maximum, patience-4 inner-validation selection, Huber loss, optimizer and fold seed; remove learned edge-feature projections only, preserving graph adjacency and direction",
        "final_fit_median_selected_epochs": selected_epochs,
        "folds": history_summaries,
        "paired_development_differences": directional,
        "claim_policy": "edge contribution is supported only if paired results are stable across executions; no automatic superiority verdict is generated",
        "report_from_same_development_cv": cv_report["schema"],
    }
    _write_json(output / "edge_ablation_report.json", report)
    return report
