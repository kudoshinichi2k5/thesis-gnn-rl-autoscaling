import importlib.util
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "twin_observation_test", ROOT / "modeling-common" / "twin_observation.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_empty_nan_window_keeps_finite_previous_ewma():
    ema, reward_p95, alpha = MODULE.update_latency_ewma(275.0, math.nan, 0, 30)
    assert ema == 275.0
    assert reward_p95 == 275.0
    assert alpha == 0.0
    assert math.isfinite(ema)


def test_low_count_uses_continuous_linear_alpha():
    ema, reward_p95, alpha = MODULE.update_latency_ewma(200.0, 320.0, 9, 30)
    assert math.isclose(alpha, 0.3)
    assert math.isclose(ema, 236.0)
    assert math.isclose(reward_p95, 236.0)


def test_count_at_or_above_threshold_uses_raw_p95():
    for count in (30, 45):
        ema, reward_p95, alpha = MODULE.update_latency_ewma(200.0, 320.0, count, 30)
        assert alpha == 1.0
        assert ema == 320.0
        assert reward_p95 == 320.0


def test_trace_counts_share_root_sample_and_respect_marginals():
    class DeterministicRng:
        def binomial(self, population, sampling):
            return min(10, population)

        def hypergeometric(self, visiting, not_visiting, sampled_root):
            return min(visiting, sampled_root)

    rng = DeterministicRng()
    counts = MODULE.trace_level_counts(rng, [100, 70, 40, 120], 0, 0.10, (3,))
    assert 0 <= counts[1] <= counts[0] <= 100
    assert 0 <= counts[2] <= counts[0]
    assert counts[3] == 0


def test_policy_observation_order_and_exact_dimension():
    services = ("frontend", "cartservice")
    edges = (("frontend", "cartservice"),)
    edge_names = ("call_rate", "call_ratio", "edge_latency_p95_ms")
    current = np.arange(14, dtype=np.float32).reshape(2, 7)
    forecasts = np.arange(8, dtype=np.float32).reshape(2, 2, 2) + 20
    edge_values = np.asarray([[30, 31, 32]], dtype=np.float32)

    observation = MODULE.build_policy_observation(
        current, forecasts, edge_values, services, edges, edge_names
    )
    expected = np.concatenate((current.ravel(), forecasts.ravel(), edge_values.ravel()))
    contract = MODULE.policy_observation_contract(services, edges, edge_names)

    assert observation.dtype == np.float32
    assert np.array_equal(observation, expected)
    assert observation.shape == (25,)
    assert contract["dimension"] == 25
    assert contract["fields"][0]["name"] == "current.frontend.rps"
    assert contract["fields"][14]["name"] == "forecast.30s.frontend.rps_in"
    assert contract["fields"][22]["name"] == "edge.frontend->cartservice.call_rate"
    assert contract["schema"] == "ppo-observation-contract-v2"
    assert all(field["name"] != "reward_filter" for field in contract["fields"])


def test_five_service_policy_contract_is_101_dimensions():
    services = (
        "frontend",
        "cartservice",
        "currencyservice",
        "productcatalogservice",
        "recommendationservice",
    )
    edges = tuple(("service-%d" % index, "service-%d" % (index + 1))
                  for index in range(15))
    edge_names = ("call_rate", "call_ratio", "edge_latency_p95_ms")

    block_dims = MODULE.policy_observation_block_dims(services, edges, edge_names)
    contract = MODULE.policy_observation_contract(services, edges, edge_names)

    assert block_dims == {"current": 35, "future": 20, "graph": 45}
    assert contract["dimension"] == 100
    assert [field["index"] for field in contract["fields"]] == list(range(100))
    assert "reward_filter" in contract["excluded_features"]


def test_policy_observation_rejects_bad_shape_and_nonfinite_values():
    services = ("frontend",)
    edges = (("frontend", "cartservice"),)
    edge_names = ("call_rate",)
    with np.testing.assert_raises_regex(ValueError, "current shape"):
        MODULE.build_policy_observation(
            np.zeros((1, 6)), np.zeros((2, 1, 2)), np.zeros((1, 1)),
            services, edges, edge_names
        )
    with np.testing.assert_raises_regex(ValueError, "forecasts contains"):
        MODULE.build_policy_observation(
            np.zeros((1, 7)), np.full((2, 1, 2), np.nan), np.zeros((1, 1)),
            services, edges, edge_names
        )


if __name__ == "__main__":
    test_empty_nan_window_keeps_finite_previous_ewma()
    test_low_count_uses_continuous_linear_alpha()
    test_count_at_or_above_threshold_uses_raw_p95()
    test_trace_counts_share_root_sample_and_respect_marginals()
    test_policy_observation_order_and_exact_dimension()
    test_five_service_policy_contract_is_101_dimensions()
    test_policy_observation_rejects_bad_shape_and_nonfinite_values()
    print("7 twin observation tests: PASS")
