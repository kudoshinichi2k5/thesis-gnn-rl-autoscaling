"""Causal D1 TRAIN/VALID windows for the shared two-head contract."""
from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import NamedTuple, Sequence

import numpy as np

from forecast_data import SERVICES, STATIC_EDGES
from shared_feature_contract import (
    STEP_SEC, NODE_FEATURES, GLOBAL_TARGETS, NODE_TARGETS,
    SharedFeatureAdapter, SharedFeatureContractError,
)

WINDOW_BINS = 18
HORIZON_BINS = 6
WARMUP_BINS = 6


class CausalWindowError(ValueError):
    """A source, split, shape or timing contract violation."""


class D1Run(NamedTuple):
    key: str
    directory: Path
    start_sec: float
    end_sec: float
    source_run_id: str


class CausalWindowLoader:
    def __init__(self, runs: Sequence[D1Run], window_bins=WINDOW_BINS,
                 horizon_bins=HORIZON_BINS, warmup_bins=WARMUP_BINS):
        if min(window_bins, horizon_bins) < 1 or warmup_bins < 0:
            raise CausalWindowError("Invalid windows/horizon/warmup")
        self.runs = tuple(runs)
        self.window_bins, self.horizon_bins, self.warmup_bins = map(
            int, (window_bins, horizon_bins, warmup_bins))
        self.min_run_bins = self.warmup_bins + self.window_bins + self.horizon_bins
        if len({r.key for r in self.runs}) != len(self.runs):
            raise CausalWindowError("Duplicate run key")
        self.adapter = SharedFeatureAdapter(SERVICES, STATIC_EDGES)
        self.X_scaler = self.Y_scaler_global = self.Y_scaler_node = None
        self.scaler_provenance = None

    def _run_bins(self, run):
        d = Path(run.directory)
        meta_path = d / "meta.json"
        if not meta_path.is_file():
            raise CausalWindowError(f"{run.key}: meta.json missing; epoch alignment cannot be guessed")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
            start, end = float(meta["start"]), float(meta["end"])
            if not np.isfinite([start, end]).all() or end <= start:
                raise ValueError("invalid meta.start/end")
            if abs(float(run.start_sec) - start) > 1 or abs(float(run.end_sec) - end) > 1:
                raise CausalWindowError(f"{run.key}: run start/end disagree with authoritative meta.json")
            if str(meta.get("run_id")) != str(run.source_run_id):
                raise CausalWindowError(f"{run.key}: source_run_id mismatch")
            if str(meta.get("split", "train")).lower() not in {"train", "val", "valid", "validation"}:
                raise CausalWindowError(f"{run.key}: split is not TRAIN/VALID")
            ts, x, yg, yn = self.adapter.from_d1_train_csv(
                d / "arrival_trace.csv", d / "node_metrics.csv", trace_epoch_origin=start)
        except (ValueError, TypeError, KeyError, OSError, SharedFeatureContractError) as exc:
            raise CausalWindowError(f"{run.key}: D1 input contract failed: {exc}") from exc
        if not np.allclose(np.diff(ts), STEP_SEC, rtol=0, atol=1e-6):
            raise CausalWindowError(f"{run.key}: non-contiguous D1 observation grid")
        if x.shape != (len(ts), len(SERVICES), len(NODE_FEATURES)):
            raise CausalWindowError(f"{run.key}: incorrect shared node tensor shape")
        if yg.shape != (len(ts), 1) or yn.shape != (len(ts), len(SERVICES), 1):
            raise CausalWindowError(f"{run.key}: incorrect two-head target shapes")
        if not all(np.isfinite(a).all() for a in (x, yg, yn)):
            raise CausalWindowError(f"{run.key}: NaN or Inf in D1 features")
        if len(ts) < self.min_run_bins:
            raise CausalWindowError(f"{run.key}: {len(ts)} bins, need {self.min_run_bins}")
        return ts, x, yg, yn

    def _extract_run_windows(self, run):
        ts, x, yg, yn = self._run_bins(run)
        out_x, out_g, out_n = [], [], []
        for i in range(self.warmup_bins, len(ts) - self.window_bins - self.horizon_bins + 1):
            t = i + self.window_bins
            out_x.append(x[i:t].copy())
            out_g.append(yg[t:t + self.horizon_bins, 0].copy())
            out_n.append(yn[t:t + self.horizon_bins, :, 0].copy())
        if not out_x:
            raise CausalWindowError(f"{run.key}: no legal causal windows")
        return out_x, out_g, out_n

    def load_windows(self, runs=None, return_run_ids=False):
        source = self.runs if runs is None else tuple(runs)
        if not source:
            raise CausalWindowError("No authorized D1 runs supplied")
        xs, gs, ns, ids = [], [], [], []
        for run in source:
            x, g, n = self._extract_run_windows(run)
            xs.extend(x); gs.extend(g); ns.extend(n); ids.extend([run.key] * len(x))
        result = (np.asarray(xs, dtype=np.float32), np.asarray(gs, dtype=np.float32),
                  np.asarray(ns, dtype=np.float32))
        return (*result, np.asarray(ids)) if return_run_ids else result

    def fit_scalers(self, X_train, Y_global_train, Y_node_train, *, source_split):
        if source_split.lower() != "train":
            raise CausalWindowError("Scaler calibration forbidden outside D1 TRAIN")
        from sklearn.preprocessing import StandardScaler
        X, Yg, Yn = (np.asarray(a) for a in (X_train, Y_global_train, Y_node_train))
        if (X.ndim != 4 or X.shape[1:] != (self.window_bins, len(SERVICES), len(NODE_FEATURES))
                or Yg.shape != (len(X), self.horizon_bins)
                or Yn.shape != (len(X), self.horizon_bins, len(SERVICES))):
            raise CausalWindowError("Scaler training tensors violate D1 shapes")
        if not len(X) or not all(np.isfinite(a).all() for a in (X, Yg, Yn)):
            raise CausalWindowError("Scaler training requires nonempty finite arrays")
        self.X_scaler = StandardScaler().fit(X.reshape(-1, len(NODE_FEATURES)))
        self.Y_scaler_global = StandardScaler().fit(Yg.reshape(-1, 1))
        self.Y_scaler_node = StandardScaler().fit(Yn.reshape(-1, len(SERVICES)))
        self.scaler_provenance = "CALLER_ATTESTED_TRAIN_ONLY"

    def transform(self, X, Yg, Yn):
        if any(s is None for s in (self.X_scaler, self.Y_scaler_global, self.Y_scaler_node)):
            raise CausalWindowError("Scalers not fitted")
        X, Yg, Yn = (np.asarray(a) for a in (X, Yg, Yn))
        if (X.ndim != 4 or X.shape[1:] != (self.window_bins, len(SERVICES), len(NODE_FEATURES))
                or Yg.shape != (len(X), self.horizon_bins)
                or Yn.shape != (len(X), self.horizon_bins, len(SERVICES))):
            raise CausalWindowError("Transform tensors violate D1 shape contract")
        if not all(np.isfinite(a).all() for a in (X, Yg, Yn)):
            raise CausalWindowError("NaN or Inf before scaling")
        sx = self.X_scaler.transform(X.reshape(-1, len(NODE_FEATURES))).reshape(X.shape)
        sg = self.Y_scaler_global.transform(Yg.reshape(-1, 1)).reshape(Yg.shape)
        sn = self.Y_scaler_node.transform(Yn.reshape(-1, len(SERVICES))).reshape(Yn.shape)
        return tuple(a.astype(np.float32) for a in (sx, sg, sn))

    def checkpoint_dict(self):
        if self.X_scaler is None:
            raise CausalWindowError("Cannot export unfitted scalers")
        return {"schema": "shared_two_head_d1_causal_v2", "window_bins": self.window_bins,
                "horizon_bins": self.horizon_bins, "warmup_bins": self.warmup_bins,
                "services": list(SERVICES), "graph_edges": [list(e) for e in STATIC_EDGES],
                "node_features": list(NODE_FEATURES), "global_targets": list(GLOBAL_TARGETS),
                "node_targets": list(NODE_TARGETS), "scaler_provenance": self.scaler_provenance,
                "X_scaler": pickle.dumps(self.X_scaler),
                "Y_scaler_global": pickle.dumps(self.Y_scaler_global),
                "Y_scaler_node": pickle.dumps(self.Y_scaler_node)}

    @classmethod
    def from_checkpoint(cls, checkpoint):
        required = {"schema": "shared_two_head_d1_causal_v2", "services": list(SERVICES),
                    "graph_edges": [list(e) for e in STATIC_EDGES], "node_features": list(NODE_FEATURES),
                    "global_targets": list(GLOBAL_TARGETS), "node_targets": list(NODE_TARGETS)}
        if any(checkpoint.get(k) != v for k, v in required.items()):
            raise CausalWindowError("Checkpoint violates two-head data contract")
        loader = cls([], checkpoint["window_bins"], checkpoint["horizon_bins"], checkpoint["warmup_bins"])
        loader.X_scaler = pickle.loads(checkpoint["X_scaler"])
        loader.Y_scaler_global = pickle.loads(checkpoint["Y_scaler_global"])
        loader.Y_scaler_node = pickle.loads(checkpoint["Y_scaler_node"])
        loader.scaler_provenance = checkpoint["scaler_provenance"]
        return loader
