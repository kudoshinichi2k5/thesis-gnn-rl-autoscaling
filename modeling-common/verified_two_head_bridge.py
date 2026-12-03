"""Manifest-gated D1 split preparation and inverse-scaled two-head inference."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Sequence

import numpy as np

from d1_causal_pipeline import CausalWindowError, CausalWindowLoader, D1Run
from forecast_data import SERVICES, STATIC_EDGES


class CampaignSplitGate:
    def __init__(self, campaign_order):
        self.path = Path(campaign_order)
        raw = self.path.read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        executions = json.loads(raw.decode("utf-8-sig")).get("executions")
        if not isinstance(executions, list) or not executions:
            raise CausalWindowError("D1 campaign_order.json has no executions")
        self.entries = {}
        for item in executions:
            rid = str(item.get("cell_id", "")).strip()
            split = str(item.get("split", "")).strip().lower()
            role = str(item.get("role", "")).strip().lower()
            if not rid or rid in self.entries:
                raise CausalWindowError("D1 campaign run IDs missing/duplicated")
            if split not in ("train", "validation", "test", "control"):
                raise CausalWindowError(f"D1 campaign split unknown: {rid}={split}")
            self.entries[rid] = {"split": split, "role": role}

    def assert_runs(self, runs: Sequence[D1Run], split: str):
        split = split.lower()
        if split not in ("train", "validation"):
            raise CausalWindowError("Only independent TRAIN or VALIDATION allowed")
        if not runs:
            raise CausalWindowError(f"Missing independent {split} runs")
        ids = []
        for run in runs:
            rid = str(run.source_run_id)
            entry = self.entries.get(rid)
            if entry is None or entry["split"] != split or entry["role"] != "study":
                raise CausalWindowError(f"Run {rid} is not a campaign-authorized {split} study")
            if Path(run.directory).name != rid:
                raise CausalWindowError(f"Run path does not match campaign ID: {rid}")
            ids.append(rid)
        if len(ids) != len(set(ids)):
            raise CausalWindowError("Duplicate D1 runs in a split")
        return tuple(sorted(ids))


def prepare_verified_d1_splits(train_runs, val_runs, campaign_order):
    gate = CampaignSplitGate(campaign_order)
    train_ids = gate.assert_runs(train_runs, "train")
    val_ids = gate.assert_runs(val_runs, "validation")
    if set(train_ids) & set(val_ids):
        raise CausalWindowError("TRAIN/VALID IDs overlap")
    loader = CausalWindowLoader(train_runs)
    valid_loader = CausalWindowLoader(val_runs)
    train_raw, val_raw = loader.load_windows(), valid_loader.load_windows()
    loader.fit_scalers(*train_raw, source_split="TRAIN")
    loader.scaler_provenance = "MANIFEST_VERIFIED_TRAIN_ONLY"
    train_scaled, val_scaled = loader.transform(*train_raw), loader.transform(*val_raw)
    if not all(np.isfinite(a).all() for a in (*train_scaled, *val_scaled)):
        raise CausalWindowError("Nonfinite scaled TRAIN/VALID data")
    meta = {"schema": "d1-independent-train-valid-v1", "campaign_manifest_sha256": gate.sha256,
            "train_ids": list(train_ids), "validation_ids": list(val_ids),
            "train_windows": int(len(train_raw[0])), "validation_windows": int(len(val_raw[0])),
            "model_weights_updated": False, "sealed_test_used": False,
            "scaler_fit_split": "TRAIN", "node_features": ["exogenous_arrival_rps", "cpu_cores", "replicas"],
            "service_order": list(SERVICES), "graph_edges": [list(e) for e in STATIC_EDGES],
            "limitations": ["This validates data loading and split isolation, not DL forecast skill",
                            "Exogenous event counts are not ingress HTTP RPS"]}
    return loader, train_raw, val_raw, train_scaled, val_scaled, meta


class FrozenTwoHeadPredictionBridge:
    output_unit = "physical"

    def __init__(self, model, loader, *, checkpoint_path, checkpoint_sha256=None, device="cpu"):
        if loader.scaler_provenance != "MANIFEST_VERIFIED_TRAIN_ONLY":
            raise CausalWindowError("Only manifest-verified TRAIN scalers may be served to PPO")
        checkpoint_path = Path(checkpoint_path)
        if not checkpoint_path.is_file():
            raise CausalWindowError("Checkpoint bytes are required for SHA verification")
        actual_sha = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
        if checkpoint_sha256 is not None and checkpoint_sha256.lower() != actual_sha:
            raise CausalWindowError("Checkpoint SHA256 does not match checkpoint bytes")
        import torch
        if not isinstance(model, torch.nn.Module):
            raise TypeError("The two-head model must be a torch.nn.Module")
        self.model, self.loader = model.to(device).eval(), loader
        self.checkpoint_sha256, self.device = actual_sha, device
        self.last_clip_counts = None

    def predict(self, history_raw):
        import torch
        X = np.asarray(history_raw, dtype=np.float32)
        if X.ndim != 4 or X.shape[1:] != (18, len(SERVICES), 3):
            raise CausalWindowError("Inference input must be [B,18,11,3] in raw D1 units")
        if not np.isfinite(X).all():
            raise CausalWindowError("Inference input contains NaN or Inf")
        sx = self.loader.X_scaler.transform(X.reshape(-1, 3)).reshape(X.shape).astype(np.float32)
        with torch.inference_mode():
            output = self.model(torch.from_numpy(sx).to(self.device))
        if not isinstance(output, (tuple, list)) or len(output) != 2:
            raise CausalWindowError("Adapted model must return (global_head, cpu_head)")
        global_scaled, cpu_scaled = (np.asarray(y.detach().cpu(), dtype=np.float32) for y in output)
        B = len(X)
        if global_scaled.shape != (B, 6, 1) or cpu_scaled.shape != (B, 6, len(SERVICES), 1):
            raise CausalWindowError(f"Wrong two-head output shapes: {global_scaled.shape}, {cpu_scaled.shape}")
        inv_g = self.loader.Y_scaler_global.inverse_transform(global_scaled.reshape(-1, 1)).reshape(global_scaled.shape)
        inv_cpu = self.loader.Y_scaler_node.inverse_transform(cpu_scaled[..., 0].reshape(-1, len(SERVICES))).reshape(B, 6, len(SERVICES), 1)
        self.last_clip_counts = {"global": int(np.count_nonzero(inv_g < 0)), "cpu": int(np.count_nonzero(inv_cpu < 0))}
        return np.maximum(inv_g, 0).astype(np.float32), np.maximum(inv_cpu, 0).astype(np.float32)
