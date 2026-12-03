"""Reward calculation for the offline Digital Twin PPO environment."""
from __future__ import annotations

import math


def compute_twin_reward(
    *,
    frontend_p95_ms,
    frontend_error_rate,
    ready_replicas,
    action_result,
    anomaly_score,
    slo_ms,
    reward_sla,
    reward_error,
    reward_pods,
    reward_scale,
    reward_reversal,
    reward_blocked,
    total_replicas,
    max_total_app_pods,
    saturation_limit_pct,
    lambda_uncertainty,
    lof_anomaly_threshold,
):
    """Return the existing Twin reward and its auditable component penalties."""
    p95_values = tuple(float(value) for value in frontend_p95_ms)
    error_values = tuple(float(value) for value in frontend_error_rate)
    ready_values = tuple(float(value) for value in ready_replicas)
    if not p95_values or len(p95_values) != len(error_values) or len(p95_values) != len(ready_values):
        raise ValueError("reward observations must be non-empty and aligned")
    values = (
        *p95_values, *error_values, *ready_values, float(anomaly_score),
        float(slo_ms), float(reward_sla), float(reward_error), float(reward_pods),
        float(reward_scale), float(reward_reversal), float(reward_blocked),
        float(total_replicas), float(max_total_app_pods),
        float(saturation_limit_pct), float(lambda_uncertainty),
        float(lof_anomaly_threshold),
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("reward inputs must be finite")
    if (slo_ms <= 0 or max_total_app_pods <= 0 or total_replicas < 0
            or not 0 <= saturation_limit_pct <= 1):
        raise ValueError("invalid reward scale or replica budget")
    if not isinstance(action_result, dict):
        raise ValueError("action_result must be a mapping")
    for key in ("changes", "reversals", "blocked"):
        if type(action_result.get(key)) is not int or action_result[key] < 0:
            raise ValueError("action_result.%s must be a non-negative integer" % key)
    if any(error < 0 or error > 1 for error in error_values) or any(
        count < 0 for count in ready_values
    ):
        raise ValueError("error rates and READY counts are out of range")

    cost = sum(
        reward_sla * max(0.0, p95 / slo_ms - 1.0) ** 2
        + reward_error * error
        + reward_pods * ready
        for p95, error, ready in zip(p95_values, error_values, ready_values)
    )
    cost += (
        reward_scale * action_result["changes"]
        + reward_reversal * action_result["reversals"]
        + reward_blocked * action_result["blocked"]
    )
    saturation_limit = max_total_app_pods * saturation_limit_pct
    thrashing_penalty = (
        min(5.0, 0.05 * (total_replicas - saturation_limit) ** 2)
        if total_replicas > saturation_limit else 0.0
    )
    epistemic_penalty = (
        lambda_uncertainty * abs(anomaly_score - lof_anomaly_threshold)
        if anomaly_score < lof_anomaly_threshold else 0.0
    )
    cost += thrashing_penalty
    return -cost - epistemic_penalty, {
        "thrashing_penalty": float(thrashing_penalty),
        "epistemic_penalty": float(epistemic_penalty),
        "cost": float(cost),
    }
