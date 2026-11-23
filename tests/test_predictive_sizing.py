import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "predictive_sizing", ROOT / "modeling-common" / "predictive_sizing.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


SERVICES = (
    "frontend",
    "cartservice",
    "currencyservice",
    "productcatalogservice",
    "recommendationservice",
)


def inventory(frontend=1, pending_frontend=0):
    desired = {name: 1 for name in SERVICES}
    desired["frontend"] = frontend
    desired["redis-cart"] = 1
    ready = dict(desired)
    physical = dict(desired)
    pending = {name: 0 for name in desired}
    terminating = dict(pending)
    pending["frontend"] = pending_frontend
    physical["frontend"] += pending_frontend
    return desired, ready, physical, pending, terminating


def recommend(desired, ready, physical, pending, terminating, forecasts, requests=None,
              cooldown=None, drain_supported=()):
    return MODULE.recommend_replicas(
        forecast_cpu_cores=forecasts,
        cpu_request_cores=requests or {name: 0.1 for name in SERVICES},
        cpu_population_mapping_verified=True,
        cpu_throttle_ratio={name: 0 for name in SERVICES},
        desired=desired,
        ready=ready,
        physical=physical,
        pending=pending,
        terminating=terminating,
        cooldown=cooldown or {name: 0 for name in SERVICES},
        controlled_services=SERVICES,
        drain_supported_services=drain_supported,
    )


def test_cpu_forecast_sizing_is_bounded_and_shadow_only():
    desired, ready, physical, pending, terminating = inventory()
    result = recommend(
        desired, ready, physical, pending, terminating,
        {"frontend": 0.08, **{name: 0.01 for name in SERVICES[1:]}},
    )
    assert result["action"] == "RECOMMEND"
    assert result["target_replicas"]["frontend"] == 2
    assert result["proposed_replicas"]["frontend"] == 2
    assert result["action_delta"]["frontend"] == 1
    assert result["projected_physical_pods_including_redis"] == 7
    assert result["mutates_cluster"] is False
    assert result["cpu_population_mapping_verified"] is True


def test_cpu_mapping_and_throttle_evidence_gate_recommendations():
    desired, ready, physical, pending, terminating = inventory()
    forecasts = {"frontend": 0.08, **{name: 0.01 for name in SERVICES[1:]}}
    inputs = {
        "forecast_cpu_cores": forecasts,
        "cpu_request_cores": {name: 0.1 for name in SERVICES},
        "desired": desired,
        "ready": ready,
        "physical": physical,
        "pending": pending,
        "terminating": terminating,
        "cooldown": {name: 0 for name in SERVICES},
        "controlled_services": SERVICES,
    }

    unverified = MODULE.recommend_replicas(**inputs)
    assert unverified["reason"] == "CPU_POPULATION_MAPPING_UNVERIFIED"

    verified = dict(inputs, cpu_population_mapping_verified=True)
    missing_throttle = MODULE.recommend_replicas(**verified)
    assert missing_throttle["reason"] == "CPU_THROTTLE_EVIDENCE_UNAVAILABLE"

    throttled = MODULE.recommend_replicas(
        **dict(
            verified,
            cpu_throttle_ratio={"frontend": 0.01, **{name: 0 for name in SERVICES[1:]}},
        )
    )
    assert throttled["reason"] == "CPU_THROTTLING_OBSERVED"
    assert throttled["service"] == "frontend"


def test_downscale_requires_explicit_drain_support_and_respects_cooldown():
    desired, ready, physical, pending, terminating = inventory(frontend=2)
    low_forecast = {"frontend": 0.01, **{name: 0.01 for name in SERVICES[1:]}}
    without_drain = recommend(
        desired, ready, physical, pending, terminating, low_forecast
    )
    assert without_drain["action"] == "HOLD"
    assert without_drain["proposed_replicas"]["frontend"] == 2

    with_drain = recommend(
        desired, ready, physical, pending, terminating, low_forecast,
        drain_supported=("frontend",),
        cooldown={name: 0 for name in SERVICES},
    )
    assert with_drain["proposed_replicas"]["frontend"] == 1
    in_cooldown = recommend(
        desired, ready, physical, pending, terminating, low_forecast,
        drain_supported=("frontend",),
        cooldown={"frontend": 1, **{name: 0 for name in SERVICES[1:]}},
    )
    assert in_cooldown["proposed_replicas"]["frontend"] == 2


def test_pending_transition_and_physical_budget_fail_closed():
    desired, ready, physical, pending, terminating = inventory(pending_frontend=1)
    result = recommend(
        desired, ready, physical, pending, terminating,
        {name: 0.2 for name in SERVICES},
    )
    assert result["reason"] == "TRANSITION_IN_PROGRESS"

    desired, ready, physical, pending, terminating = inventory()
    background = {
        "adservice": 3,
        "checkoutservice": 2,
        "shippingservice": 2,
        "emailservice": 2,
        "paymentservice": 2,
    }
    for service, replicas in background.items():
        desired[service] = replicas
        ready[service] = replicas
        physical[service] = replicas
        pending[service] = 0
        terminating[service] = 0
    result = recommend(
        desired, ready, physical, pending, terminating,
        {"frontend": 0.2, **{name: 0.01 for name in SERVICES[1:]}},
    )
    assert result["reason"] == "PHYSICAL_BUDGET"
    assert result["mutates_cluster"] is False


def test_nonfinite_or_mismatched_cpu_inputs_rejected():
    desired, ready, physical, pending, terminating = inventory()
    forecasts = {"frontend": 0.1, **{name: 0.01 for name in SERVICES[1:]}}
    with pytest.raises(ValueError, match="invalid sizing input"):
        recommend(
            desired, ready, physical, pending, terminating, forecasts,
            requests={"frontend": 0, **{name: 0.1 for name in SERVICES[1:]}},
        )
    with pytest.raises(ValueError, match="service keys"):
        recommend(
            desired, ready, physical, pending, terminating,
            {"frontend": 0.1},
        )
