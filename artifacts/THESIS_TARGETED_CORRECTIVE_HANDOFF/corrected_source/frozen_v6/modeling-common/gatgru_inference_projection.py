"""Versioned non-negative projection boundary for physical forecast targets."""
from __future__ import annotations

import numpy as np


SCHEMA = "gatgru-nonnegative-projection-v1"
NONNEGATIVE_TARGETS = frozenset({"rps_in", "cpu_cores"})


def project_nonnegative(raw_predictions: np.ndarray, targets: list[str]) -> dict:
    """Return untouched raw outputs and separate non-negative forecasts."""
    raw = np.asarray(raw_predictions)
    if raw.ndim != 4 or raw.shape[-1] != len(targets):
        raise ValueError("forecasts must have [batch,horizon,service,target] shape")
    if set(targets) != NONNEGATIVE_TARGETS or len(targets) != len(NONNEGATIVE_TARGETS):
        raise ValueError("target order must contain rps_in and cpu_cores exactly once")
    if not np.isfinite(raw).all():
        raise ValueError("forecasts contain NaN or Inf")
    projected = raw.copy()
    for index, target in enumerate(targets):
        projected[..., index] = np.maximum(projected[..., index], 0)
    return {
        "schema": SCHEMA,
        "raw_predictions": raw.copy(),
        "projected_predictions": projected,
        "projection": "elementwise max(prediction, 0) in native units",
    }
