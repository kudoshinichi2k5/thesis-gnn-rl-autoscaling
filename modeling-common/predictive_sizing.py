"""Non-RL predictive CPU sizing candidate for bounded shadow/offline use."""
from __future__ import annotations

import math


HPA_TARGET_UTILIZATION = 0.70
FORECAST_HORIZON_SEC = 60


def recommend_replicas(
    *,
    forecast_cpu_cores,
    cpu_request_cores,
    desired,
    ready,
    physical,
    pending,
    terminating,
    cooldown,
    controlled_services,
    cpu_population_mapping_verified=False,
    cpu_throttle_ratio=None,
    max_total_including_redis=17,
    target_utilization=HPA_TARGET_UTILIZATION,
    min_replicas=1,
    max_replicas=3,
    drain_supported_services=(),
):
    """Recommend at most one replica step from a +60 s aggregate CPU forecast.

    The forecast must represent total service CPU demand in cores over the same
    container population used by ``cpu_request_cores``. Recommendations require
    explicit population-mapping verification and available, zero-throttle evidence.
    This function never mutates a cluster.
    """
    services = tuple(controlled_services)
    if not services or len(set(services)) != len(services):
        raise ValueError("controlled_services must be non-empty and unique")
    maps = {
        "forecast_cpu_cores": forecast_cpu_cores,
        "cpu_request_cores": cpu_request_cores,
        "cooldown": cooldown,
    }
    if any(not isinstance(value, dict) for value in maps.values()):
        raise ValueError("forecast, request and cooldown inputs must be mappings")
    if any(set(value) != set(services) for value in maps.values()):
        raise ValueError("forecast, request and cooldown service keys must match")
    for label, value in (
        ("desired", desired),
        ("ready", ready),
        ("physical", physical),
        ("pending", pending),
        ("terminating", terminating),
    ):
        if not isinstance(value, dict) or set(value) != set(desired):
            raise ValueError("%s inventory keys must match desired" % label)
    if "redis-cart" not in desired:
        raise ValueError("inventory must include fixed redis-cart in the Pod budget")
    if (type(max_total_including_redis) is not int or max_total_including_redis < 1
            or type(min_replicas) is not int or type(max_replicas) is not int
            or min_replicas < 1 or max_replicas < min_replicas):
        raise ValueError("invalid replica or physical-Pod bounds")
    target = float(target_utilization)
    if not math.isfinite(target) or not 0 < target <= 1:
        raise ValueError("target_utilization must be finite and in (0,1]")

    for service in desired:
        counts = (desired[service], ready[service], physical[service],
                  pending[service], terminating[service])
        if any(type(value) is not int or value < 0 for value in counts):
            raise ValueError("replica inventory must contain non-negative integers")
    if any(pending.values()) or any(terminating.values()) or any(
        desired[name] != ready[name] or ready[name] != physical[name] for name in desired
    ):
        return {
            "mode": "SHADOW",
            "action": "HOLD",
            "reason": "TRANSITION_IN_PROGRESS",
            "mutates_cluster": False,
        }

    if set(services) - set(desired):
        raise ValueError("controlled services are missing from the inventory")
    if cpu_population_mapping_verified is not True:
        return {
            "mode": "SHADOW",
            "action": "HOLD",
            "reason": "CPU_POPULATION_MAPPING_UNVERIFIED",
            "mutates_cluster": False,
        }
    if not isinstance(cpu_throttle_ratio, dict) or set(cpu_throttle_ratio) != set(services):
        return {
            "mode": "SHADOW",
            "action": "HOLD",
            "reason": "CPU_THROTTLE_EVIDENCE_UNAVAILABLE",
            "mutates_cluster": False,
        }
    for service, value in cpu_throttle_ratio.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("invalid CPU throttle ratio for %s" % service)
        ratio = float(value)
        if not math.isfinite(ratio) or not 0 <= ratio <= 1:
            raise ValueError("invalid CPU throttle ratio for %s" % service)
        if ratio > 0:
            return {
                "mode": "SHADOW",
                "action": "HOLD",
                "reason": "CPU_THROTTLING_OBSERVED",
                "service": service,
                "mutates_cluster": False,
            }

    targets, estimates = {}, {}
    drain_supported = set(drain_supported_services)
    for service in services:
        current = desired[service]
        request = float(cpu_request_cores[service])
        forecast = float(forecast_cpu_cores[service])
        wait = cooldown[service]
        if (type(current) is not int or not min_replicas <= current <= max_replicas
                or not math.isfinite(request) or request <= 0
                or not math.isfinite(forecast) or forecast < 0
                or type(wait) is not int or wait < 0):
            raise ValueError("invalid sizing input for %s" % service)
        estimate = max(
            min_replicas,
            min(max_replicas, int(math.ceil(forecast / (target * request)))),
        )
        estimates[service] = estimate
        proposed = current
        if wait == 0 and estimate > current:
            proposed = current + 1
        elif wait == 0 and estimate < current and service in drain_supported:
            proposed = current - 1
        targets[service] = proposed

    proposed_desired = dict(desired, **targets)
    startup_count = sum(max(0, targets[name] - desired[name]) for name in services)
    projected_physical = sum(physical.values()) + startup_count
    if (sum(proposed_desired.values()) > max_total_including_redis
            or projected_physical > max_total_including_redis):
        return {
            "mode": "SHADOW",
            "action": "HOLD",
            "reason": "PHYSICAL_BUDGET",
            "target_replicas": estimates,
            "mutates_cluster": False,
        }

    deltas = {name: targets[name] - desired[name] for name in services}
    changed = any(deltas.values())
    return {
        "mode": "SHADOW",
        "action": "RECOMMEND" if changed else "HOLD",
        "reason": "FORECAST_CPU_TARGET" if changed else "NO_REPLICA_CHANGE",
        "forecast_horizon_sec": FORECAST_HORIZON_SEC,
        "target_utilization": target,
        "target_replicas": estimates,
        "proposed_replicas": targets,
        "action_delta": deltas,
        "projected_physical_pods_including_redis": projected_physical,
        "cpu_population_mapping_verified": True,
        "mutates_cluster": False,
    }
