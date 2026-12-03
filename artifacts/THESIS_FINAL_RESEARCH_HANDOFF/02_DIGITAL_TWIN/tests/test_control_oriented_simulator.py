import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
sys.path.insert(0, str(ROOT / "research"))

from control_oriented_simulator import (  # noqa: E402
    SERVICES,
    ContractError,
    ControlOrientedSimulator,
    ServiceSpec,
    replay_factual,
)
from run_control_simulator import run  # noqa: E402


def specs():
    return {
        service: ServiceSpec(
            cpu_request_cores=(
                0.07 if service == "redis-cart"
                else 0.1 if service == "emailservice"
                else 0.15
            ),
            cpu_limit_cores=(
                0.125 if service == "redis-cart"
                else 1.0 if service in {"emailservice", "recommendationservice"}
                else 0.5
            ),
        )
        for service in SERVICES
    }


def startup():
    return {
        "frontend": {
            "observed_upper_bound_sec": 25.0,
            "observation_count": 8,
            "execution_count": 4,
            "evidence_role": "D1_TRAIN",
        },
        "currencyservice": {
            "observed_upper_bound_sec": 25.0,
            "observation_count": 8,
            "execution_count": 4,
            "evidence_role": "D1_TRAIN",
        },
        "cartservice": {
            "observed_upper_bound_sec": 30.0,
            "observation_count": 2,
            "execution_count": 1,
            "evidence_role": "D1_TRAIN",
        },
    }


def initial_state():
    return {
        service: {
            "desired": 1,
            "ready": 1,
            "starting_remaining_sec": [],
            "terminating": 0,
        }
        for service in SERVICES
    }


def workload():
    return {
        "population_id": "test-vector-1",
        "rate_unit": "service_hop_request_starts_per_second",
        "source": "test fixture",
        "service_rates_rps": {service: 0.0 for service in SERVICES},
    }


def simulator(state=None, pod_budget=17):
    return ControlOrientedSimulator(
        service_specs=specs(),
        startup_support=startup(),
        initial_state=initial_state() if state is None else state,
        pod_budget=pod_budget,
    )


def test_baseline_counts_all_eleven_pods_and_distinguishes_cpu_requests_limits():
    result = simulator().resource_ledger()
    assert result["physical_pods_total"] == 11
    assert result["cpu_request_cores"] == pytest.approx(1.52)
    assert result["cpu_limit_cores"] == pytest.approx(6.125)
    assert result["cpu_consumption"]["status"] == "UNSUPPORTED_COUNTERFACTUAL"
    assert result["cpu_consumption"]["value_cores"] is None


def test_initial_terminating_pods_are_counted_but_not_simulated_as_draining():
    state = initial_state()
    state["frontend"]["terminating"] = 1
    sim = simulator(state)
    before = sim.resource_ledger()
    result = sim.step(workload=workload(), elapsed_sec=30)
    assert before["physical_pods_total"] == 12
    assert result["resources_after_elapsed"]["physical_pods_total"] == 12
    assert result["state"]["frontend"]["terminating"] == 1


def test_startup_pods_consume_physical_and_cpu_budget_before_ready():
    sim = simulator()
    result = sim.step(
        workload=workload(),
        elapsed_sec=10,
        action={"frontend": 1},
    )
    assert result["action_result"]["status"] == "APPLIED"
    assert result["state"]["frontend"]["desired"] == 2
    assert result["state"]["frontend"]["ready"] == 1
    assert result["state"]["frontend"]["starting"] == 1
    assert result["resources_after_action"]["physical_pods_total"] == 12
    assert result["resources_after_action"]["ready_pods_total"] == 11
    assert result["resources_after_action"]["cpu_request_cores"] == pytest.approx(1.67)
    assert result["resources_after_action"]["cpu_limit_cores"] == pytest.approx(6.625)
    assert result["performance"]["status"] == "UNSUPPORTED"


def test_opt_in_cooldown_and_atomic_reward_action_counts():
    sim = ControlOrientedSimulator(
        service_specs=specs(), startup_support=startup(), initial_state=initial_state(),
        cooldown_ticks=6,
    )
    first = sim.step(workload=workload(), elapsed_sec=10, action={"frontend": 1})
    assert first["action_result"]["changes"] == 1
    assert first["action_result"]["blocked"] == 0
    assert first["action_history"]["cooldown_ticks"]["frontend"] == 5
    blocked = sim.step(
        workload=workload(), elapsed_sec=10,
        action={"frontend": -1, "currencyservice": 1},
    )
    assert blocked["action_result"]["blocked"] == 2
    assert blocked["action_result"]["changes"] == 0
    assert blocked["action_result"]["reversals"] == 0
    assert blocked["action_history"]["last_applied_delta"]["frontend"] == 1
    assert blocked["state"]["currencyservice"]["desired"] == 1
    sim.step(workload=workload(), elapsed_sec=40)
    result = sim.step(workload=workload(), elapsed_sec=10, action={"frontend": -1})
    assert result["action_history"]["cooldown_ticks"]["frontend"] == 0
    assert result["action_result"]["blocked"] == 1
    assert result["action_result"]["reversals"] == 0
    assert "draining" in result["action_result"]["reason"]


def test_ready_transition_marks_observed_startup_bound_as_a_simulation_assumption():
    sim = simulator()
    sim.step(workload=workload(), elapsed_sec=10, action={"frontend": 1})
    sim.step(workload=workload(), elapsed_sec=10)
    result = sim.step(workload=workload(), elapsed_sec=10)
    assert result["state"]["frontend"]["ready"] == 2
    assert result["state"]["frontend"]["starting"] == 0
    assert result["lifecycle_events"][0]["kind"] == "SIMULATED_READY_AT_OBSERVED_BOUND"
    assert result["lifecycle_events"][0]["observation_resolution_sec"] == 10
    assert "not a readiness guarantee" in result["lifecycle_events"][0]["timing_assumption"]


def test_initial_controlled_replicas_cannot_exceed_configured_maximum():
    state = initial_state()
    state["frontend"]["desired"] = 4
    state["frontend"]["ready"] = 4
    with pytest.raises(ContractError, match="max_controlled_replicas"):
        simulator(state)


def test_supported_joint_scaleup_is_atomic_and_budgeted():
    sim = simulator()
    result = sim.step(
        workload=workload(),
        elapsed_sec=10,
        action={"frontend": 1, "currencyservice": 1},
    )
    assert result["action_result"]["status"] == "APPLIED"
    assert result["resources_after_action"]["physical_pods_total"] == 13
    assert result["state"]["frontend"]["starting"] == 1
    assert result["state"]["currencyservice"]["starting"] == 1


def test_sparse_startup_evidence_blocks_replica_action_without_partial_changes():
    sim = simulator()
    before = sim.resource_ledger()
    result = sim.step(
        workload=workload(),
        elapsed_sec=10,
        action={"frontend": 1, "cartservice": 1},
    )
    assert result["action_result"]["status"] == "BLOCKED"
    assert result["action_result"]["blocked_services"] == ["cartservice"]
    assert result["state"]["frontend"]["desired"] == 1
    assert result["resources_after_action"] == before


def test_downscale_is_blocked_and_terminating_pods_remain_in_physical_budget():
    state = initial_state()
    state["frontend"] = {
        "desired": 1,
        "ready": 1,
        "starting_remaining_sec": [],
        "terminating": 1,
    }
    sim = simulator(state)
    result = sim.step(
        workload=workload(),
        elapsed_sec=10,
        action={"frontend": -1},
    )
    assert result["action_result"]["status"] == "BLOCKED"
    assert result["state"]["frontend"]["physical"] == 2
    assert result["resources_after_elapsed"]["physical_pods_total"] == 12
    assert result["state"]["frontend"]["terminating"] == 1


def test_physical_budget_includes_starting_and_terminating_pods():
    state = initial_state()
    state["cartservice"]["desired"] = 3
    state["cartservice"]["ready"] = 3
    state["currencyservice"]["desired"] = 3
    state["currencyservice"]["ready"] = 3
    state["productcatalogservice"]["desired"] = 2
    state["productcatalogservice"]["ready"] = 2
    state["frontend"]["terminating"] = 1
    sim = simulator(state)
    assert sim.resource_ledger()["physical_pods_total"] == 17
    result = sim.step(
        workload=workload(),
        elapsed_sec=10,
        action={"frontend": 1},
    )
    assert result["action_result"]["reason"] == "physical Pod budget exceeded during startup"
    assert result["resources_after_action"]["physical_pods_total"] == 17


def test_workload_units_are_preserved_and_missing_service_rates_fail_closed():
    sim = simulator()
    native = workload()
    native["rate_unit"] = "sampled_server_spans_per_second"
    result = sim.step(workload=native, elapsed_sec=10)
    assert result["workload"]["rate_unit"] == "sampled_server_spans_per_second"
    assert result["forecast"] is None
    invalid = workload()
    invalid["service_rates_rps"].pop("frontend")
    with pytest.raises(ContractError):
        sim.step(workload=invalid, elapsed_sec=10)
    invalid = workload()
    invalid["rate_unit"] = "client_top_level_operations_per_second"
    with pytest.raises(ContractError):
        sim.step(workload=invalid, elapsed_sec=10)


def test_historical_replay_is_not_an_action_conditioned_outcome():
    replay = replay_factual({
        "record_id": "D1-TRAIN-run/window",
        "observations": {"client_p95_ms": 700.0, "cpu_cores": 0.4},
    })
    assert replay["mode"] == "FACTUAL_REPLAY_ONLY"
    assert replay["counterfactual_action_applied"] is False
    with pytest.raises(ContractError):
        replay_factual({
            "record_id": "historical",
            "observations": {},
            "action": {"frontend": 1},
        })


def test_cli_runner_executes_the_offline_fixture_without_predicting_performance():
    config = json.loads(
        (ROOT / "research" / "control_simulator_defaults_v1.json").read_text(
            encoding="utf-8"
        )
    )
    input_payload = json.loads(
        (ROOT / "research" / "control_simulator_smoke_input.json").read_text(
            encoding="utf-8"
        )
    )
    result = run(config, input_payload)
    assert result["step_count"] == 7
    assert result["final_resource_ledger"]["physical_pods_total"] == 14
    assert result["performance_status"] == "UNSUPPORTED"
    assert result["steps"][-1]["action_result"]["status"] == "BLOCKED"
