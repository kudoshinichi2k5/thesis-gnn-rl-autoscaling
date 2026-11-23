import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
import forecast_headroom_benchmark as benchmark


class ForecastHeadroomBenchmarkTests(unittest.TestCase):
    def test_oracle_uses_only_explicit_future_exogenous_count(self):
        events = [{"t": 1.0, "kind": "session", "source": 1, "size": 1},
                  {"t": 31.0, "kind": "session", "source": 2, "size": 1}]
        self.assertEqual(benchmark._counts(events, 0.0, 60), (0, 1))
        self.assertEqual(benchmark._counts(events, 30.0, 60), (1, 1))
        self.assertEqual(benchmark._forecast("ORACLE", [], 0.0, 1 / 30), 1 / 30)

    def test_small_paired_run_keeps_trace_and_strategy_contract(self):
        events, trace_sha = benchmark.load_trace("nhpp")
        rows, paired = [], []
        for strategy in benchmark.STRATEGIES:
            rows.append(benchmark.run_episode("nhpp", events, trace_sha, 101, strategy, horizon=60))
        self.assertEqual({row["trace_sha256"] for row in rows}, {trace_sha})
        self.assertEqual({row["exogenous_arrivals"] for row in rows}, {rows[0]["exogenous_arrivals"]})
        self.assertEqual(len(rows), 4)

    def test_budget_and_cooldown_constants_are_declared(self):
        self.assertEqual(benchmark.COOLDOWN_SECONDS, 90)
        self.assertEqual(benchmark.POD_BUDGET, 17)
        self.assertEqual(benchmark.MAX_CONTROLLED_REPLICAS, 3)


if __name__ == "__main__":
    unittest.main()
