import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).parents[2] / "modeling-common"))

from twin_dynamics_contract import (  # noqa: E402
    queue_step,
    validate_physical_joint_transition,
)


def test_overload_preserves_congestion_when_completed_is_capacity_capped():
    result = queue_step([120.0], [0.0], [80.0], 10.0)
    assert result["completed_rps"] == (80.0,)
    assert result["backlog_next"] == (400.0,)
    assert result["congestion_ratio"] == (0.5,)
    assert result["queue_pressure"] == (0.5,)
    assert result["mass_balance_residual"] == (0.0,)


def test_onoff_recovery_drains_backlog_without_inventing_latency():
    overloaded = queue_step([120.0], [0.0], [80.0], 10.0)
    recovery = queue_step(
        [0.0], overloaded["backlog_next"], [80.0], 10.0
    )
    assert recovery["completed_rps"] == (40.0,)
    assert recovery["backlog_next"] == (0.0,)
    assert recovery["congestion_ratio"] == (0.0,)
    assert "latency" not in recovery
    assert "error" not in recovery


def test_unsupported_downscale_rejected_before_transient_budget_check():
    result = validate_physical_joint_transition(
        current_physical_pods=17,
        startup_count=1,
        downscale_services=["recommendationservice"],
        drain_supported_services=[],
        pod_budget=17,
    )
    assert result["allowed"] is False
    assert result["reason"] == "downscale_draining_unsupported"


def test_supported_swap_still_respects_transient_physical_pods():
    result = validate_physical_joint_transition(
        current_physical_pods=17,
        startup_count=1,
        downscale_services=["recommendationservice"],
        drain_supported_services=["recommendationservice"],
        pod_budget=17,
    )
    assert result["allowed"] is False
    assert result["reason"] == "transient_physical_budget_exceeded"
    assert result["transient_physical_pods"] == 18


def test_scaleup_allowed_only_when_physical_headroom_exists():
    result = validate_physical_joint_transition(
        current_physical_pods=16,
        startup_count=1,
        downscale_services=[],
        drain_supported_services=[],
        pod_budget=17,
    )
    assert result["allowed"] is True
    assert result["transient_physical_pods"] == 17


@pytest.mark.parametrize(
    "offered,backlog,capacity,tick",
    [([-1], [0], [1], 10), ([1], [0], [0], 10), ([1], [0, 1], [1], 10), ([1], [0], [1], 0)],
)
def test_queue_contract_fails_closed(offered, backlog, capacity, tick):
    with pytest.raises(ValueError):
        queue_step(offered, backlog, capacity, tick)

