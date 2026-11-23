"""Executable simulator history tests; no PPO or checkpoint adaptation."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))


class FakeSim:
    def __init__(self):
        self.time = 0.0
        self.cpu = 0.0
        self.ready = 1

    def snapshot(self):
        return {
            "time": self.time,
            "services": {
                s: {"ready": self.ready, "cpu_core_seconds": self.cpu}
                for s in ("frontend", "cartservice")
            },
        }

    def advance(self, seconds):
        self.time += seconds
        self.cpu += 2.0 * seconds


class FakeWorkload:
    def __init__(self):
        self.counts = {"arrivals_started": 0}


class BaseEnv:
    pass


class SharedHistoryIntegrationTests(unittest.TestCase):
    def _history(self):
        namespace = {
            "__name__": "__main__",
            "BoutiquePPOEnv": BaseEnv,
            "meta": {"services": ("frontend", "cartservice"),
                     "node_features": ("rps_in", "cpu_cores")},
            "SERVICE_EDGES": (("frontend", "cartservice"),),
            "spaces": object(), "SPEC": {}, "DEMAND": {}, "CAPACITY": {},
            "np": np,
        }
        source = (ROOT / "modeling-common" / "simulated_gatgru_history.py").read_text(encoding="utf-8")
        exec(source, namespace)
        sim, workload = FakeSim(), FakeWorkload()
        return namespace["SimulatedGATGRUHistory"](sim, None, None, None, workload=workload), sim, workload

    def test_40_second_cpu_history_needs_210_second_warmup(self):
        history, sim, workload = self._history()
        for index in range(21):
            sim.advance(10)
            workload.counts["arrivals_started"] += 10
            row = history.record(10)
            if index < 3:
                self.assertIsNone(row)
            else:
                self.assertIsNotNone(row)
                self.assertAlmostEqual(float(row[0][0, 1]), 2.0, places=6)
                self.assertAlmostEqual(float(row[0][0, 0]), 1.0, places=6)
        self.assertEqual(len(history.rows), 18)
        self.assertEqual(len(row), 3)
        self.assertEqual(row[1].shape, (1,))
        self.assertEqual(row[2].shape, (2, 1))
        with self.assertRaisesRegex(RuntimeError, "incompatible"):
            history.predict_40()

    def test_available_zero_is_preserved_during_startup(self):
        history, sim, workload = self._history()
        for _ in range(4):
            sim.advance(10)
            workload.counts["arrivals_started"] += 2
            sim.ready = 0
            row = history.record(10)
        self.assertIsNotNone(row)
        self.assertEqual(float(row[0][0, 2]), 0.0)


if __name__ == "__main__":
    unittest.main()
