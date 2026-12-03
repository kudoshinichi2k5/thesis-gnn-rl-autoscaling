"""Observation-process helpers shared by the Digital Twin notebook and tests."""
from __future__ import annotations

import math


POLICY_CURRENT_FIELDS = (
    "rps",
    "cpu",
    "mem_mib",
    "p95",
    "ready",
    "pending",
    "cooldown",
)
POLICY_FORECAST_HORIZONS_SEC = (30, 60)
POLICY_FORECAST_TARGETS = ("rps_in", "cpu_cores")


_CURRENT_FEATURES = {
    "rps": ("requests/s", "completed service-rate view from the measurement contract"),
    "cpu": ("cores", "total service CPU from the Twin infrastructure model"),
    "mem_mib": ("MiB", "service memory state; runtime requires live Prometheus mapping"),
    "p95": ("ms", "sampled server-span p95; runtime estimand must match"),
    "ready": ("replicas", "READY replica count"),
    "pending": ("replicas", "pending startup count"),
    "cooldown": ("10-second ticks", "remaining scale cooldown"),
}
_FORECAST_FEATURES = {
    "rps_in": ("requests/s", "operationalized forecast from the frozen GAT-GRU output"),
    "cpu_cores": ("cores", "service CPU-core forecast from the frozen GAT-GRU output"),
}
_EDGE_FEATURES = {
    "call_rate": ("calls/s", "sampled service-edge call-rate view"),
    "call_ratio": ("dimensionless", "edge calls per source-service request"),
    "edge_latency_p95_ms": ("ms", "sampled upstream client-span p95"),
}


def policy_observation_block_dims(services, edges, edge_features):
    """Return the ordered raw observation block sizes used by the PPO policy."""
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
        "future": (
            len(POLICY_FORECAST_HORIZONS_SEC)
            * len(services)
            * len(POLICY_FORECAST_TARGETS)
        ),
        "graph": len(edges) * len(edge_features),
    }


def build_policy_observation(
    current,
    forecasts,
    edge_features,
    services,
    edges,
    edge_feature_names,
):
    """Pack raw PPO features in one canonical order for training and serving.

    The vector is not normalized here; PPO's saved VecNormalize statistics are
    a separate required part of the serving contract.
    """
    import numpy as np

    services = tuple(services)
    edges = tuple(tuple(edge) for edge in edges)
    edge_feature_names = tuple(edge_feature_names)
    expected_current = (len(services), len(POLICY_CURRENT_FIELDS))
    expected_forecast = (
        len(POLICY_FORECAST_HORIZONS_SEC),
        len(services),
        len(POLICY_FORECAST_TARGETS),
    )
    expected_edges = (len(edges), len(edge_feature_names))
    blocks = (
        ("current", np.asarray(current, dtype=np.float64), expected_current),
        ("forecasts", np.asarray(forecasts, dtype=np.float64), expected_forecast),
        ("edge_features", np.asarray(edge_features, dtype=np.float64), expected_edges),
    )
    for label, values, expected in blocks:
        if values.shape != expected:
            raise ValueError("%s shape %r does not match %r" % (label, values.shape, expected))
        if not np.isfinite(values).all():
            raise ValueError("%s contains NaN or Inf" % label)

    vector = np.concatenate(
        (
            np.asarray(current, dtype=np.float32).reshape(-1),
            np.asarray(forecasts, dtype=np.float32).reshape(-1),
            np.asarray(edge_features, dtype=np.float32).reshape(-1),
        )
    )
    expected_dimension = sum(
        policy_observation_block_dims(services, edges, edge_feature_names).values()
    )
    if vector.shape != (expected_dimension,) or not np.isfinite(vector).all():
        raise ValueError("packed PPO observation has invalid shape or values")
    return vector


def policy_observation_contract(services, edges, edge_feature_names):
    """Describe feature ordering, units, provenance, and runtime caveats."""
    services = tuple(services)
    edges = tuple(tuple(edge) for edge in edges)
    edge_feature_names = tuple(edge_feature_names)
    block_dims = policy_observation_block_dims(services, edges, edge_feature_names)
    fields = []
    for service_index, service in enumerate(services):
        for field_index, name in enumerate(POLICY_CURRENT_FIELDS):
            unit, source = _CURRENT_FEATURES[name]
            fields.append(
                {
                    "index": service_index * len(POLICY_CURRENT_FIELDS) + field_index,
                    "name": "current.%s.%s" % (service, name),
                    "unit": unit,
                    "source": source,
                    "runtime_parity": "requires an explicitly verified live metric adapter",
                }
            )
    offset = block_dims["current"]
    for horizon_index, horizon in enumerate(POLICY_FORECAST_HORIZONS_SEC):
        for service_index, service in enumerate(services):
            for target_index, target in enumerate(POLICY_FORECAST_TARGETS):
                unit, source = _FORECAST_FEATURES[target]
                index = (
                    offset
                    + horizon_index * len(services) * len(POLICY_FORECAST_TARGETS)
                    + service_index * len(POLICY_FORECAST_TARGETS)
                    + target_index
                )
                fields.append(
                    {
                        "index": index,
                        "name": "forecast.%ds.%s.%s" % (horizon, service, target),
                        "unit": unit,
                        "source": source,
                        "runtime_parity": "requires frozen checkpoint, scaler and measurement bridge",
                    }
                )
    offset += block_dims["future"]
    for edge_index, (source_service, target_service) in enumerate(edges):
        for feature_index, name in enumerate(edge_feature_names):
            unit, source = _EDGE_FEATURES.get(name, ("checkpoint-defined", "checkpoint feature"))
            fields.append(
                {
                    "index": offset + edge_index * len(edge_feature_names) + feature_index,
                    "name": "edge.%s->%s.%s" % (source_service, target_service, name),
                    "unit": unit,
                    "source": source,
                    "runtime_parity": "requires the same edge ordering and live telemetry semantics",
                }
            )
    return {
        "schema": "ppo-observation-contract-v2",
        "dimension": sum(block_dims.values()),
        "block_dimensions": block_dims,
        "normalization": "raw observation; apply only the saved PPO VecNormalize statistics",
        "excluded_features": {
            "reward_filter": (
                "Removed because the simulator reward includes model-only latency/error, "
                "action-cost and LOF terms without a verified online-equivalent signal."
            )
        },
        "fields": fields,
    }


def trace_level_counts(rng, trace_populations, frontend_index, sampling, no_trace_indices=()):
    """Sample correlated per-service trace counts from one root sampling decision.

    Conditional on the sampled root count, each downstream service count is a
    Hypergeometric thinning of the root traces that visit that service.  Its
    unconditional marginal is Binomial(N_i, p), while counts share the random
    root decision instead of being sampled independently per service.
    """
    populations = [max(0, int(round(float(value)))) for value in trace_populations]
    if not 0.0 <= float(sampling) <= 1.0:
        raise ValueError("sampling must be in [0,1]")
    root_population = int(populations[frontend_index])
    sampled_root = int(rng.binomial(root_population, sampling))
    counts = [0 for _ in populations]
    counts[frontend_index] = sampled_root
    for index, population in enumerate(populations):
        if index == frontend_index or index in no_trace_indices:
            continue
        # A trace either visits a service or does not. Multiple spans/calls in
        # one root trace are deliberately not reinterpreted as extra traces.
        visiting = min(int(population), root_population)
        if visiting and sampled_root:
            counts[index] = rng.hypergeometric(
                visiting, root_population - visiting, sampled_root
            )
    for index in no_trace_indices:
        counts[index] = 0
    return counts


def update_latency_ewma(previous, p95_raw, trace_count, threshold):
    """Update reward-only P95 EWMA without ever evaluating 0 * NaN.

    Missing raw P95 remains statistically missing. The returned value is finite
    because the reward filter starts from the SLO supplied by its caller as
    ``previous`` when no earlier observation exists.
    """
    count = int(trace_count)
    threshold = int(threshold)
    if count < 0 or threshold <= 0:
        raise ValueError("trace_count must be >=0 and threshold must be >0")
    if count == 0:
        if previous is None:
            raise ValueError("previous must be initialized for an empty trace window")
        value = float(previous)
        if not math.isfinite(value):
            raise FloatingPointError("previous EWMA must be finite")
        return value, value, 0.0
    raw = float(p95_raw)
    if not math.isfinite(raw):
        raise FloatingPointError("non-empty trace window requires finite raw P95")
    old = raw if previous is None else float(previous)
    if not math.isfinite(old):
        raise FloatingPointError("previous EWMA must be finite")
    alpha = min(1.0, float(count) / float(threshold))
    updated = alpha * raw + (1.0 - alpha) * old
    if not math.isfinite(updated):
        raise FloatingPointError("latency EWMA became non-finite")
    return updated, updated, alpha
