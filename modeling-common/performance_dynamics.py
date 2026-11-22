"""Fail-closed interface for observational performance models."""
from __future__ import annotations

from copy import deepcopy
from math import isfinite
from typing import Any, Callable, Mapping, Protocol, Sequence

from control_oriented_simulator import ControlOrientedSimulator
from ppo_training_interface import project_restricted_action, training_eligibility


class PerformanceModel(Protocol):
    def support(self, context: Mapping[str, Any]) -> tuple[bool, str]: ...

    def predict(self, context: Mapping[str, Any]) -> Mapping[str, Any]: ...


def validate_prediction(prediction: Mapping[str, Any]) -> dict[str, Any]:
    """Keep distinct client latency, error and SLO outcomes with explicit intervals."""
    if not isinstance(prediction, Mapping):
        raise ValueError("performance prediction must be a mapping")
    result = {}
    for name in ("client_p95_ms", "client_error_fraction", "slo_violation_fraction"):
        interval = prediction.get(name)
        if interval is None and name in prediction:
            result[name] = None
            continue
        if not isinstance(interval, Mapping) or set(interval) != {"lower", "point", "upper"}:
            raise ValueError(f"{name} requires lower, point and upper estimates")
        values = [interval[key] for key in ("lower", "point", "upper")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
               for v in values):
            raise ValueError(f"{name} estimates must be finite")
        if not 0 <= values[0] <= values[1] <= values[2]:
            raise ValueError(f"{name} interval must be non-negative and ordered")
        if name != "client_p95_ms" and values[2] > 1:
            raise ValueError(f"{name} must be a fraction")
        result[name] = dict(interval)
    cpu = prediction.get("service_cpu_cores")
    if not isinstance(cpu, Mapping):
        raise ValueError("service CPU predictions must be a mapping")
    if any(not isinstance(service, str) or not service or isinstance(value, bool)
           or not isinstance(value, (int, float)) or not isfinite(value) or value < 0
           for service, value in cpu.items()):
        raise ValueError("service CPU predictions must be finite and non-negative")
    result["service_cpu_cores"] = dict(cpu)
    for key in ("measurement_population", "uncertainty", "support"):
        if key in prediction:
            result[key] = deepcopy(prediction[key])
    return result


def rollout(
    *,
    simulator: ControlOrientedSimulator,
    model: PerformanceModel | None,
    steps: Sequence[Mapping[str, Any]],
    initial_performance: Mapping[str, Any],
    evidence: Mapping[str, Any],
    controlled_services: Sequence[str],
    policy: Callable[[Mapping[str, Any]], Sequence[int]] | None = None,
) -> list[dict[str, Any]]:
    """Roll out supplied exogenous workload; never inject future observed telemetry.

    Explicit actions provide a conditional development rollout. A policy callback
    additionally requires independent action/reward evidence. The supplied simulator
    is copied, so a failed support or prediction check cannot mutate caller state.
    """
    if model is None:
        raise RuntimeError("no calibrated performance model is available")
    previous = validate_prediction(initial_performance)
    sim = deepcopy(simulator)
    results = []
    for index, step in enumerate(steps):
        if (not isinstance(step, Mapping) or
                not {"workload", "elapsed_sec", "action"}.issubset(step) or
                set(step) - {"workload", "elapsed_sec", "action", "action_timing"}):
            raise ValueError("each step requires only exogenous workload, duration and conditional action")
        workload = step["workload"]
        if not isinstance(workload, Mapping) or workload.get("source") != "registered_exogenous_rate_trace":
            raise ValueError("workload must be explicitly exogenous, not policy-dependent telemetry")
        structural_keys = {"population_id", "rate_unit", "source", "service_rates_rps"}
        if not structural_keys.issubset(workload) or set(workload) - (structural_keys | {"scenario", "designed_rate_asof"}):
            raise ValueError("workload contains unsupported or future telemetry fields")
        state = {
            "replicas": {name: sim.state[name].desired for name in controlled_services},
            "lifecycle": {
                name: {"desired": item.desired, "ready": item.ready,
                       "starting_remaining_sec": list(item.starting_remaining_sec),
                       "pending": len(item.starting_remaining_sec),
                       "terminating": item.terminating, "physical": item.physical}
                for name, item in sim.state.items()
            },
            "physical_total": sim.resource_ledger()["physical_pods_total"],
            "physical_budget": sim.pod_budget,
            "workload_support_id": workload.get("population_id"),
            "cooldown_remaining_sec": dict(sim.cooldown_remaining_sec),
        }
        if policy is not None:
            eligibility = training_eligibility(evidence, controlled_services, state, require_current_action=False)
            if not eligibility["eligible"]:
                raise RuntimeError("autonomous rollout lacks independent action/reward evidence")
            if getattr(model, "autonomous_training_eligible", None) is not True:
                raise RuntimeError("performance model is not authorized for autonomous rollout")
            if previous["client_p95_ms"] is None or previous["client_error_fraction"] is None:
                raise RuntimeError("autonomous rollout requires identified latency and error outcomes")
            if step["action"] is not None:
                raise ValueError("autonomous rollout cannot inject future factual actions")
            encoded = policy({"state": deepcopy(state), "performance": deepcopy(previous),
                              "workload": deepcopy(workload)})
        else:
            encoded = step["action"]
        if encoded is None:
            raise ValueError("conditional rollout requires an explicit action")
        action = project_restricted_action(encoded, evidence, controlled_services, state)
        requested = {service: int(value) - 1 for service, value in zip(controlled_services, action)}
        if any(requested.values()):
            timing = step.get("action_timing")
            if timing != {"source": "assumed_boundary_acceptance", "exposure": 1.0}:
                raise ValueError("structural rollout requires explicit assumed boundary acceptance")
        else:
            if "action_timing" in step:
                raise ValueError("hold must not supply action timing")
            timing = {"source": "no_action", "exposure": 0.0}
        context = {"state": deepcopy(state), "previous_performance": deepcopy(previous),
                   "workload": deepcopy(workload), "action": requested, "elapsed_sec": step["elapsed_sec"],
                   "action_exposure": timing["exposure"], "action_timing_source": timing["source"]}
        supported, reason = model.support(context)
        if supported is not True:
            raise RuntimeError(f"performance state/action unsupported at step {index}: {reason}")
        structure = sim.step(workload={key: workload[key] for key in structural_keys},
                             elapsed_sec=step["elapsed_sec"], action=requested)
        if structure["action_result"]["status"] == "BLOCKED":
            raise RuntimeError(f"structural action blocked: {structure['action_result']['reason']}")
        context["structural_transition"] = structure
        previous = validate_prediction(model.predict(context))
        if policy is not None and (previous["client_p95_ms"] is None or previous["client_error_fraction"] is None):
            raise RuntimeError("autonomous rollout requires identified latency and error outcomes")
        results.append({"structural": structure, "performance": deepcopy(previous),
                        "mode": "AUTONOMOUS_DEVELOPMENT" if policy else "CONDITIONAL_DEVELOPMENT"})
    return results
