"""TRAIN-only held-out diagnostics for observed throughput support.

This module deliberately does not call the q99 statistic a physical capacity.
It has no dependency on the Digital Twin gates and must not authorize PPO.
"""
from __future__ import annotations

from math import floor, isfinite


NOT_IDENTIFIABLE = "NOT_IDENTIFIABLE"
OBSERVED_SUPPORT_ONLY = "OBSERVED_SUPPORT_ONLY"


def _linear_quantile(values, probability):
    ordered = sorted(float(value) for value in values)
    if not ordered:
        raise ValueError("quantile requires at least one observation")
    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be in [0, 1]")
    position = (len(ordered) - 1) * probability
    lower = floor(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def leave_one_execution_out_support(
    records,
    *,
    execution_key="run",
    value_key="per_replica",
    quantile=0.99,
    min_executions=3,
    min_observations_per_execution=5,
):
    """Evaluate an observed-support quantile on held-out TRAIN executions.

    The result is descriptive held-out evidence, never a capacity PASS.  At
    least ``min_executions`` independent execution identifiers are required.
    Invalid/non-positive values are excluded explicitly and reported.
    """
    by_execution = {}
    excluded = 0
    for record in records:
        execution = record.get(execution_key)
        value = record.get(value_key)
        try:
            value = float(value)
        except (TypeError, ValueError):
            excluded += 1
            continue
        if execution in (None, "") or not isfinite(value) or value <= 0.0:
            excluded += 1
            continue
        by_execution.setdefault(str(execution), []).append(value)

    eligible = {
        execution: values
        for execution, values in by_execution.items()
        if len(values) >= min_observations_per_execution
    }
    if len(eligible) < min_executions:
        return {
            "status": NOT_IDENTIFIABLE,
            "reason": "insufficient independent TRAIN executions",
            "execution_count": len(eligible),
            "required_execution_count": min_executions,
            "excluded_observation_count": excluded,
            "folds": [],
        }

    folds = []
    for held_out in sorted(eligible):
        fit_values = [
            value
            for execution, values in eligible.items()
            if execution != held_out
            for value in values
        ]
        held_out_values = eligible[held_out]
        support = _linear_quantile(fit_values, quantile)
        exceedances = sum(value > support for value in held_out_values)
        folds.append({
            "held_out_execution": held_out,
            "fit_execution_count": len(eligible) - 1,
            "fit_observation_count": len(fit_values),
            "held_out_observation_count": len(held_out_values),
            "fit_q99_per_replica": support,
            "held_out_q99_per_replica": _linear_quantile(
                held_out_values, quantile
            ),
            "held_out_max_per_replica": max(held_out_values),
            "held_out_exceedance_fraction": exceedances / len(held_out_values),
        })

    total_held_out = sum(fold["held_out_observation_count"] for fold in folds)
    weighted_exceedance = sum(
        fold["held_out_exceedance_fraction"]
        * fold["held_out_observation_count"]
        for fold in folds
    ) / total_held_out
    return {
        "status": OBSERVED_SUPPORT_ONLY,
        "reason": "held-out q99 is descriptive support, not physical capacity",
        "execution_count": len(eligible),
        "required_execution_count": min_executions,
        "observation_count": total_held_out,
        "excluded_observation_count": excluded,
        "held_out_exceedance_fraction": weighted_exceedance,
        "folds": folds,
    }

