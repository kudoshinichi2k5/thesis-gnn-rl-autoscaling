"""Inference boundary for the frozen GAT-GRU checkpoint.

The boundary consumes one complete, regularly sampled observation window. It
does not collect telemetry, load PPO artifacts, or expose cluster mutation.
"""
from __future__ import annotations

import hashlib
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from gatgru_inference_projection import project_nonnegative
from gatgru_measurement_adapter import (
    MeasurementBridgeConfig,
    TwinMeasurementAdapter,
)


SERVING_SCHEMA = "gatgru-shadow-serving-v1"
REQUIRED_HORIZONS_SEC = (30, 60)


class ServingContractError(ValueError):
    """Raised when an inference request violates the frozen runtime contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FrozenGATGRUServing:
    """Validate and serve sampled-unit forecasts from one trusted checkpoint."""

    def __init__(
        self,
        predictor: Any,
        *,
        expected_checkpoint_sha256: str,
        max_observation_age_sec: float = 20.0,
        bridge_config: MeasurementBridgeConfig | None = None,
    ) -> None:
        checkpoint_path = Path(predictor.checkpoint_path)
        if not checkpoint_path.is_file():
            raise ServingContractError("checkpoint file is missing")
        actual_hash = _sha256(checkpoint_path)
        if actual_hash.lower() != expected_checkpoint_sha256.lower():
            raise ServingContractError("checkpoint SHA-256 differs from the approved artifact")
        if (
            isinstance(max_observation_age_sec, bool)
            or not math.isfinite(float(max_observation_age_sec))
            or float(max_observation_age_sec) < 0
        ):
            raise ServingContractError("maximum observation age must be finite and non-negative")

        meta = predictor.meta
        contract = meta.get("data_contract", {})
        self.step_sec = int(contract.get("step_sec", 0))
        self.window = int(meta.get("config", {}).get("window", 0))
        self.horizon = int(contract.get("horizon", 0))
        if (
            self.step_sec <= 0
            or self.window <= 0
            or self.horizon <= 0
            or meta.get("targets") != ["rps_in", "cpu_cores"]
            or self.step_sec * self.horizon < max(REQUIRED_HORIZONS_SEC)
            or any(horizon % self.step_sec for horizon in REQUIRED_HORIZONS_SEC)
        ):
            raise ServingContractError("checkpoint does not support the serving horizon contract")

        self.predictor = predictor
        self.checkpoint_sha256 = actual_hash
        self.max_observation_age_sec = float(max_observation_age_sec)
        self.bridge_config = bridge_config or MeasurementBridgeConfig()
        self.adapter = TwinMeasurementAdapter(
            meta["services"],
            predictor.edges_named,
            meta["node_features"],
            meta["edge_features"],
            self.bridge_config,
        )

    def predict(
        self,
        node_window,
        edge_window,
        *,
        sample_times_epoch,
        node_feature_order,
        edge_feature_order,
        service_order,
        edge_order,
        source_units,
        now=None,
    ) -> dict[str, Any]:
        """Return projected +30s/+60s forecasts and their raw counterpart.

        ``sample_times_epoch`` contains the end time of each complete input
        bin. The last timestamp is the observation as-of boundary.
        """
        started = time.perf_counter()
        now_epoch = time.time() if now is None else float(now)
        if not math.isfinite(now_epoch):
            raise ServingContractError("current time must be finite")
        x = np.asarray(node_window, dtype=np.float32)
        e = np.asarray(edge_window, dtype=np.float32)
        times = np.asarray(sample_times_epoch, dtype=np.float64)
        if x.ndim != 3 or e.ndim != 3:
            raise ServingContractError("one observation must use rank-3 node and edge windows")
        if x.shape != (
            self.window,
            len(self.predictor.meta["services"]),
            len(self.predictor.meta["node_features"]),
        ):
            raise ServingContractError("node window shape differs from checkpoint")
        if e.shape != (
            self.window,
            len(self.predictor.edges_named),
            len(self.predictor.meta["edge_features"]),
        ):
            raise ServingContractError("edge window shape differs from checkpoint")
        if times.shape != (self.window,) or not np.isfinite(times).all():
            raise ServingContractError("sample timestamps must match the complete input window")
        if not np.isfinite(x).all() or not np.isfinite(e).all():
            raise ServingContractError("observation window contains NaN or Inf")
        if source_units not in {"operational", "sampled"}:
            raise ServingContractError("source_units must be explicit: operational or sampled")
        if tuple(service_order) != tuple(self.predictor.meta["services"]):
            raise ServingContractError("service order differs from checkpoint")
        if tuple(map(tuple, edge_order)) != tuple(map(tuple, self.predictor.edges_named)):
            raise ServingContractError("edge order differs from checkpoint")
        self.adapter.validate_feature_order(node_feature_order, edge_feature_order)

        gaps = np.diff(times)
        if not np.allclose(gaps, self.step_sec, rtol=0.0, atol=1e-3):
            raise ServingContractError("observation bins are not regularly spaced at checkpoint step_sec")
        observed_at = float(times[-1])
        age_sec = now_epoch - observed_at
        if age_sec < 0:
            raise ServingContractError("latest complete observation is in the future")
        if age_sec > self.max_observation_age_sec:
            raise ServingContractError("latest complete observation is stale")

        raw = self.predictor.predict_twin(
            x[np.newaxis, ...],
            e[np.newaxis, ...],
            source_units=source_units,
            bridge_config=self.bridge_config,
            node_feature_order=node_feature_order,
            edge_feature_order=edge_feature_order,
        )
        projection = project_nonnegative(raw, self.predictor.meta["targets"])
        projected = projection["projected_predictions"]
        if projected.shape != (
            1,
            self.horizon,
            len(self.predictor.meta["services"]),
            2,
        ):
            raise ServingContractError("checkpoint returned an unexpected forecast shape")

        services = tuple(self.predictor.meta["services"])
        rps_index = self.predictor.meta["targets"].index("rps_in")
        cpu_index = self.predictor.meta["targets"].index("cpu_cores")
        forecasts = {}
        for horizon_sec in REQUIRED_HORIZONS_SEC:
            index = horizon_sec // self.step_sec - 1
            if index < 0 or index >= self.horizon:
                raise ServingContractError("requested horizon is not present in checkpoint output")
            sampled_rps = projected[0, index, :, rps_index]
            operational_rps = self.adapter.sampled_service_rps_to_operational(sampled_rps)
            forecasts[horizon_sec] = {
                "sampled_rps_in": {
                    service: float(sampled_rps[i]) for i, service in enumerate(services)
                },
                "operational_rps_in": {
                    service: float(operational_rps[i]) for i, service in enumerate(services)
                },
                "cpu_cores": {
                    service: float(projected[0, index, i, cpu_index])
                    for i, service in enumerate(services)
                },
            }
        return {
            "schema": SERVING_SCHEMA,
            "mode": "SHADOW",
            "checkpoint_sha256": self.checkpoint_sha256,
            "observed_at_epoch": observed_at,
            "inference_computed_at_epoch": now_epoch,
            "observation_age_sec": age_sec,
            "step_sec": self.step_sec,
            "window_steps": self.window,
            "forecast_horizon_sec": list(REQUIRED_HORIZONS_SEC),
            "source_units": source_units,
            "projection": projection["projection"],
            "raw_predictions": projection["raw_predictions"],
            "projected_predictions": projected,
            "forecasts": forecasts,
            "inference_latency_ms": (time.perf_counter() - started) * 1000.0,
            "mutates_cluster": False,
        }
