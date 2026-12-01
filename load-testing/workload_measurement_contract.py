"""Shared, pure measurement semantics for the native Q driver and remote status.

Lag is nonnegative dispatch_monotonic minus scheduled_monotonic, in ms. The
rolling window is selected by dispatch epoch. Percentiles use sorted values
at floor(q * (n - 1)), matching the native abort rule. The cumulative maximum
is a separate registered controller guard, not a rolling percentile.
"""
from __future__ import annotations

import math


def dispatch_lag_ms(dispatch_monotonic, origin_monotonic, event_offset_seconds):
    lag = (float(dispatch_monotonic) - float(origin_monotonic) - float(event_offset_seconds)) * 1000
    if not math.isfinite(lag): raise ValueError("nonfinite dispatch lag")
    return max(0.0, lag)


def percentile_floor(values, q):
    if not values: return None
    if not 0 <= q <= 1: raise ValueError("invalid percentile")
    ordered = sorted(float(v) for v in values)
    if any(not math.isfinite(v) or v < 0 for v in ordered): raise ValueError("invalid lag")
    return ordered[int(q * (len(ordered) - 1))]


def lag_status(rows, observed_epoch, window_seconds=30, min_samples=20):
    """Summarize started session rows; retain the row causing cumulative max."""
    if window_seconds <= 0 or min_samples <= 0: raise ValueError("invalid lag window")
    valid = []
    for row in rows:
        if row.get("dropped") in (1, "1", True): continue
        if not row.get("lag_ms") or not row.get("dispatch_ts"): continue
        lag, stamp = float(row["lag_ms"]), float(row["dispatch_ts"])
        if not math.isfinite(lag) or lag < 0 or not math.isfinite(stamp):
            raise ValueError("invalid lag row")
        valid.append((lag, stamp, row))
    maximum = max(valid, key=lambda item: item[0]) if valid else None
    recent = [item[0] for item in valid if 0 <= observed_epoch - item[1] <= window_seconds]
    return {
        "lag_semantics": "dispatch_monotonic_minus_scheduled_monotonic_ms",
        "percentile_method": "sorted_floor_q_times_n_minus_1",
        "rolling_window_seconds": window_seconds,
        "rolling_min_samples": min_samples,
        "cumulative_count": len(valid),
        "cumulative_max_ms": maximum[0] if maximum else None,
        "cumulative_max_row": {key: maximum[2].get(key) for key in
                               ("session_id", "scheduled_ts", "dispatch_ts", "actual_start_ts",
                                "lag_ms", "worker_start_lag_ms")} if maximum else None,
        "rolling_count": len(recent),
        "rolling_p99_ms": percentile_floor(recent, .99) if len(recent) >= min_samples else None,
    }
