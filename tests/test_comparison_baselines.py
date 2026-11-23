import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeling-common"))
from comparison_baselines import FIVE_SERVICES, hpa_specifications, sizing_recommendation


def inputs():
    names = (*FIVE_SERVICES, "redis-cart")
    desired = dict.fromkeys(names, 1)
    zeros = dict.fromkeys(names, 0)
    return {
        "desired": desired, "ready": dict(desired), "physical": dict(desired),
        "pending": dict(zeros), "terminating": dict(zeros),
        "cpu_request_cores": dict.fromkeys(FIVE_SERVICES, 0.1),
        "cooldown": dict.fromkeys(FIVE_SERVICES, 0),
        "cpu_throttle_ratio": dict.fromkeys(FIVE_SERVICES, 0),
        "cpu_population_mapping_verified": True,
    }


def test_native_hpa_spec_never_claims_enforced_budget_or_single_action():
    result = hpa_specifications("restricted-multi-service", "online-boutique")
    assert len(result["objects"]) == 5
    assert result["global_physical_cap_enforced"] is False
    assert result["restricted_action_semantics_enforced"] is False
    metric = result["objects"][0]["spec"]["metrics"][0]["containerResource"]
    assert metric["container"] == "server"
    assert metric["target"]["averageUtilization"] == 70


def test_hpa_and_heuristics_can_share_frontend_replica_bounds():
    spec = hpa_specifications("frontend-only", "online-boutique", max_replicas=2)
    assert len(spec["objects"]) == 1
    assert spec["objects"][0]["spec"]["maxReplicas"] == 2
    kwargs = inputs()
    for key in ("cpu_request_cores", "cooldown", "cpu_throttle_ratio"):
        kwargs[key] = {"frontend": kwargs[key]["frontend"]}
    kwargs.update(max_replicas=2)
    kwargs["desired"]["frontend"] = kwargs["ready"]["frontend"] = kwargs["physical"]["frontend"] = 2
    for variant in ("reactive", "predictive"):
        result = sizing_recommendation(variant=variant, scope="frontend-only",
                                       cpu_cores={"frontend": 0.9}, **kwargs)
        assert result["action"] == "HOLD"
    with pytest.raises(ValueError):
        hpa_specifications("frontend-only", "online-boutique", max_replicas=0)


def test_reactive_and_predictive_share_scope_guards_and_restricted_action():
    kwargs = inputs()
    cpu = dict.fromkeys(FIVE_SERVICES, 0.01)
    cpu.update(frontend=0.15, cartservice=0.25)
    for variant in ("reactive", "predictive"):
        result = sizing_recommendation(variant=variant, scope="restricted-multi-service",
                                       cpu_cores=cpu, **kwargs)
        assert result["action_delta"] == {"cartservice": 1}
        assert result["mutates_cluster"] is False
    kwargs["cooldown"]["cartservice"] = 1
    result = sizing_recommendation(variant="reactive", scope="restricted-multi-service",
                                   cpu_cores=cpu, **kwargs)
    assert result["action_delta"] == {"frontend": 1}
    kwargs["cpu_throttle_ratio"]["cartservice"] = 0.1
    assert sizing_recommendation(variant="predictive", scope="restricted-multi-service",
                                  cpu_cores=cpu, **kwargs)["reason"] == "CPU_THROTTLING_OBSERVED"


def test_budget_drain_and_inputs_are_not_relaxed():
    kwargs = inputs()
    kwargs["max_total_including_redis"] = 6
    cpu = dict.fromkeys(FIVE_SERVICES, 1.0)
    assert sizing_recommendation(variant="reactive", scope="restricted-multi-service",
                                 cpu_cores=cpu, **kwargs)["reason"] == "PHYSICAL_BUDGET"
    kwargs["desired"]["frontend"] = 2
    kwargs["ready"]["frontend"] = 2
    kwargs["physical"]["frontend"] = 2
    kwargs["max_total_including_redis"] = 17
    cpu = dict.fromkeys(FIVE_SERVICES, 0.01)
    assert sizing_recommendation(variant="predictive", scope="restricted-multi-service",
                                 cpu_cores=cpu, **kwargs)["action"] == "HOLD"
    kwargs["drain_supported_services"] = ("frontend",)
    assert sizing_recommendation(variant="predictive", scope="restricted-multi-service",
                                 cpu_cores=cpu, **kwargs)["action_delta"] == {"frontend": -1}
    with pytest.raises(ValueError, match="controlled scope"):
        sizing_recommendation(variant="reactive", scope="restricted-multi-service",
                              cpu_cores={"frontend": 1.0}, **kwargs)
