"""Causal-as-of reference forecasts from verified D1 factual histories."""
from __future__ import annotations

import numpy as np

from control_oriented_simulator import SERVICES, SERVICE_EDGES
from empirical_profile_env import EDGE_FEATURES, NODE_FEATURES, _features
from request_queue_simulator import CONTROLLED


def reference_forecasts(*, store, serving, execution_id, episode_origin_epoch,
                        horizon_seconds, trace_id):
    """Forecast at each 30s boundary; the episode origin is an actual history end.

    The caller must independently verify that the replayed arrival trace and its
    clock origin correspond to this execution and trace group.
    """
    if type(episode_origin_epoch) is not int:
        raise ValueError("episode origin must be an integer factual history boundary")
    if type(horizon_seconds) is not int or horizon_seconds < 30 or horizon_seconds % 30:
        raise ValueError("horizon must be a positive multiple of 30 seconds")
    rows = {}
    for offset in range(0, horizon_seconds + 1, 30):
        end = episode_origin_epoch + offset
        history = store.factual_history(execution_id, end)
        if any(row["split"] != "train" or row["trace_group"] != trace_id for row in history):
            raise ValueError("factual history does not match the authorized training trace")
        nodes, edges = zip(*(_features(row) for row in history))
        forecast = serving.predict(
            np.asarray(nodes), np.asarray(edges),
            sample_times_epoch=np.asarray([row["end_epoch"] for row in history]),
            node_feature_order=NODE_FEATURES, edge_feature_order=EDGE_FEATURES,
            service_order=SERVICES, edge_order=SERVICE_EDGES,
            source_units="sampled", now=float(end),
        )
        values = np.asarray([
            [[forecast["forecasts"][h]["sampled_rps_in"][service],
              forecast["forecasts"][h]["cpu_cores"][service]]
             for h in (30, 60)] for service in CONTROLLED
        ], dtype=np.float64)
        rows[offset] = {"history_end_sec": offset, "values": values.tolist()}
    return {
        "checkpoint_sha256": serving.checkpoint_sha256, "trace_id": trace_id,
        "factual_execution_id": execution_id, "episode_origin_epoch": episode_origin_epoch,
        "service_order": list(CONTROLLED), "horizons_sec": [30, 60],
        "target_order": ["sampled_rps_in", "cpu_cores"], "rows": rows,
        "interpretation": "factual reference policy, not action-conditioned forecasting",
    }
