"""Read-only, scope-matched CPU sizing baselines and native HPA specifications."""
from __future__ import annotations

from predictive_sizing import HPA_TARGET_UTILIZATION, recommend_replicas


FIVE_SERVICES = (
    "frontend", "cartservice", "currencyservice", "productcatalogservice",
    "recommendationservice",
)
SCOPES = {
    "full-five-service": FIVE_SERVICES,
    "restricted-multi-service": FIVE_SERVICES,
    "frontend-only": ("frontend",),
}


def hpa_specifications(scope, namespace, *, target_utilization_pct=70,
                       downscale_stabilization_sec=300, min_replicas=1, max_replicas=3):
    """Generate native HPA objects only; these do not enforce a global Pod cap."""
    if scope not in SCOPES or not isinstance(namespace, str) or not namespace:
        raise ValueError("invalid scope or namespace")
    if (type(target_utilization_pct) is not int or target_utilization_pct <= 0
            or type(downscale_stabilization_sec) is not int or downscale_stabilization_sec < 0
            or type(min_replicas) is not int or type(max_replicas) is not int
            or min_replicas < 1 or max_replicas < min_replicas):
        raise ValueError("invalid HPA configuration")
    objects = []
    for service in SCOPES[scope]:
        objects.append({
            "apiVersion": "autoscaling/v2",
            "kind": "HorizontalPodAutoscaler",
            "metadata": {"name": service, "namespace": namespace},
            "spec": {
                "scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": service},
                "minReplicas": min_replicas,
                "maxReplicas": max_replicas,
                "metrics": [{"type": "ContainerResource", "containerResource": {
                    "name": "cpu", "container": "server",
                    "target": {"type": "Utilization", "averageUtilization": target_utilization_pct},
                }}],
                "behavior": {"scaleDown": {"stabilizationWindowSeconds": downscale_stabilization_sec}},
            },
        })
    return {
        "objects": objects, "scope": scope, "mutates_cluster": False,
        "global_physical_cap_enforced": False,
        "restricted_action_semantics_enforced": False,
        "status": "SPECIFICATION_ONLY_REQUIRES_SERVER_SIDE_GUARD_AND_LIVE_APPROVAL",
    }


def sizing_recommendation(*, variant, scope, cpu_cores, **inputs):
    """Compare current and forecast CPU with identical inventory and guard logic."""
    if variant not in ("reactive", "predictive") or scope not in SCOPES:
        raise ValueError("invalid baseline variant or scope")
    services = SCOPES[scope]
    if not isinstance(cpu_cores, dict) or set(cpu_cores) != set(services):
        raise ValueError("CPU inputs must exactly match the controlled scope")
    forbidden = {"controlled_services", "forecast_cpu_cores"} & set(inputs)
    if forbidden:
        raise ValueError("scope and CPU inputs must not be overridden")
    if scope != "restricted-multi-service":
        result = recommend_replicas(
            forecast_cpu_cores=cpu_cores, controlled_services=services, **inputs,
        )
    else:
        requests, cooldown, throttle = (inputs.get("cpu_request_cores"), inputs.get("cooldown"),
                                         inputs.get("cpu_throttle_ratio"))
        for label, mapping in (("cpu_request_cores", requests), ("cooldown", cooldown)):
            if not isinstance(mapping, dict) or set(mapping) != set(services):
                raise ValueError(f"{label} must exactly match the controlled scope")
        if not isinstance(throttle, dict) or set(throttle) != set(services):
            return {"mode": "SHADOW", "action": "HOLD",
                    "reason": "CPU_THROTTLE_EVIDENCE_UNAVAILABLE", "mutates_cluster": False}
        candidates = []
        gates = {"TRANSITION_IN_PROGRESS", "CPU_POPULATION_MAPPING_UNVERIFIED",
                 "CPU_THROTTLE_EVIDENCE_UNAVAILABLE", "CPU_THROTTLING_OBSERVED"}
        outcomes = []
        for service in services:
            per_service = dict(inputs)
            for key, mapping in (("cpu_request_cores", requests), ("cooldown", cooldown),
                                 ("cpu_throttle_ratio", throttle)):
                per_service[key] = {service: mapping[service]}
            result = recommend_replicas(
                forecast_cpu_cores={service: cpu_cores[service]},
                controlled_services=(service,), **per_service,
            )
            outcomes.append(result)
            if result["reason"] in gates:
                return dict(result, baseline_variant=variant, scope=scope)
            if result["action"] == "RECOMMEND":
                delta = result["action_delta"][service]
                target = float(inputs.get("target_utilization", HPA_TARGET_UTILIZATION))
                pressure = float(cpu_cores[service]) / (
                    float(requests[service]) * target * inputs["desired"][service])
                candidates.append((delta, pressure, service, result))
        if candidates:
            # Prioritize the most overloaded scale-up; then the least-loaded scale-down.
            chosen = sorted(candidates, key=lambda x: (-x[0], -x[1] if x[0] > 0 else x[1],
                                                        services.index(x[2])))[0]
            result = chosen[3]
        else:
            reason = "PHYSICAL_BUDGET" if any(r["reason"] == "PHYSICAL_BUDGET" for r in outcomes) else "NO_REPLICA_CHANGE"
            result = {"mode": "SHADOW", "action": "HOLD", "reason": reason, "mutates_cluster": False}
    result["baseline_variant"] = variant
    result["scope"] = scope
    result["cpu_observation"] = "current" if variant == "reactive" else "forecast_60s"
    result["mutates_cluster"] = False
    return result
