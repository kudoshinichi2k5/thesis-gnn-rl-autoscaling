import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).parents[2] / "modeling-common"))

from capacity_support import (  # noqa: E402
    NOT_IDENTIFIABLE,
    OBSERVED_SUPPORT_ONLY,
    leave_one_execution_out_support,
)
from twin_measurement_contract import measurement_rate_view  # noqa: E402


def test_surrogate_observation_uses_completed_not_offered_rate():
    view = measurement_rate_view([100.0, 80.0], [40.0, 35.0])
    assert view["queue_offered_rps"] == (100.0, 80.0)
    assert view["window_p95_offered_rps"] == (100.0, 80.0)
    assert view["observation_completed_rps"] == (40.0, 35.0)
    assert view["latency_mdn_completed_rps"] == (40.0, 35.0)
    assert view["forecast_completed_rps"] == (40.0, 35.0)


def test_completed_can_exceed_current_offered_during_backlog_drainage():
    view = measurement_rate_view([0.0], [12.0])
    assert view["observation_completed_rps"] == (12.0,)


@pytest.mark.parametrize(
    "offered,completed",
    [([1.0], [1.0, 2.0]), ([-1.0], [0.0]), ([float("nan")], [0.0])],
)
def test_invalid_measurement_rate_view_fails_closed(offered, completed):
    with pytest.raises(ValueError):
        measurement_rate_view(offered, completed)


def test_leave_one_execution_out_never_reuses_held_out_execution():
    records = []
    for run, values in {
        "run-a": [1, 2, 3, 4, 5],
        "run-b": [10, 11, 12, 13, 14],
        "run-c": [20, 21, 22, 23, 24],
    }.items():
        records.extend({"run": run, "per_replica": value} for value in values)
    result = leave_one_execution_out_support(records)
    assert result["status"] == OBSERVED_SUPPORT_ONLY
    assert result["execution_count"] == 3
    assert {fold["held_out_execution"] for fold in result["folds"]} == {
        "run-a", "run-b", "run-c"
    }
    assert all(fold["fit_execution_count"] == 2 for fold in result["folds"])
    run_c = next(
        fold for fold in result["folds"]
        if fold["held_out_execution"] == "run-c"
    )
    assert run_c["fit_q99_per_replica"] < 20.0
    assert run_c["held_out_exceedance_fraction"] == 1.0


def test_capacity_is_not_identifiable_from_aggregate_or_too_few_runs():
    aggregate_without_execution_identity = [
        {"per_replica": value} for value in range(1, 101)
    ]
    result = leave_one_execution_out_support(
        aggregate_without_execution_identity
    )
    assert result["status"] == NOT_IDENTIFIABLE
    assert result["folds"] == []


def test_sparse_execution_is_not_counted_as_independent_support():
    records = [
        *({"run": "run-a", "per_replica": value} for value in range(1, 6)),
        *({"run": "run-b", "per_replica": value} for value in range(6, 11)),
        {"run": "run-c", "per_replica": 99.0},
    ]
    result = leave_one_execution_out_support(records)
    assert result["status"] == NOT_IDENTIFIABLE
    assert result["execution_count"] == 2

