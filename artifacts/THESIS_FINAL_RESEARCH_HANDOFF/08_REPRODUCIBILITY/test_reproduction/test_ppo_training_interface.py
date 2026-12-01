import sys
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

import ppo_training_interface as interface


def evidence():
    return {
        "common": {
            "measurement_contract_valid": True,
            "counterfactual_reward_identified": True,
            "sealed_test_opened": False,
            "independent_action_response_evidence": True,
        },
        "services": {
            "frontend": {
                "lifecycle_identified": True,
                "counterfactual_outcome_available": True,
                "up_response_identified": True,
                "down_response_identified": False,
                "drain_safety_verified": False,
                "supported_transitions": [{
                    "from": 1, "to": 2, "workload_support_id": "region-a",
                    "response_identified": True,
                }],
            }
        },
    }


def supported_state():
    return {"replicas": {"frontend": 1}, "workload_support_id": "region-a",
            "physical_total": 14, "physical_budget": 17}


def test_reduced_frontend_scope_is_eligible_only_for_hold_and_up():
    result = interface.training_eligibility(evidence(), interface.REDUCED_CONTROLLED, supported_state())
    assert result["eligible"] is True
    assert result["allowed_action_mask"] == [[0, 1, 1]]
    assert np.array_equal(
        interface.project_action([2], evidence(), interface.REDUCED_CONTROLLED, supported_state()),
        [2],
    )
    with pytest.raises(ValueError, match="without identified evidence"):
        interface.project_action([0], evidence(), interface.REDUCED_CONTROLLED, supported_state())


def test_original_scope_fails_closed_for_unidentified_services():
    result = interface.training_eligibility(evidence(), interface.ORIGINAL_CONTROLLED, supported_state())
    assert result["eligible"] is False
    assert {row["service"] for row in result["blocked"]} == {
        "cartservice", "currencyservice", "productcatalogservice",
        "recommendationservice",
    }


@pytest.mark.parametrize("change", ["unknown_sealed", "opened_sealed", "reward", "independent", "workload", "replicas", "budget", "missing_state"])
def test_training_rejects_missing_or_unsupported_evidence(change):
    item = evidence()
    state = supported_state()
    if change == "unknown_sealed":
        del item["common"]["sealed_test_opened"]
    elif change == "opened_sealed":
        item["common"]["sealed_test_opened"] = True
    elif change == "reward":
        item["common"]["counterfactual_reward_identified"] = False
    elif change == "independent":
        item["common"]["independent_action_response_evidence"] = False
    elif change == "workload":
        state["workload_support_id"] = "other"
    elif change == "replicas":
        state["replicas"]["frontend"] = 2
    elif change == "budget":
        state["physical_total"] = 17
    else:
        state = None
    assert not interface.training_eligibility(item, interface.REDUCED_CONTROLLED, state)["eligible"]


def test_fractional_action_is_not_silently_truncated():
    with pytest.raises(ValueError, match="integer"):
        interface.project_action([1.9], evidence(), interface.REDUCED_CONTROLLED, supported_state())


def test_reactive_and_predictive_differ_only_in_forecast_block():
    services = interface.ORIGINAL_CONTROLLED
    edges = (
        ("frontend", "cartservice"),
        ("frontend", "recommendationservice"),
    )
    names = ("call_rate", "call_ratio", "edge_latency_p95_ms")
    current = np.ones((5, 7))
    forecasts = np.arange(20, dtype=float).reshape(2, 5, 2)
    edge = np.ones((2, 3))
    reactive = interface.prepare_observation(
        current=current, forecasts=forecasts, edge_features=edge,
        services=services, edges=edges, edge_feature_names=names,
        predictive=False,
    )
    predictive = interface.prepare_observation(
        current=current, forecasts=forecasts, edge_features=edge,
        services=services, edges=edges, edge_feature_names=names,
        predictive=True,
    )
    assert np.array_equal(reactive[:35], predictive[:35])
    assert np.array_equal(reactive[55:], predictive[55:])
    assert not np.any(reactive[35:55])
    assert np.array_equal(
        predictive[35:55],
        forecasts.astype(np.float32).reshape(-1),
    )


def test_unidentified_counterfactual_reward_is_rejected():
    with pytest.raises(RuntimeError, match="not identified"):
        interface.compute_reward_if_identified(
            {"common": {"counterfactual_reward_identified": False}}
        )
