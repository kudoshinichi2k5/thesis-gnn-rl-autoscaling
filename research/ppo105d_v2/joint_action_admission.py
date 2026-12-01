"""Auditable proposal -> admitted action projection for ten-way PPO actions."""
from __future__ import annotations

from typing import Mapping, Sequence


class ActionAdmissionError(ValueError):
    pass


def admit_joint_action(
    proposed: Sequence[int],
    services: Sequence[str],
    current_replicas: Mapping[str, int],
    cpu_request_cores: Mapping[str, float],
    *,
    capacity_profile: Mapping[str, object] | None = None,
) -> dict:
    """Apply one atomic, deterministic capacity admission decision.

    ``capacity_profile`` is an experiment input. No cluster-specific ceiling is
    embedded here. A rejected component is projected to HOLD and the decision
    is logged with the exact reason.
    """
    names = tuple(services)
    if len(names) != 10 or len(set(names)) != 10 or len(proposed) != 10:
        raise ActionAdmissionError("joint action must contain exactly ten services/components")
    if set(current_replicas) != set(names) or set(cpu_request_cores) != set(names):
        raise ActionAdmissionError("replica and CPU request maps must cover the ten controlled services")
    if any(type(x) is not int or x not in (-1, 0, 1) for x in proposed):
        raise ActionAdmissionError("action deltas must be -1, 0, or 1")
    profile = dict(capacity_profile or {})
    max_replicas = profile.get("max_replicas")
    budget = profile.get("cpu_request_budget_cores")
    if max_replicas is not None and (not isinstance(max_replicas, Mapping) or set(max_replicas) != set(names)):
        raise ActionAdmissionError("max_replicas profile must cover all controlled services")
    if budget is not None and (not isinstance(budget, (int, float)) or float(budget) <= 0):
        raise ActionAdmissionError("cpu_request_budget_cores must be positive when supplied")
    desired = {s: int(current_replicas[s]) for s in names}
    for s in names:
        if type(desired[s]) is not int or desired[s] < 1:
            raise ActionAdmissionError(f"invalid current replica count for {s}")
    current_cost = sum(desired[s] * float(cpu_request_cores[s]) for s in names)
    if budget is not None and current_cost > float(budget) + 1e-9:
        raise ActionAdmissionError("current state already exceeds capacity profile")
    action_by_service = {service: int(proposed[i]) for i, service in enumerate(names)}
    applied_by_service = dict(action_by_service)
    decisions = []
    # Admission order is canonical service-name order, not caller/list order.
    # This makes a joint proposal reproducible when a worker serializes the
    # same action vector using a different dictionary/list order.
    for service in sorted(names):
        delta = action_by_service[service]
        candidate = desired[service] + delta
        reason = "accepted"
        if candidate < 1:
            applied_by_service[service] = 0
            reason = "min_replicas"
        elif max_replicas is not None and candidate > int(max_replicas[service]):
            applied_by_service[service] = 0
            reason = "max_replicas_profile"
        else:
            proposed_cost = current_cost + float(applied_by_service[service]) * float(cpu_request_cores[service])
            if budget is not None and proposed_cost > float(budget) + 1e-9:
                applied_by_service[service] = 0
                reason = "aggregate_cpu_budget"
            else:
                desired[service] = candidate
                current_cost = proposed_cost
        decisions.append({"service": service, "proposed_delta": delta,
                          "admitted_delta": int(applied_by_service[service]), "reason": reason})
    applied = [applied_by_service[s] for s in names]
    return {"proposed_action": list(map(int, proposed)), "admitted_action": applied,
            "projected_replicas": {s: int(current_replicas[s]) + int(applied_by_service[s]) for s in names},
            "capacity_profile": profile, "decisions": decisions,
            "joint_capacity_rejected": any(d["reason"] == "aggregate_cpu_budget" for d in decisions)}

