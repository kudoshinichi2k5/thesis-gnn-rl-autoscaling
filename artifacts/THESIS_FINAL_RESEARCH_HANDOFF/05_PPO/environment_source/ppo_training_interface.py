"""Fail-closed training interfaces shared by future reactive/predictive PPO runs."""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from twin_observation import build_policy_observation
from twin_reward import compute_twin_reward


ORIGINAL_CONTROLLED = (
    "frontend",
    "cartservice",
    "currencyservice",
    "productcatalogservice",
    "recommendationservice",
)
REDUCED_CONTROLLED = ("frontend",)


def prepare_observation(
    *,
    current,
    forecasts,
    edge_features,
    services,
    edges,
    edge_feature_names,
    predictive: bool,
):
    """Return the canonical 100-D shape, zeroing only unavailable forecast inputs."""
    forecasts_array = np.asarray(forecasts, dtype=np.float64)
    if not predictive:
        forecasts_array = np.zeros_like(forecasts_array)
    return build_policy_observation(
        current,
        forecasts_array,
        edge_features,
        services,
        edges,
        edge_feature_names,
    )


def allowed_actions(
    evidence: Mapping[str, Any],
    controlled_services: Sequence[str],
    state: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Return action eligibility for down/hold/up without inventing support."""
    allowed = np.zeros((len(controlled_services), 3), dtype=np.int8)
    allowed[:, 1] = 1
    if not isinstance(state, Mapping):
        return allowed
    replicas = state.get("replicas")
    total, budget = state.get("physical_total"), state.get("physical_budget")
    workload = state.get("workload_support_id")
    if (not isinstance(replicas, Mapping) or type(total) is not int
            or type(budget) is not int or total < 0 or budget < total
            or not isinstance(workload, str) or not workload):
        return allowed
    service_evidence = evidence.get("services", {})
    cooldown = state.get("cooldown_remaining_sec", {})
    if not isinstance(cooldown, Mapping):
        return allowed
    for index, service in enumerate(controlled_services):
        row = service_evidence.get(service, {})
        current = replicas.get(service)
        if type(current) is not int or current < 1:
            continue
        remaining = cooldown.get(service, 0)
        if (isinstance(remaining, bool) or not isinstance(remaining, (int, float))
                or not math.isfinite(remaining) or remaining < 0 or remaining > 0):
            continue
        for transition in row.get("supported_transitions", []):
            if not isinstance(transition, Mapping):
                continue
            target = transition.get("to")
            if (transition.get("from") != current or type(target) is not int
                    or transition.get("workload_support_id") != workload
                    or transition.get("response_identified") is not True):
                continue
            if target == current + 1 and total + 1 <= budget:
                allowed[index, 2] = 1
            if target == current - 1 and target >= 1 and transition.get("drain_safety_verified") is True:
                allowed[index, 0] = 1
    return allowed


def project_action(
    action: Sequence[int],
    evidence: Mapping[str, Any],
    controlled_services: Sequence[str],
    state: Mapping[str, Any] | None = None,
) -> np.ndarray:
    values = np.asarray(action)
    if not np.issubdtype(values.dtype, np.integer) or np.issubdtype(values.dtype, np.bool_):
        raise ValueError("action must contain integer encoded deltas")
    if values.shape != (len(controlled_services),) or not np.isin(values, (0, 1, 2)).all():
        raise ValueError("action must contain one encoded delta per controlled service")
    mask = allowed_actions(evidence, controlled_services, state)
    if not all(mask[index, value] == 1 for index, value in enumerate(values)):
        raise ValueError("action targets a state or direction without identified evidence")
    if np.any(values == 2) and state is not None and np.count_nonzero(values == 2) > state["physical_budget"] - state["physical_total"]:
        raise ValueError("simultaneous scale-ups exceed the physical Pod budget")
    return values.astype(np.int64)


def project_restricted_action(
    action: Sequence[int],
    evidence: Mapping[str, Any],
    controlled_services: Sequence[str],
    state: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """Allow hold or one supported service action; do not silently project."""
    values = project_action(action, evidence, controlled_services, state)
    if np.count_nonzero(values != 1) > 1:
        raise ValueError("restricted multi-service action permits only one scale per decision")
    return values


def training_eligibility(
    evidence: Mapping[str, Any],
    controlled_services: Sequence[str],
    state: Mapping[str, Any] | None = None,
    *,
    require_current_action: bool = True,
) -> dict[str, Any]:
    blocked = []
    services = evidence.get("services", {})
    for service in controlled_services:
        row = services.get(service, {})
        if not row.get("lifecycle_identified"):
            blocked.append({"service": service, "reason": "lifecycle_not_identified"})
        if not row.get("counterfactual_outcome_available"):
            blocked.append({
                "service": service,
                "reason": "action_conditioned_outcome_unavailable",
            })
    common = evidence.get("common", {})
    if common.get("measurement_contract_valid") is not True:
        blocked.append({"service": "*", "reason": "measurement_contract_invalid"})
    if common.get("sealed_test_opened") is not False:
        blocked.append({"service": "*", "reason": "sealed_test_opened_or_unknown"})
    if common.get("counterfactual_reward_identified") is not True:
        blocked.append({"service": "*", "reason": "counterfactual_reward_not_identified"})
    if common.get("independent_action_response_evidence") is not True:
        blocked.append({"service": "*", "reason": "independent_action_response_evidence_missing"})
    mask = allowed_actions(evidence, controlled_services, state)
    global_non_hold = any(
        isinstance(transition, Mapping)
        and type(transition.get("from")) is int
        and type(transition.get("to")) is int
        and transition["from"] >= 1 and transition["to"] >= 1
        and abs(transition["to"] - transition["from"]) == 1
        and isinstance(transition.get("workload_support_id"), str)
        and bool(transition["workload_support_id"])
        and transition.get("response_identified") is True
        and (transition["to"] > transition["from"] or transition.get("drain_safety_verified") is True)
        for service in controlled_services
        for transition in services.get(service, {}).get("supported_transitions", [])
    )
    if not global_non_hold or (require_current_action and not np.any(mask[:, (0, 2)])):
        blocked.append({"service": "*", "reason": "no_supported_non_hold_action"})
    return {
        "eligible": not blocked,
        "controlled_services": list(controlled_services),
        "blocked": blocked,
        "allowed_action_mask": mask.tolist(),
    }


def compute_reward_if_identified(evidence: Mapping[str, Any], **reward_inputs):
    if evidence.get("common", {}).get("counterfactual_reward_identified") is not True:
        raise RuntimeError("counterfactual p95/error reward is not identified")
    reward, terms = compute_twin_reward(**reward_inputs)
    if not math.isfinite(reward):
        raise RuntimeError("reward is not finite")
    return reward, terms
