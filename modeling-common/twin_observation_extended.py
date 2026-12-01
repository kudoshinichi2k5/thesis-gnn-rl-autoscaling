"""Strict 65D reactive + 24D two-head forecast PPO observation bridge."""
from __future__ import annotations

import numpy as np

CURRENT_DIM = 65
SERVICES = 11
HORIZON_BINS = 6
SHARED_DIM = 2 * (1 + SERVICES)
OBS_DIM = CURRENT_DIM + SHARED_DIM
HORIZON_SECONDS = (30, 60)
BIN_END_INDICES = (2, 5)


def _array(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float32)


def extract_shared_forecasts_from_model_output(model_output, *, original_units=True):
    if original_units is not True:
        raise ValueError("Forecasts must be inverse-scaled to original physical units")
    if not isinstance(model_output, (tuple, list)) or len(model_output) != 2:
        raise ValueError("Expected actual two-head tuple (global_head, cpu_head), not legacy 11x2 tensor")
    global_head, cpu_head = _array(model_output[0]), _array(model_output[1])
    if global_head.shape != (1, HORIZON_BINS, 1):
        raise ValueError(f"Global head shape must be (1,6,1), got {global_head.shape}")
    if cpu_head.shape != (1, HORIZON_BINS, SERVICES, 1):
        raise ValueError(f"CPU head shape must be (1,6,11,1), got {cpu_head.shape}")
    if not np.isfinite(global_head).all() or not np.isfinite(cpu_head).all():
        raise ValueError("Two-head forecast contains NaN/Inf")
    if np.any(global_head < 0) or np.any(cpu_head < 0):
        raise ValueError("Nonphysical negative forecast")
    return np.stack([np.concatenate((global_head[0, i], cpu_head[0, i, :, 0]))
                     for i in BIN_END_INDICES]).astype(np.float32)


def policy_observation_block_dims_extended(*_args, **_kwargs):
    return {"current": CURRENT_DIM, "shared_forecast": SHARED_DIM}


def build_policy_observation_extended(current, shared_forecasts, *_args, **kwargs):
    if _args or kwargs:
        raise ValueError("Legacy 160D/edge/duplicate forecast blocks are forbidden")
    cur, shared = _array(current), _array(shared_forecasts)
    if cur.shape != (CURRENT_DIM,):
        raise ValueError(f"Current observation must be the existing 65D PPO state, got {cur.shape}")
    if shared.shape != (2, 1 + SERVICES):
        raise ValueError(f"Shared two-head block must be (2,12), got {shared.shape}")
    if not np.isfinite(cur).all() or not np.isfinite(shared).all():
        raise ValueError("PPO input NaN or Inf")
    if np.any(cur < 0) or np.any(shared < 0):
        raise ValueError("PPO observation has negative physical values")
    return np.concatenate((cur, shared.reshape(-1))).astype(np.float32)


def policy_observation_contract_extended(*_args, **_kwargs):
    return {"schema": "ppo-65-current-plus-24-two-head-v2", "dimension": OBS_DIM,
            "block_dimensions": policy_observation_block_dims_extended(),
            "horizons_seconds": list(HORIZON_SECONDS),
            "forecast_bin_end_indices": list(BIN_END_INDICES),
            "global_unit": "exogenous trace events/s, not service/http request RPS",
            "cpu_unit": "cores, trailing historical 40s window",
            "graph": "15 static edges consumed in GAT, not telemetry fields",
            "status": "INTERFACE_ONLY_UNTIL_ADAPTED_CHECKPOINT"}
