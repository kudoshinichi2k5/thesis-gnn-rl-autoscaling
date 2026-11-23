from research.reconstruct_transition_inflight_evidence import (
    interval_comparison,
    interval_counts,
    nearest_rank,
    operation_mean_concurrency,
    spearman,
)


def test_interval_counts_use_half_open_request_lifetimes():
    assert interval_counts([(1.0, 3.0), (2.0, 4.0)], [1.0, 2.0, 3.0, 4.0]) == [
        1, 2, 1, 0
    ]


def test_driver_comparison_handles_unsorted_samples():
    rows = [
        {"timestamp": "3", "requests_in_flight": "0"},
        {"timestamp": "2", "requests_in_flight": "1"},
    ]
    result = interval_comparison([(1.0, 3.0)], rows, "requests_in_flight")
    assert result["mae_operations"] == 0.0
    assert result["exact_match_fraction"] == 1.0


def test_operation_mean_concurrency_accounts_for_partial_window_overlap():
    operations = [
        {"start": 0.0, "end": 10.0},
        {"start": 5.0, "end": 15.0},
    ]
    assert operation_mean_concurrency(operations, 0.0, 20.0) == 1.0
    assert operation_mean_concurrency(operations, 5.0, 10.0) == 2.0


def test_client_latency_percentile_and_rank_association():
    assert nearest_rank([100.0, 200.0, 300.0, 400.0, 500.0]) == 500.0
    assert spearman([1.0, 2.0, 3.0], [10.0, 20.0, 30.0]) == 1.0
