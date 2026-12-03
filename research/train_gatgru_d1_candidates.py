#!/usr/bin/env python3
"""Train development-only GAT-GRU candidates with execution-grouped D1 folds."""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modeling-common"))

import forecast_data as fd  # noqa: E402
import forecast_torch as ft  # noqa: E402
from gatgru_inference import GATGRUPredictor  # noqa: E402
from research.evaluate_gatgru_d1_train_forecasts import (  # noqa: E402
    score,
)
from research.verify_gatgru_d1_train_inference import (  # noqa: E402
    CHECKPOINT_PATH,
    D1_ROOT,
    GRAPH_METADATA_PATH,
    load_d1_train_runs,
    sha256_file,
)


CHECKPOINT = CHECKPOINT_PATH
OUTPUT_ROOT = ROOT / "research" / "gatgru_d1_candidate_training_v1"
TARGET_HORIZONS_SEC = (30, 60)
UNTRACED_SERVICE = "redis-cart"
TRAINING_CONFIG = {
    "transfer_lr": 5.35e-5,
    "scratch_lr": 5.35e-4,
    "weight_decay": 1.8854677893580192e-6,
    "batch_size": 32,
    "max_epochs": 15,
    "patience": 4,
    "grad_clip": 1.0,
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def stratified_group_folds(identities: list[dict], fold_count: int = 5) -> list[list[str]]:
    """Assign whole runs to folds while distributing repeated workloads first."""
    scenarios: dict[str, set[str]] = defaultdict(set)
    for row in identities:
        scenarios[str(row["scenario"])].add(str(row["run_id"]))
    if fold_count < 2 or fold_count > sum(map(len, scenarios.values())):
        raise ValueError("fold_count must be between two and the execution count")
    folds: list[list[str]] = [[] for _ in range(fold_count)]
    for scenario in sorted(scenarios):
        run_ids = sorted(scenarios[scenario])
        for run_id in run_ids:
            target_fold = min(range(fold_count), key=lambda i: (len(folds[i]), i))
            folds[target_fold].append(run_id)
    if any(not fold for fold in folds):
        raise ValueError("group fold assignment produced an empty fold")
    flattened = [run_id for fold in folds for run_id in fold]
    if len(flattened) != len(set(flattened)) or set(flattened) != {
        run_id for values in scenarios.values() for run_id in values
    }:
        raise ValueError("group fold assignment lost or duplicated an execution")
    return [sorted(fold) for fold in folds]


def select_inner_validation_run(
    training_ids: list[str], scenario_by_run: dict[str, str], fold_index: int
) -> str:
    """Choose one inner-validation execution without removing a scenario entirely."""
    counts: dict[str, int] = defaultdict(int)
    for run_id in training_ids:
        counts[scenario_by_run[run_id]] += 1
    eligible = sorted(
        run_id for run_id in training_ids if counts[scenario_by_run[run_id]] > 1
    )
    if not eligible:
        raise ValueError("no run can be held out for inner validation")
    return eligible[fold_index % len(eligible)]


def residual_projection(
    last_observed: np.ndarray,
    learned_residual: np.ndarray,
    residual_scale: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Return unprojected and nonnegative persistence-plus-residual forecasts."""
    scale = np.asarray(residual_scale, dtype=np.float32).reshape(1, 1, 1, -1)
    raw = np.asarray(last_observed, dtype=np.float32)[:, None, :, :] + (
        np.asarray(learned_residual, dtype=np.float32) * scale
    )
    return raw, np.maximum(raw, 0.0)


def _load_training_data():
    graph_metadata = json.loads(GRAPH_METADATA_PATH.read_text(encoding="utf-8"))
    edges = [tuple(edge) for edge in graph_metadata["edges"]]
    predictor = GATGRUPredictor(CHECKPOINT, edges_named=edges, device="cpu")
    if predictor.meta["data_contract"]["horizon"] != fd.HORIZON:
        raise ValueError("frozen checkpoint horizon differs from forecast_data")

    runs, provenance = load_d1_train_runs(D1_ROOT / "campaign_order.json")
    fd.prepare_runs(runs)
    node_features, edge_features, actual, identities = _aligned_raw_windows(
        runs, predictor
    )
    raw_runs = {}
    for run in runs:
        node, edge, _, _ = fd.build_run_arrays(
            run, fd.STATIC_EDGES, correct_coverage=False
        )
        raw_runs[run["run_id"]] = {"node": node, "edge": edge}

    if len({row["run_id"] for row in identities}) != 11:
        raise ValueError("training requires exactly the 11 D1 TRAIN executions")
    if not np.isfinite(node_features).all() or not np.isfinite(edge_features).all():
        raise ValueError("D1 TRAIN input windows contain non-finite features")
    if not np.isfinite(actual).all():
        raise ValueError("D1 TRAIN future labels contain non-finite values")
    return predictor, runs, provenance, raw_runs, node_features, edge_features, actual, identities


def _aligned_raw_windows(runs: list[dict], predictor: GATGRUPredictor) -> tuple:
    node_indices = [
        fd.NF.index(name) for name in predictor.meta["node_features"]
    ]
    edge_indices = [
        fd.EF.index(name) for name in predictor.meta["edge_features"]
    ]
    target_indices = [fd.NF.index(name) for name in predictor.meta["targets"]]
    node_windows, edge_windows, targets, identities = [], [], [], []
    for run in runs:
        node, edge, _, _ = fd.build_run_arrays(
            run, fd.STATIC_EDGES, correct_coverage=False
        )
        stop = len(node) - predictor.window - predictor.horizon + 1
        if stop <= 0:
            raise ValueError(f"{run['run_id']} has no complete future-label windows")
        for offset in range(stop):
            first = offset + predictor.window
            last = first + predictor.horizon
            node_windows.append(node[offset:offset + predictor.window, :, node_indices])
            edge_windows.append(edge[offset:offset + predictor.window, :, edge_indices])
            targets.append(np.take(node[first:last], target_indices, axis=2))
            identities.append({
                "run_id": run["run_id"],
                "scenario": run["scenario"],
                "window_start_after_warmup": offset,
            })
    return (
        np.asarray(node_windows, dtype=np.float32),
        np.asarray(edge_windows, dtype=np.float32),
        np.asarray(targets, dtype=np.float32),
        identities,
    )


def _simple_baselines(
    node_windows: np.ndarray, predictor: GATGRUPredictor
) -> dict[str, np.ndarray]:
    target_positions = [
        predictor.meta["node_features"].index(target)
        for target in predictor.meta["targets"]
    ]
    history = node_windows[..., target_positions].astype(np.float64)
    persistence = history[:, -1]
    weights = 0.30 * (1.0 - 0.30) ** np.arange(history.shape[1] - 1, -1, -1)
    weights /= weights.sum()
    ewma = np.einsum("w,bwnk->bnk", weights, history)
    last_six = history[:, -6:, :, :]
    x = np.arange(last_six.shape[1], dtype=np.float64)
    x -= x.mean()
    slope = np.einsum(
        "w,bwnk->bnk", x, last_six - last_six.mean(axis=1, keepdims=True)
    ) / np.dot(x, x)
    result = {
        "persistence": np.repeat(persistence[:, None], predictor.horizon, axis=1),
        "ewma": np.repeat(np.maximum(ewma, 0.0)[:, None], predictor.horizon, axis=1),
        "trend": np.stack([
            np.maximum(persistence + slope * (step + 1), 0.0)
            for step in range(predictor.horizon)
        ], axis=1),
    }
    return result


def _window_dict(
    node: np.ndarray, edge: np.ndarray, target: np.ndarray, indices: np.ndarray
) -> dict:
    return {"X": node[indices], "E": edge[indices], "Y": target[indices]}


def _fit_d1_scalers(
    fit_run_ids: list[str],
    raw_runs: dict[str, dict[str, np.ndarray]],
    predictor: GATGRUPredictor,
) -> dict:
    node_indices = [fd.NF.index(name) for name in predictor.meta["node_features"]]
    edge_indices = [fd.EF.index(name) for name in predictor.meta["edge_features"]]
    target_indices = [fd.NF.index(name) for name in predictor.meta["targets"]]
    node_arrays = [raw_runs[rid]["node"][..., node_indices] for rid in fit_run_ids]
    edge_arrays = [raw_runs[rid]["edge"][..., edge_indices] for rid in fit_run_ids]
    target_arrays = [raw_runs[rid]["node"][..., target_indices] for rid in fit_run_ids]
    return {
        "node": fd.fit_scaler(
            node_arrays,
            [fd.NODE_FEATURES[name][1] for name in predictor.meta["node_features"]],
        ),
        "edge": fd.fit_scaler(
            edge_arrays,
            [fd.EDGE_FEATURES[name] for name in predictor.meta["edge_features"]],
        ),
        "target": fd.fit_scaler(
            target_arrays,
            [fd.NODE_FEATURES[name][1] for name in predictor.meta["targets"]],
        ),
    }


def _scale_windows(
    node: np.ndarray,
    edge: np.ndarray,
    target: np.ndarray,
    scalers: dict,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return (
        fd.apply_scaler(node, scalers["node"]),
        fd.apply_scaler(edge, scalers["edge"]),
        fd.apply_scaler(target, scalers["target"]),
    )


class _ResidualDataset(Dataset):
    def __init__(
        self,
        node: np.ndarray,
        edge: np.ndarray,
        last: np.ndarray,
        target: np.ndarray,
        indices: np.ndarray,
    ):
        self.node = torch.from_numpy(node[indices])
        self.edge = torch.from_numpy(edge[indices])
        self.last = torch.from_numpy(last[indices])
        self.target = torch.from_numpy(target[indices])

    def __len__(self):
        return len(self.node)

    def __getitem__(self, index):
        return self.node[index], self.edge[index], self.last[index], self.target[index]


class ResidualGATGRU(nn.Module):
    def __init__(self, core: nn.Module, residual_scale: np.ndarray):
        super().__init__()
        self.core = core
        self.register_buffer(
            "residual_scale",
            torch.as_tensor(residual_scale, dtype=torch.float32).reshape(1, 1, 1, -1),
        )

    def forward(self, node, edge, last_observed):
        learned_residual = self.core(node, edge)
        raw = last_observed.unsqueeze(1) + learned_residual * self.residual_scale
        return raw, torch.clamp_min(raw, 0.0)


def _residual_predict(
    model: ResidualGATGRU,
    node: np.ndarray,
    edge: np.ndarray,
    last: np.ndarray,
    indices: np.ndarray,
    batch_size: int = 256,
) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    raw_parts, projected_parts = [], []
    with torch.inference_mode():
        for start in range(0, len(indices), batch_size):
            selected = indices[start:start + batch_size]
            xb = torch.from_numpy(node[selected])
            eb = torch.from_numpy(edge[selected])
            lb = torch.from_numpy(last[selected])
            raw, projected = model(xb, eb, lb)
            raw_parts.append(raw.cpu().numpy())
            projected_parts.append(projected.cpu().numpy())
    return np.concatenate(raw_parts), np.concatenate(projected_parts)


def _train_residual(
    model: ResidualGATGRU,
    node: np.ndarray,
    edge: np.ndarray,
    last: np.ndarray,
    target: np.ndarray,
    train_indices: np.ndarray,
    val_indices: np.ndarray,
    *,
    epochs: int,
    patience: int,
    learning_rate: float,
    batch_size: int,
    seed: int,
) -> tuple[list[dict], int]:
    generator = torch.Generator()
    generator.manual_seed(seed)
    train_loader = DataLoader(
        _ResidualDataset(node, edge, last, target, train_indices),
        batch_size=batch_size,
        shuffle=True,
        generator=generator,
        drop_last=False,
    )
    val_loader = DataLoader(
        _ResidualDataset(node, edge, last, target, val_indices),
        batch_size=512,
        shuffle=False,
        drop_last=False,
    )
    scale = model.residual_scale
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=learning_rate, weight_decay=TRAINING_CONFIG["weight_decay"]
    )
    loss_fn = nn.HuberLoss(delta=1.0)
    best = math.inf
    best_state = None
    best_epoch = -1
    bad = 0
    history = []
    for epoch in range(epochs):
        model.train()
        total_loss = 0.0
        total_count = 0
        for xb, eb, lb, yb in train_loader:
            optimizer.zero_grad(set_to_none=True)
            _, projected = model(xb, eb, lb)
            normalized_prediction = (projected - lb.unsqueeze(1)) / scale
            normalized_target = (yb - lb.unsqueeze(1)) / scale
            loss = loss_fn(normalized_prediction, normalized_target)
            if not torch.isfinite(loss):
                raise FloatingPointError("residual GAT-GRU training loss is not finite")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), TRAINING_CONFIG["grad_clip"])
            optimizer.step()
            total_loss += float(loss.item()) * len(xb)
            total_count += len(xb)

        model.eval()
        val_abs = []
        with torch.inference_mode():
            for xb, eb, lb, yb in val_loader:
                _, projected = model(xb, eb, lb)
                val_abs.append(torch.abs((projected - yb) / scale).reshape(-1))
        val_mae = float(torch.cat(val_abs).mean().item())
        history.append({
            "epoch": epoch,
            "train_huber": total_loss / max(total_count, 1),
            "val_normalized_mae": val_mae,
        })
        if val_mae < best - 1e-5:
            best = val_mae
            best_epoch = epoch
            best_state = copy.deepcopy(model.state_dict())
            bad = 0
        else:
            bad += 1
        if bad >= patience:
            break
    if best_state is None:
        raise RuntimeError("residual GAT-GRU did not produce a finite validation checkpoint")
    model.load_state_dict(best_state)
    return history, best_epoch


def _fit_ols(
    frozen: np.ndarray,
    persistence: np.ndarray,
    actual: np.ndarray,
    training_indices: np.ndarray,
) -> np.ndarray:
    output = np.empty_like(frozen, dtype=np.float32)
    for horizon in range(frozen.shape[1]):
        for service in range(frozen.shape[2]):
            for target in range(frozen.shape[3]):
                base = persistence[training_indices, service, target].astype(np.float64)
                x = frozen[training_indices, horizon, service, target].astype(np.float64) - base
                y = actual[training_indices, horizon, service, target].astype(np.float64) - base
                design = np.column_stack((np.ones(len(x)), x))
                coef, *_ = np.linalg.lstsq(design, y, rcond=None)
                all_base = persistence[:, service, target].astype(np.float64)
                all_delta = frozen[:, horizon, service, target].astype(np.float64) - all_base
                output[:, horizon, service, target] = (
                    all_base + coef[0] + coef[1] * all_delta
                ).astype(np.float32)
    return output


def _predict_absolute(
    model: nn.Module,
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
            xb = torch.from_numpy(node[selected])
            eb = torch.from_numpy(edge[selected])
            outputs.append(model(xb, eb).cpu().numpy())
    scaled = np.concatenate(outputs)
    return fd.invert_scaler(scaled, scalers["target"])


def _fit_candidate(
    candidate: str,
    predictor: GATGRUPredictor,
    node_raw: np.ndarray,
    edge_raw: np.ndarray,
    actual: np.ndarray,
    run_ids_per_window: np.ndarray,
    raw_runs: dict[str, dict[str, np.ndarray]],
    outer_train_ids: list[str],
    inner_val_id: str,
    test_ids: list[str],
    *,
    fold_index: int,
    max_epochs: int,
    patience: int,
    output_dir: Path,
) -> tuple[np.ndarray, np.ndarray, dict]:
    training_run_ids = [rid for rid in outer_train_ids if rid != inner_val_id]
    fit_indices = np.flatnonzero(np.isin(run_ids_per_window, training_run_ids))
    val_indices = np.flatnonzero(run_ids_per_window == inner_val_id)
    test_indices = np.flatnonzero(np.isin(run_ids_per_window, test_ids))
    if not len(fit_indices) or not len(val_indices) or not len(test_indices):
        raise ValueError(f"fold {fold_index} has an empty fit, validation or test set")

    torch.manual_seed(2026 + fold_index)
    if candidate == "finetuned":
        scalers = predictor.meta["scalers"]
        x_scaled, e_scaled, y_scaled = _scale_windows(
            node_raw, edge_raw, actual, scalers
        )
        model = copy.deepcopy(predictor.model)
        config = {
            **predictor.meta["config"],
            **TRAINING_CONFIG,
            "lr": TRAINING_CONFIG["transfer_lr"],
            "max_epochs": max_epochs,
            "patience": patience,
        }
        best, history_frame = ft.train_model(
            model,
            _window_dict(x_scaled, e_scaled, y_scaled, fit_indices),
            _window_dict(x_scaled, e_scaled, y_scaled, val_indices),
            config,
            True,
            device="cpu",
            seed=2026 + fold_index,
        )
        history = history_frame.to_dict("records")
        raw_prediction = _predict_absolute(
            model, x_scaled, e_scaled, test_indices, scalers
        )
        projected = np.maximum(raw_prediction, 0.0)
        checkpoint_meta = {
            "candidate": candidate,
            "fold": fold_index,
            "run_split": {
                "fit": training_run_ids,
                "inner_validation": [inner_val_id],
                "outer_test": test_ids,
            },
            "scalers": scalers,
            "config": config,
            "selection_val_mae_scaled": best,
            "epochs_trained": len(history),
        }
        model_to_save = model
    elif candidate == "scratch":
        scalers = _fit_d1_scalers(training_run_ids, raw_runs, predictor)
        x_scaled, e_scaled, y_scaled = _scale_windows(
            node_raw, edge_raw, actual, scalers
        )
        config = {
            **predictor.meta["config"],
            **TRAINING_CONFIG,
            "lr": TRAINING_CONFIG["scratch_lr"],
            "max_epochs": max_epochs,
            "patience": patience,
        }
        model = ft.build_model(
            "gatgru",
            ft.model_args(config),
            len(predictor.meta["node_features"]),
            len(predictor.meta["edge_features"]),
            predictor.edges_index,
            predictor.horizon,
        )
        best, history_frame = ft.train_model(
            model,
            _window_dict(x_scaled, e_scaled, y_scaled, fit_indices),
            _window_dict(x_scaled, e_scaled, y_scaled, val_indices),
            config,
            True,
            device="cpu",
            seed=2026 + fold_index,
        )
        history = history_frame.to_dict("records")
        raw_prediction = _predict_absolute(
            model, x_scaled, e_scaled, test_indices, scalers
        )
        projected = np.maximum(raw_prediction, 0.0)
        checkpoint_meta = {
            "candidate": candidate,
            "fold": fold_index,
            "run_split": {
                "fit": training_run_ids,
                "inner_validation": [inner_val_id],
                "outer_test": test_ids,
            },
            "scalers": scalers,
            "config": config,
            "selection_val_mae_scaled": best,
            "epochs_trained": len(history),
        }
        model_to_save = model
    elif candidate == "residual":
        scalers = predictor.meta["scalers"]
        x_scaled, e_scaled, _ = _scale_windows(
            node_raw, edge_raw, actual, scalers
        )
        target_positions = [
            predictor.meta["node_features"].index(target)
            for target in predictor.meta["targets"]
        ]
        last = np.take(
            node_raw[:, -1, :, :], target_positions, axis=2
        ).astype(np.float32)
        residual_std = np.std(
            (actual[fit_indices] - last[fit_indices, None, :, :]).astype(np.float64),
            axis=(0, 1, 2),
        ).astype(np.float32)
        residual_floor = np.asarray([
            0.01 if target == "rps_in" else 0.001
            for target in predictor.meta["targets"]
        ], dtype=np.float32)
        residual_std = np.maximum(residual_std, residual_floor)
        core = copy.deepcopy(predictor.model)
        nn.init.xavier_uniform_(core.head.weight)
        nn.init.zeros_(core.head.bias)
        model = ResidualGATGRU(core, residual_std)
        history, best_epoch = _train_residual(
            model,
            x_scaled,
            e_scaled,
            last,
            actual,
            fit_indices,
            val_indices,
            epochs=max_epochs,
            patience=patience,
            learning_rate=TRAINING_CONFIG["transfer_lr"],
            batch_size=TRAINING_CONFIG["batch_size"],
            seed=2026 + fold_index,
        )
        raw_all, projected_all = _residual_predict(
            model, x_scaled, e_scaled, last, test_indices
        )
        raw_prediction = raw_all
        projected = projected_all
        checkpoint_meta = {
            "candidate": candidate,
            "fold": fold_index,
            "run_split": {
                "fit": training_run_ids,
                "inner_validation": [inner_val_id],
                "outer_test": test_ids,
            },
            "input_scalers": scalers,
            "residual_scale_native_units": residual_std.tolist(),
            "config": {
                **predictor.meta["config"],
                **TRAINING_CONFIG,
                "lr": TRAINING_CONFIG["transfer_lr"],
                "max_epochs": max_epochs,
                "patience": patience,
                "residual_formula": "max(last_observed_native + learned_residual_native, 0)",
            },
            "selection_best_epoch": best_epoch,
            "epochs_trained": len(history),
        }
        model_to_save = model
    else:
        raise ValueError(f"unknown candidate: {candidate}")

    if not np.isfinite(raw_prediction).all() or not np.isfinite(projected).all():
        raise FloatingPointError(f"{candidate} fold {fold_index} emitted non-finite values")
    output_dir.mkdir(parents=True, exist_ok=True)
    history_path = output_dir / f"{candidate}_fold_{fold_index:02d}_history.csv"
    _write_csv(history_path, history, list(history[0]))
    checkpoint_path = output_dir / f"{candidate}_fold_{fold_index:02d}.pt"
    with checkpoint_path.open("xb") as stream:
        torch.save({
            "state_dict": model_to_save.state_dict(),
            "meta": checkpoint_meta,
        }, stream)
    metadata = {
        **checkpoint_meta,
        "history_sha256": _sha256(history_path),
        "checkpoint_sha256": _sha256(checkpoint_path),
        "fit_window_count": int(len(fit_indices)),
        "validation_window_count": int(len(val_indices)),
        "test_window_count": int(len(test_indices)),
        "fit_execution_count": len(training_run_ids),
        "inference_ms_per_window": _inference_latency(
            model_to_save, candidate, node_raw, edge_raw, last if candidate == "residual" else None,
            scalers, test_indices[0],
        ),
    }
    return raw_prediction, projected, metadata


def _inference_latency(
    model: nn.Module,
    candidate: str,
    node: np.ndarray,
    edge: np.ndarray,
    last: np.ndarray | None,
    scalers: dict,
    sample_index: int,
) -> float:
    x = fd.apply_scaler(node[sample_index:sample_index + 1], scalers["node"])
    e = fd.apply_scaler(edge[sample_index:sample_index + 1], scalers["edge"])
    xb, eb = torch.from_numpy(x), torch.from_numpy(e)
    lb = torch.from_numpy(last[sample_index:sample_index + 1]) if last is not None else None
    model.eval()
    with torch.inference_mode():
        for _ in range(3):
            if candidate == "residual":
                model(xb, eb, lb)
            else:
                model(xb, eb)
        timings = []
        for _ in range(20):
            started = time.perf_counter()
            if candidate == "residual":
                model(xb, eb, lb)
            else:
                model(xb, eb)
            timings.append((time.perf_counter() - started) * 1000.0)
    return float(statistics.median(timings))


def _grouped_metrics(
    predictions: dict[str, np.ndarray],
    actual: np.ndarray,
    identities: list[dict],
    services: list[str],
    targets: list[str],
) -> list[dict]:
    rows = []
    run_ids = np.asarray([item["run_id"] for item in identities])
    scenarios = np.asarray([item["scenario"] for item in identities])
    groupings = [
        ("overall", "all", np.ones(len(identities), dtype=bool), list(range(len(services)))),
    ]
    for service_index, service in enumerate(services):
        groupings.append((
            "service", service, np.ones(len(identities), dtype=bool), [service_index]
        ))
    for scenario in sorted(set(scenarios)):
        groupings.append((
            "workload", str(scenario), scenarios == scenario, list(range(len(services)))
        ))
    for run_id in sorted(set(run_ids)):
        groupings.append((
            "execution", str(run_id), run_ids == run_id, list(range(len(services)))
        ))
    for scenario in sorted(set(scenarios)):
        for service_index, service in enumerate(services):
            groupings.append((
                "service_workload",
                f"{service}|{scenario}",
                scenarios == scenario,
                [service_index],
            ))
    for run_id in sorted(set(run_ids)):
        for service_index, service in enumerate(services):
            groupings.append((
                "service_execution",
                f"{service}|{run_id}",
                run_ids == run_id,
                [service_index],
            ))

    for model_name, values in predictions.items():
        for target_index, target in enumerate(targets):
            eligible_services = [
                i for i, name in enumerate(services)
                if not (target == "rps_in" and name == UNTRACED_SERVICE)
            ]
            for horizon_sec in TARGET_HORIZONS_SEC:
                horizon_index = horizon_sec // fd.STEP_SEC - 1
                for group_type, group_value, sample_mask, service_indices in groupings:
                    selected_services = [
                        i for i in service_indices if i in eligible_services
                    ]
                    if not selected_services or not np.any(sample_mask):
                        continue
                    predicted = values[
                        sample_mask, horizon_index, :, target_index
                    ][:, selected_services]
                    truth = actual[
                        sample_mask, horizon_index, :, target_index
                    ][:, selected_services]
                    metrics = score(predicted.reshape(-1), truth.reshape(-1))
                    rows.append({
                        "model": model_name,
                        "group_type": group_type,
                        "group": group_value,
                        "target": target,
                        "horizon_sec": horizon_sec,
                        "service": (
                            services[selected_services[0]]
                            if group_type in {"service", "service_workload", "service_execution"}
                            else "ALL"
                        ),
                        "sample_count": int(predicted.size),
                        **metrics,
                    })
    return rows


def _burst_metrics(
    predictions: dict[str, np.ndarray],
    actual: np.ndarray,
    identities: list[dict],
    raw_runs: dict[str, dict[str, np.ndarray]],
    services: list[str],
    targets: list[str],
    folds: list[list[str]],
    run_fold: dict[str, int],
    predictor: GATGRUPredictor,
) -> tuple[list[dict], list[dict]]:
    target_index = targets.index("rps_in")
    raw_rps_index = fd.NF.index("rps_in")
    service_index = {service: i for i, service in enumerate(services)}
    sample_lookup = {
        (row["run_id"], row["window_start_after_warmup"]): index
        for index, row in enumerate(identities)
    }
    counts: dict[tuple[str, int, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    event_counts: dict[str, list[float]] = defaultdict(list)

    for fold_index, test_ids in enumerate(folds):
        fit_ids = [
            run_id for run_id, assigned_fold in run_fold.items()
            if assigned_fold != fold_index
        ]
        thresholds = {}
        for service in services:
            if service == UNTRACED_SERVICE:
                continue
            index = service_index[service]
            fitting_values = np.concatenate([
                raw_runs[run_id]["node"][:, index, raw_rps_index]
                for run_id in fit_ids
            ])
            thresholds[service] = float(np.quantile(fitting_values, 0.95))
        for run_id in test_ids:
            run_samples = [
                i for i, identity in enumerate(identities)
                if identity["run_id"] == run_id
            ]
            if not run_samples:
                continue
            sample_indices = np.asarray(run_samples, dtype=int)
            for service in services:
                if service == UNTRACED_SERVICE:
                    continue
                si = service_index[service]
                threshold = thresholds[service]
                for horizon_sec in TARGET_HORIZONS_SEC:
                    hi = horizon_sec // fd.STEP_SEC - 1
                    truth = actual[sample_indices, hi, si, target_index] >= threshold
                    for model_name, values in predictions.items():
                        predicted = values[sample_indices, hi, si, target_index] >= threshold
                        cell = counts[(model_name, horizon_sec, service)]
                        cell[0] += int(np.count_nonzero(predicted & truth))
                        cell[1] += int(np.count_nonzero(predicted & ~truth))
                        cell[2] += int(np.count_nonzero(~predicted & truth))
                        cell[3] += int(np.count_nonzero(truth))

                series = raw_runs[run_id]["node"][:, si, raw_rps_index]
                positive = series >= threshold
                event_starts = [
                    i for i in range(len(positive))
                    if positive[i] and (i == 0 or not positive[i - 1])
                    and i >= predictor.window
                ]
                for event_start in event_starts:
                    for model_name, values in predictions.items():
                        detected_lead = None
                        for lead_steps in range(predictor.horizon, 0, -1):
                            window_start = (
                                event_start - lead_steps - predictor.window + 1
                            )
                            sample_index = sample_lookup.get((run_id, window_start))
                            if sample_index is None:
                                continue
                            if (
                                values[sample_index, lead_steps - 1, si, target_index]
                                >= threshold
                            ):
                                detected_lead = lead_steps * fd.STEP_SEC
                                break
                        if detected_lead is not None:
                            event_counts[model_name].append(float(detected_lead))
                        else:
                            event_counts[model_name].append(0.0)

    burst_rows = []
    for (model_name, horizon_sec, service), (tp, fp, fn, total) in sorted(counts.items()):
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        burst_rows.append({
            "model": model_name,
            "horizon_sec": horizon_sec,
            "service": service,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "actual_burst_windows": total,
            "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall)
            if precision + recall else 0.0,
        })
    lead_rows = []
    for model_name, values in sorted(event_counts.items()):
        positive_leads = [value for value in values if value > 0]
        lead_rows.append({
            "model": model_name,
            "burst_event_count": len(values),
            "detected_event_count": len(positive_leads),
            "event_recall": len(positive_leads) / len(values) if values else 0.0,
            "median_lead_sec": (
                float(np.median(positive_leads)) if positive_leads else None
            ),
            "mean_lead_sec": (
                float(np.mean(positive_leads)) if positive_leads else None
            ),
            "lead_definition": (
                "largest horizon <=60s whose forecast for the event-onset tick "
                "crosses the training-fold 95th-percentile threshold"
            ),
        })
    return burst_rows, lead_rows


def run(
    mode: str = "full",
    fold_count: int | None = None,
    run_label: str | None = None,
) -> dict:
    if mode not in {"pilot", "full"}:
        raise ValueError("mode must be pilot or full")
    if run_label and not all(character.isalnum() or character in "-_" for character in run_label):
        raise ValueError("run_label may contain only letters, numbers, hyphens and underscores")
    if not CHECKPOINT.is_file():
        raise FileNotFoundError(CHECKPOINT)
    torch.set_num_threads(min(4, max(1, torch.get_num_threads())))
    predictor, runs, provenance, raw_runs, node_raw, edge_raw, actual, identities = (
        _load_training_data()
    )
    run_ids = np.asarray([row["run_id"] for row in identities])
    scenario_by_run = {run["run_id"]: run["scenario"] for run in runs}
    all_folds = stratified_group_folds(identities, fold_count=5)
    selected_count = fold_count or (1 if mode == "pilot" else 5)
    if selected_count < 1 or selected_count > len(all_folds):
        raise ValueError("requested fold count is invalid")
    folds = all_folds[:selected_count]
    run_fold = {
        run_id: fold_index
        for fold_index, fold in enumerate(all_folds)
        for run_id in fold
    }

    if mode == "pilot":
        max_epochs, patience = 3, 2
        stage_name = "pilot"
    else:
        max_epochs, patience = 15, 4
        stage_name = "grouped_5fold"
    output_dir = OUTPUT_ROOT / (f"{stage_name}_{run_label}" if run_label else stage_name)
    output_dir.mkdir(parents=True, exist_ok=False)

    frozen_raw = predictor.predict(node_raw, edge_raw)
    baseline_values = _simple_baselines(node_raw, predictor)
    persistence = baseline_values["persistence"]
    predictions: dict[str, np.ndarray] = {
        "frozen_raw": frozen_raw.copy(),
        "frozen_projected": np.maximum(frozen_raw, 0.0),
        **{name: value.copy() for name, value in baseline_values.items()},
        "ols_calibrated": np.full_like(frozen_raw, np.nan),
        "ols_calibrated_projected": np.full_like(frozen_raw, np.nan),
        "finetuned_raw": np.full_like(frozen_raw, np.nan),
        "finetuned_projected": np.full_like(frozen_raw, np.nan),
        "residual_raw": np.full_like(frozen_raw, np.nan),
        "residual_projected": np.full_like(frozen_raw, np.nan),
        "scratch_raw": np.full_like(frozen_raw, np.nan),
        "scratch_projected": np.full_like(frozen_raw, np.nan),
    }
    window_indices = np.arange(len(identities))
    fold_metadata = []
    for fold_index, test_ids in enumerate(folds):
        outer_train_ids = sorted(set(run_ids) - set(test_ids))
        validation_id = select_inner_validation_run(
            outer_train_ids, scenario_by_run, fold_index
        )
        fit_ids = [run_id for run_id in outer_train_ids if run_id != validation_id]
        fit_indices = np.flatnonzero(np.isin(run_ids, fit_ids))
        test_indices = np.flatnonzero(np.isin(run_ids, test_ids))
        if set(fit_ids) & set(test_ids) or validation_id in test_ids:
            raise ValueError("execution leakage between training, validation and test")

        ols = _fit_ols(frozen_raw, persistence[:, 0], actual, fit_indices)
        predictions["ols_calibrated"][test_indices] = ols[test_indices]
        predictions["ols_calibrated_projected"][test_indices] = np.maximum(
            ols[test_indices], 0.0
        )
        fold_dir = output_dir / f"fold_{fold_index:02d}"
        fold_dir.mkdir(exist_ok=False)
        started = time.perf_counter()
        model_metadata = {}
        for candidate in ("finetuned", "residual", "scratch"):
            raw_pred, projected_pred, metadata = _fit_candidate(
                candidate,
                predictor,
                node_raw,
                edge_raw,
                actual,
                run_ids,
                raw_runs,
                outer_train_ids,
                validation_id,
                test_ids,
                fold_index=fold_index,
                max_epochs=max_epochs,
                patience=patience,
                output_dir=fold_dir,
            )
            selected_indices = np.flatnonzero(np.isin(run_ids, test_ids))
            raw_key = f"{candidate}_raw"
            projected_key = f"{candidate}_projected"
            predictions[raw_key][selected_indices] = raw_pred
            predictions[projected_key][selected_indices] = projected_pred
            model_metadata[candidate] = metadata
        elapsed = time.perf_counter() - started
        fold_metadata.append({
            "fold": fold_index,
            "outer_test_executions": test_ids,
            "outer_train_executions": outer_train_ids,
            "inner_validation_execution": validation_id,
            "fit_executions": fit_ids,
            "window_counts": {
                "fit": int(len(fit_indices)),
                "validation": int(np.count_nonzero(run_ids == validation_id)),
                "test": int(len(test_indices)),
            },
            "training_elapsed_sec": elapsed,
            "models": model_metadata,
        })
        print(
            f"fold={fold_index} fit_runs={len(fit_ids)} "
            f"validation={validation_id} test_runs={len(test_ids)} "
            f"elapsed_sec={elapsed:.1f}"
        )

    if mode == "full":
        for name in ("ols_calibrated", "ols_calibrated_projected",
                     "finetuned_raw", "finetuned_projected",
                     "residual_raw", "residual_projected", "scratch_raw",
                     "scratch_projected"):
            if not np.isfinite(predictions[name]).all():
                raise RuntimeError(f"cross-validation predictions incomplete for {name}")
    else:
        selected = np.concatenate([
            np.flatnonzero(np.isin(run_ids, fold)) for fold in folds
        ])
        for name in ("ols_calibrated", "ols_calibrated_projected",
                     "finetuned_raw", "finetuned_projected",
                     "residual_raw", "residual_projected", "scratch_raw",
                     "scratch_projected"):
            if not np.isfinite(predictions[name][selected]).all():
                raise RuntimeError(f"pilot predictions incomplete for {name}")

    selected_ids = set(run_ids)
    if mode == "pilot":
        selected_ids = set(folds[0])
        selected = np.flatnonzero(np.isin(run_ids, list(selected_ids)))
        identities_eval = [identities[i] for i in selected]
        actual_eval = actual[selected]
        prediction_eval = {name: values[selected] for name, values in predictions.items()}
        raw_runs_eval = raw_runs
    else:
        selected = window_indices
        identities_eval = identities
        actual_eval = actual
        prediction_eval = predictions
        raw_runs_eval = raw_runs

    metrics_rows = _grouped_metrics(
        prediction_eval,
        actual_eval,
        identities_eval,
        predictor.meta["services"],
        predictor.meta["targets"],
    )
    burst_rows, lead_rows = _burst_metrics(
        prediction_eval,
        actual_eval,
        identities_eval,
        raw_runs_eval,
        predictor.meta["services"],
        predictor.meta["targets"],
        folds,
        run_fold,
        predictor,
    )
    _write_csv(
        output_dir / "forecast_metrics.csv",
        metrics_rows,
        ["model", "group_type", "group", "target", "horizon_sec", "service",
         "sample_count", "mae", "rmse", "bias"],
    )
    _write_csv(
        output_dir / "burst_metrics.csv",
        burst_rows,
        ["model", "horizon_sec", "service", "tp", "fp", "fn",
         "actual_burst_windows", "precision", "recall", "f1"],
    )
    _write_csv(
        output_dir / "burst_lead_time.csv",
        lead_rows,
        ["model", "burst_event_count", "detected_event_count", "event_recall",
         "median_lead_sec", "mean_lead_sec", "lead_definition"],
    )
    prediction_path = output_dir / "predictions.npz"
    np.savez_compressed(
        prediction_path,
        **{f"prediction_{name}": values[selected] for name, values in predictions.items()},
        actual=actual[selected],
        run_id=np.asarray([identities[i]["run_id"] for i in selected]),
        scenario=np.asarray([identities[i]["scenario"] for i in selected]),
        window_start_after_warmup=np.asarray([
            identities[i]["window_start_after_warmup"] for i in selected
        ], dtype=np.int32),
        services=np.asarray(predictor.meta["services"]),
        targets=np.asarray(predictor.meta["targets"]),
        horizon_sec=np.arange(1, predictor.horizon + 1, dtype=np.int32) * fd.STEP_SEC,
    )
    result = {
        "schema": "gatgru-d1-execution-grouped-candidate-training-v1",
        "mode": mode,
        "data_policy": {
            "source": "D1 TRAIN study runs only",
            "run_count": len(runs),
            "window_count": len(identities),
            "validation_or_test_runs_opened": False,
            "p2_outcomes_read": False,
            "frozen_checkpoint_modified": False,
            "ppo_modified_or_trained": False,
            "sampling_correction_applied": False,
            "grouping_unit": "complete D1 execution",
        },
        "checkpoint_sha256": sha256_file(CHECKPOINT),
        "source_sha256": {
            "forecast_torch.py": _sha256(ROOT / "modeling-common" / "forecast_torch.py"),
            "forecast_data.py": _sha256(ROOT / "modeling-common" / "forecast_data.py"),
            "training_script": _sha256(Path(__file__)),
        },
        "training_config": {
            **TRAINING_CONFIG,
            "actual_max_epochs": max_epochs,
            "actual_patience": patience,
            "fold_count": selected_count,
            "fold_assignment": folds,
            "candidate_names": ["finetuned", "residual", "scratch"],
            "initialization": {
                "finetuned": "complete frozen D0 checkpoint",
                "residual": "frozen D0 graph/recurrent core; reinitialized residual head",
                "scratch": "D1-fold fitted scalers and random initialization",
            },
            "scaled_target": "native rps_in and cpu_cores remain in saved predictions",
        },
        "raw_run_provenance": provenance,
        "folds": fold_metadata,
        "artifacts": {
            "predictions_sha256": _sha256(prediction_path),
            "forecast_metrics_rows": len(metrics_rows),
            "burst_metrics_rows": len(burst_rows),
            "burst_lead_rows": len(lead_rows),
        },
    }
    _write_json(output_dir / "training_report.json", result)
    print(json.dumps({
        "output": str(output_dir),
        "runs": len(runs),
        "windows": int(len(selected)),
        "folds": selected_count,
        "metrics_rows": len(metrics_rows),
        "prediction_sha256": result["artifacts"]["predictions_sha256"],
    }, sort_keys=True))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("pilot", "full"), default="full")
    parser.add_argument("--fold-count", type=int)
    parser.add_argument("--run-label")
    args = parser.parse_args(argv)
    run(args.mode, args.fold_count, args.run_label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
