"""Non-training utilities for the shared two-head D1 pipeline.

This module deliberately has no optimizer or fit loop. It owns the reproducible
window/target metadata and the inverse-scaled inference boundary used by PPO.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from d1_causal_pipeline import CausalWindowError, CausalWindowLoader
from forecast_data import SERVICES, STATIC_EDGES
from twin_observation_extended import extract_shared_forecasts_from_model_output


@dataclass(frozen=True)
class TwoHeadMetadata:
    schema: str = "shared_two_head_d1_v2"
    input_shape: tuple = (18, 11, 3)
    global_output_shape: tuple = (6, 1)
    cpu_output_shape: tuple = (6, 11, 1)
    forecast_horizons_seconds: tuple = (30, 60)
    graph_edges: tuple = tuple(STATIC_EDGES)
    services: tuple = tuple(SERVICES)
    scaler_fit_split: str = "TRAIN"

    def as_dict(self):
        return {"schema": self.schema, "input_shape": list(self.input_shape),
                "global_output_shape": list(self.global_output_shape),
                "cpu_output_shape": list(self.cpu_output_shape),
                "forecast_horizons_seconds": list(self.forecast_horizons_seconds),
                "graph_edges": [list(e) for e in self.graph_edges],
                "services": list(self.services), "scaler_fit_split": self.scaler_fit_split,
                "dynamic_edge_features": []}


def validate_window_batch(X, Y_global, Y_cpu):
    X, Y_global, Y_cpu = map(lambda x: np.asarray(x), (X, Y_global, Y_cpu))
    if X.ndim != 4 or X.shape[1:] != (18, 11, 3):
        raise CausalWindowError(f"expected X [B,18,11,3], got {X.shape}")
    if Y_global.shape != (len(X), 6) or Y_cpu.shape != (len(X), 6, 11):
        raise CausalWindowError("two-head target shape mismatch")
    if not all(np.isfinite(x).all() for x in (X, Y_global, Y_cpu)):
        raise CausalWindowError("non-finite two-head tensors")
    return X.astype(np.float32), Y_global.astype(np.float32), Y_cpu.astype(np.float32)


def inference_metadata(loader: CausalWindowLoader, checkpoint_sha256: str | None = None):
    if loader.scaler_provenance != "MANIFEST_VERIFIED_TRAIN_ONLY":
        raise CausalWindowError("inference metadata requires TRAIN-only scaler provenance")
    meta = TwoHeadMetadata().as_dict()
    meta["scaler_provenance"] = loader.scaler_provenance
    if checkpoint_sha256 is not None:
        meta["checkpoint_sha256"] = checkpoint_sha256
    return meta


def save_inference_metadata(path, loader: CausalWindowLoader, checkpoint_sha256=None):
    payload = inference_metadata(loader, checkpoint_sha256)
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def extract_policy_forecast(model_output):
    """Convert inverse-scaled model tuple into the exact 2x12 PPO block."""
    return extract_shared_forecasts_from_model_output(model_output, original_units=True)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def train_shared_two_head(model, train_loader, valid_loader, *, optimizer, epochs,
                          device="cpu", checkpoint_path=None, metadata=None):
    """Reference trainer for the adapted checkpoint; caller must run it on Kaggle.

    This function is intentionally not invoked by local tests or notebooks in
    this repository. It keeps global-demand loss independent from per-service
    CPU loss and saves metadata alongside the best validation checkpoint.
    """
    import torch
    from forecast_torch import shared_two_head_loss
    if epochs < 1 or checkpoint_path is None:
        raise ValueError("Kaggle trainer requires positive epochs and checkpoint_path")
    model = model.to(device)
    best = float("inf")
    history = []
    for epoch in range(int(epochs)):
        model.train(); train_loss = 0.0
        for X, y_global, y_cpu in train_loader:
            X, y_global, y_cpu = (x.to(device) for x in (X, y_global, y_cpu))
            optimizer.zero_grad(set_to_none=True)
            pred_global, pred_cpu = model(X)
            loss, _ = shared_two_head_loss(pred_global, pred_cpu,
                                           y_global.unsqueeze(-1), y_cpu.unsqueeze(-1))
            loss.backward(); optimizer.step(); train_loss += float(loss.detach().cpu())
        model.eval(); valid_loss = 0.0
        with torch.inference_mode():
            for X, y_global, y_cpu in valid_loader:
                X, y_global, y_cpu = (x.to(device) for x in (X, y_global, y_cpu))
                pred_global, pred_cpu = model(X)
                batch_loss, _ = shared_two_head_loss(
                    pred_global, pred_cpu, y_global.unsqueeze(-1), y_cpu.unsqueeze(-1))
                valid_loss += float(batch_loss.cpu())
        valid_loss /= max(1, len(valid_loader)); history.append({"epoch": epoch + 1, "valid_loss": valid_loss})
        if valid_loss < best:
            best = valid_loss
            payload = {"state_dict": model.state_dict(), "best_valid_loss": best,
                       "history": history, "metadata": metadata or TwoHeadMetadata().as_dict()}
            torch.save(payload, checkpoint_path)
    return history
