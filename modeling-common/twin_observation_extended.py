"""
twin_observation_extended.py - PPO observation interface with shared two-head forecasts.

Extends twin_observation.py to include +30s and +60s global demand + per-service CPU
predictions from the shared GAT-GRU model.

New observation shape: 89 dimensions
  - 65 current reactive features (11 services × 7 current fields)  [0:77]
  - 2 × (11 services × 2 targets) = 44 current forecast features   [77:121]
  - 2 × 15 edge features = 30 edge features                        [121:151]
  
Actually, let me recalculate:
  Current: 11 services × 7 fields = 77 dims
  Forecast: 2 horizons × 11 services × 2 targets = 44 dims
  Edges: 15 edges × 1 feature per edge = 15 dims
  Total: 77 + 44 + 15 = 136 dims (old contract)

With shared forecast:
  Current: 11 × 7 = 77 dims
  Forecast +30/+60: 1 global + 11 services = 12 dims per horizon = 24 total
  Reactive forecast: 2 horizons × 11 services × 2 targets = 44 dims
  Edges: 15 × 1 = 15 dims
  Total: 77 + 24 + 44 + 15 = 160 dims
"""
from __future__ import annotations

import numpy as np
from typing import Mapping, Sequence

from twin_observation import (
    POLICY_CURRENT_FIELDS,
    POLICY_FORECAST_HORIZONS_SEC,
    POLICY_FORECAST_TARGETS,
    _CURRENT_FEATURES,
    _FORECAST_FEATURES,
    _EDGE_FEATURES,
)


SHARED_FORECAST_TARGETS = ("demand_global", "cpu_per_service")  # Global RPS + 11×CPU


def policy_observation_block_dims_extended(services, edges, edge_features):
    """Return observation block sizes for PPO policy with shared GAT-GRU forecasts.
    
    Blocks:
      current: len(services) × len(POLICY_CURRENT_FIELDS)
      shared_forecast: len(POLICY_FORECAST_HORIZONS_SEC) × (1 + len(services))
                       (1 global demand + 11 per-service CPU per horizon)
      reactive_forecast: len(POLICY_FORECAST_HORIZONS_SEC) × len(services) × len(POLICY_FORECAST_TARGETS)
      graph: len(edges) × len(edge_features)
    """
    services = tuple(services)
    edges = tuple(tuple(edge) for edge in edges)
    edge_features = tuple(edge_features)
    if not services or len(set(services)) != len(services):
        raise ValueError("controlled services must be a non-empty unique sequence")
    if not edges or len(set(edges)) != len(edges):
        raise ValueError("edge identities must be a non-empty unique sequence")
    if not edge_features or len(set(edge_features)) != len(edge_features):
        raise ValueError("edge feature names must be a non-empty unique sequence")
    
    return {
        "current": len(services) * len(POLICY_CURRENT_FIELDS),
        "shared_forecast": len(POLICY_FORECAST_HORIZONS_SEC) * (1 + len(services)),
        "reactive_forecast": (
            len(POLICY_FORECAST_HORIZONS_SEC)
            * len(services)
            * len(POLICY_FORECAST_TARGETS)
        ),
        "graph": len(edges) * len(edge_features),
    }


def build_policy_observation_extended(
    current,
    shared_forecasts,
    reactive_forecasts,
    edge_features,
    services,
    edges,
    edge_feature_names,
):
    """Pack PPO features with shared GAT-GRU forecasts in canonical order.
    
    Args:
        current: [n_services, 7] reactive features (rps, cpu, mem, p95, ready, pending, cooldown)
        shared_forecasts: [2, 1+n_services] global demand (1) + per-service CPU (n_services)
                         for +30s and +60s horizons
        reactive_forecasts: [2, n_services, 2] reactive forecasts (rps_in, cpu_cores)
        edge_features: [n_edges, n_edge_features] edge telemetry
        services: service names
        edges: edge tuples (source, target)
        edge_feature_names: edge feature names
    
    Returns:
        [total_dims] observation vector
    """
    services = tuple(services)
    edges = tuple(tuple(edge) for edge in edges)
    edge_feature_names = tuple(edge_feature_names)
    
    expected_current = (len(services), len(POLICY_CURRENT_FIELDS))
    expected_shared = (len(POLICY_FORECAST_HORIZONS_SEC), 1 + len(services))
    expected_reactive = (
        len(POLICY_FORECAST_HORIZONS_SEC),
        len(services),
        len(POLICY_FORECAST_TARGETS),
    )
    expected_edges = (len(edges), len(edge_feature_names))
    
    blocks = (
        ("current", np.asarray(current, dtype=np.float64), expected_current),
        ("shared_forecasts", np.asarray(shared_forecasts, dtype=np.float64), expected_shared),
        ("reactive_forecasts", np.asarray(reactive_forecasts, dtype=np.float64), expected_reactive),
        ("edge_features", np.asarray(edge_features, dtype=np.float64), expected_edges),
    )
    
    for label, values, expected in blocks:
        if values.shape != expected:
            raise ValueError(f"{label} shape {values.shape} does not match {expected}")
        if not np.isfinite(values).all():
            raise ValueError(f"{label} contains NaN or Inf")
    
    vector = np.concatenate((
        np.asarray(current, dtype=np.float32).reshape(-1),
        np.asarray(shared_forecasts, dtype=np.float32).reshape(-1),
        np.asarray(reactive_forecasts, dtype=np.float32).reshape(-1),
        np.asarray(edge_features, dtype=np.float32).reshape(-1),
    ))
    
    expected_dimension = sum(
        policy_observation_block_dims_extended(services, edges, edge_feature_names).values()
    )
    if vector.shape != (expected_dimension,):
        raise ValueError(f"packed observation shape {vector.shape} does not match {(expected_dimension,)}")
    if not np.isfinite(vector).all():
        raise ValueError("packed PPO observation contains NaN or Inf")
    
    return vector


def extract_shared_forecasts_from_model_output(
    model_output: np.ndarray,
    horizon_bins: int = 6,
) -> np.ndarray:
    """Extract shared forecast for +30s and +60s from 6-bin model output.
    
    Args:
        model_output: [1, 6, 11, 2] from two-head GAT-GRU
                      Dimension order: [global_demand_1_6, cpu_per_service_1_6, cpu_per_service_1_6, ...]
                      Actually shape is [B=1, H=6, N=11, 2] where:
                      - Indices 0: global demand repeated 11× (use [0,0:1] once per horizon)
                      - Indices 1: per-service CPU [0, :, :, 1]
        horizon_bins: total forecast bins (6 = 60s)
    
    Returns:
        [2, 1+11] array with [demand_+30s, demand_+60s, cpu_svc1_+30s, ..., cpu_svc11_+30s, 
                              cpu_svc1_+60s, ..., cpu_svc11_+60s]
        Actually: [H_indices, 1+N] where:
          - [0, 0] = global demand at +30s (bin 3)
          - [0, 1:12] = per-service CPU at +30s
          - [1, 0] = global demand at +60s (bin 5)
          - [1, 1:12] = per-service CPU at +60s
    """
    model_output = np.asarray(model_output, dtype=np.float32)
    if model_output.shape != (1, 6, 11, 2):
        raise ValueError(f"Expected model_output shape (1, 6, 11, 2), got {model_output.shape}")
    
    # Extract +30s (bin 3) and +60s (bin 5)
    # Note: bin indices are 0-based, so +30s is at index 3 (bins 0,1,2 are 0-30s)
    demand_30s = model_output[0, 3, 0, 0]  # First service's global demand at +30s
    cpu_30s = model_output[0, 3, :, 1]    # All services' CPU at +30s
    
    demand_60s = model_output[0, 5, 0, 0]  # First service's global demand at +60s
    cpu_60s = model_output[0, 5, :, 1]    # All services' CPU at +60s
    
    # Pack into [2, 1+11]
    shared_forecasts = np.array([
        np.concatenate(([demand_30s], cpu_30s)),  # +30s: [1 global, 11 CPU]
        np.concatenate(([demand_60s], cpu_60s)),  # +60s: [1 global, 11 CPU]
    ], dtype=np.float32)
    
    return shared_forecasts


def policy_observation_contract_extended(services, edges, edge_feature_names):
    """Describe extended feature ordering, units, provenance, and runtime caveats."""
    services = tuple(services)
    edges = tuple(tuple(edge) for edge in edges)
    edge_feature_names = tuple(edge_feature_names)
    block_dims = policy_observation_block_dims_extended(services, edges, edge_feature_names)
    fields = []
    
    # Current reactive features
    for service_index, service in enumerate(services):
        for field_index, name in enumerate(POLICY_CURRENT_FIELDS):
            unit, source = _CURRENT_FEATURES[name]
            fields.append({
                "index": service_index * len(POLICY_CURRENT_FIELDS) + field_index,
                "name": f"current.{service}.{name}",
                "unit": unit,
                "source": source,
                "runtime_parity": "requires an explicitly verified live metric adapter",
            })
    
    # Shared GAT-GRU forecasts
    offset = block_dims["current"]
    for horizon_index, horizon in enumerate(POLICY_FORECAST_HORIZONS_SEC):
        # Global demand (index 0 within this horizon's block)
        fields.append({
            "index": offset + horizon_index * (1 + len(services)),
            "name": f"shared_forecast.{horizon}s.global_demand_rps",
            "unit": "requests/s",
            "source": "SharedTwoHeadGATGRU global head output",
            "runtime_parity": "requires frozen checkpoint, scaler, and measurement bridge",
        })
        # Per-service CPU
        for service_index, service in enumerate(services):
            fields.append({
                "index": offset + horizon_index * (1 + len(services)) + 1 + service_index,
                "name": f"shared_forecast.{horizon}s.{service}.cpu_cores",
                "unit": "cores",
                "source": "SharedTwoHeadGATGRU node head output",
                "runtime_parity": "requires frozen checkpoint, scaler, and measurement bridge",
            })
    
    # Reactive forecasts (legacy, for compatibility)
    offset += block_dims["shared_forecast"]
    for horizon_index, horizon in enumerate(POLICY_FORECAST_HORIZONS_SEC):
        for service_index, service in enumerate(services):
            for target_index, target in enumerate(POLICY_FORECAST_TARGETS):
                unit, source = _FORECAST_FEATURES.get(target, ("unknown", "unknown"))
                index = (
                    offset
                    + horizon_index * len(services) * len(POLICY_FORECAST_TARGETS)
                    + service_index * len(POLICY_FORECAST_TARGETS)
                    + target_index
                )
                fields.append({
                    "index": index,
                    "name": f"reactive_forecast.{horizon}s.{service}.{target}",
                    "unit": unit,
                    "source": source,
                    "runtime_parity": "requires frozen checkpoint, scaler and measurement bridge",
                })
    
    # Edge features
    offset += block_dims["reactive_forecast"]
    for edge_index, (source_service, target_service) in enumerate(edges):
        for feature_index, name in enumerate(edge_feature_names):
            unit, source = _EDGE_FEATURES.get(name, ("checkpoint-defined", "checkpoint feature"))
            fields.append({
                "index": offset + edge_index * len(edge_feature_names) + feature_index,
                "name": f"edge.{source_service}->{target_service}.{name}",
                "unit": unit,
                "source": source,
                "runtime_parity": "requires the same edge ordering and live telemetry semantics",
            })
    
    return {
        "schema": "ppo-observation-contract-extended-v1",
        "dimension": sum(block_dims.values()),
        "block_dimensions": block_dims,
        "new_in_v1": {
            "shared_forecasts": "Global RPS + per-service CPU from SharedTwoHeadGATGRU",
            "capability": "Enables PPO to plan based on exogenous demand 30/60s ahead with per-service granularity",
        },
        "normalization": "raw observation; apply only the saved PPO VecNormalize statistics",
        "fields": fields,
    }
