import pytest

from research.compare_control_response_models import (
    model_evaluation,
    summarize_request_population,
)


def request(start, latency, *, status="200", error="", censored_at="", end=None):
    return {
        "t_start": str(start),
        "t_end": "" if end is None else str(end),
        "latency_ms": "" if latency is None else str(latency),
        "status": status,
        "error": error,
        "censored_at": censored_at,
    }


def test_start_cohort_includes_observed_errors_and_excludes_right_censored_latency():
    rows = [
        request(1, 120, end=50),
        request(2, 600, status="503", end=602),
        request(3, 900, error="ReadTimeout", end=903),
        request(4, 10000, censored_at="measurement_end"),
        request(30, 5, end=31),
    ]

    result = summarize_request_population(rows, 0, 30)

    assert result["status"] == "MISSING_TELEMETRY"
    assert result["operation_starts"] == 4
    assert result["observed_latencies"] == 3
    assert result["censored"] == 1
    assert result["p95_ms_nearest_rank"] == 900
    assert result["http_error_operations"] == 1
    assert result["transport_error_operations"] == 1
    assert result["timeout_operations"] == 1


def test_empty_start_cohort_is_no_traffic_not_missing_telemetry():
    assert summarize_request_population([], 0, 30)["status"] == "NO_TRAFFIC"
    result = summarize_request_population([request(1, None)], 0, 30)
    assert result["status"] == "MISSING_TELEMETRY"
    assert result["p95_ms_nearest_rank"] is None


def test_leave_one_execution_out_keeps_windows_from_held_out_run_out_of_fit():
    windows = []
    for run_id, latency in (("held-out", 100.0), ("training", 1000.0)):
        for rate in (1.0, 2.0):
            windows.append({
                "run_id": run_id,
                "population": {
                    "status": "COMPLETE",
                    "operation_starts": 30,
                    "p95_ms_nearest_rank": latency,
                },
                "operation_starts_per_sec": rate,
                "previous_operation_starts_per_sec": rate,
                "frontend_replicas_asof": 1.0,
                "frontend_metric_age_sec": 5.0,
                "frontend_cpu_cores_previous_window": 0.1,
                "frontend_cpu_previous_window_sample_count": 3,
            })

    result = model_evaluation(
        windows, windows, "run_id", leave_one_group_out=True
    )

    held_out_mae = result["load_only"]["per_group"]["held-out"]["mae_ms"]
    assert held_out_mae == pytest.approx(900.0, abs=1e-6)


def test_common_population_rejects_stale_or_incomplete_lagged_metrics():
    windows = [{
        "run_id": "run",
        "population": {
            "status": "COMPLETE",
            "operation_starts": 30,
            "p95_ms_nearest_rank": 100.0,
        },
        "operation_starts_per_sec": 1.0,
        "previous_operation_starts_per_sec": 1.0,
        "frontend_replicas_asof": 1.0,
        "frontend_metric_age_sec": 11.0,
        "frontend_cpu_cores_previous_window": 0.1,
        "frontend_cpu_previous_window_sample_count": 2,
    }]
    assert model_evaluation(windows, windows, "run")["load_only"]["per_group"] == {}
