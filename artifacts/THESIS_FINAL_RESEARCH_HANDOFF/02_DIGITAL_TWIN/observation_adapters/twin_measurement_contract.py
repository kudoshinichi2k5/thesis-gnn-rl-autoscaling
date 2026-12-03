"""Explicit rate views shared by Digital Twin calibration and rollout."""
from __future__ import annotations

from math import isfinite


def measurement_rate_view(offered_rps, completed_rps):
    """Return distinct queue and observation rate views.

    Latency, sampled-window and forecast-adapter features were trained from
    completed server observations (Horvitz-Thompson expanded where sampled).
    Queue conservation still consumes the designed/graph-propagated offered
    rate.  Backlog drainage means completed may legitimately exceed the current
    offered rate, so no invalid pointwise ordering is imposed.
    """
    offered = tuple(float(value) for value in offered_rps)
    completed = tuple(float(value) for value in completed_rps)
    if len(offered) != len(completed):
        raise ValueError("offered and completed service axes differ")
    if not offered:
        raise ValueError("rate view requires at least one service")
    if not all(isfinite(value) and value >= 0.0 for value in offered + completed):
        raise ValueError("rates must be finite and non-negative")
    return {
        "queue_offered_rps": offered,
        "window_p95_offered_rps": offered,
        "observation_completed_rps": completed,
        "latency_mdn_completed_rps": completed,
        "forecast_completed_rps": completed,
    }

