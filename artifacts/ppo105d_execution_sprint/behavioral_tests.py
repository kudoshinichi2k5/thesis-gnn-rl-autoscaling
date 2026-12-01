"""Stdlib-only acceptance tests for the research-only simulator fixtures.

These tests are not real telemetry and do not execute PPO learning.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "modeling-common"))

from control_oriented_simulator import (  # noqa: E402
    SERVICES, CONTROLLED_SERVICES, ControlOrientedSimulator, ServiceSpec,
)
from request_queue_simulator import RequestQueueSimulator  # noqa: E402


def initial_state():
    return {s: {"desired": 1, "ready": 1, "starting_remaining_sec": [], "terminating": 0}
            for s in SERVICES}


def specs():
    return {s: ServiceSpec(0.1, 0.5) for s in SERVICES}


def startup():
    return {s: {"observed_upper_bound_sec": 20.0, "observation_count": 3,
                 "execution_count": 3, "evidence_role": "D1_TRAIN"}
            for s in CONTROLLED_SERVICES}


def workload():
    return {"population_id": "TEST_FIXTURE_NOT_REAL_TELEMETRY",
            "rate_unit": "service_hop_request_starts_per_second",
            "source": "synthetic acceptance fixture",
            "service_rates_rps": {s: 0.0 for s in SERVICES}}


class BehavioralAcceptance(unittest.TestCase):
    def simulator(self, budget=17, cooldown_ticks=0):
        return ControlOrientedSimulator(service_specs=specs(), startup_support=startup(),
                                        initial_state=initial_state(), pod_budget=budget,
                                        cooldown_ticks=cooldown_ticks)

    def test_hold_and_joint_action_are_explicit_and_atomic(self):
        sim = self.simulator()
        hold = sim.step(workload=workload(), elapsed_sec=10, action={})
        self.assertEqual(hold["action_result"]["status"], "HOLD")
        up = sim.step(workload=workload(), elapsed_sec=10,
                      action={"frontend": 1, "currencyservice": 1})
        self.assertEqual(up["action_result"]["status"], "APPLIED")
        self.assertEqual(up["action_result"]["changes"], 2)
        self.assertEqual(up["resources_after_action"]["physical_pods_total"], 13)

    def test_budget_rejects_joint_scale_up_without_partial_apply(self):
        sim = self.simulator(budget=15)
        action = {s: 1 for s in CONTROLLED_SERVICES}
        result = sim.step(workload=workload(), elapsed_sec=10, action=action)
        self.assertEqual(result["action_result"]["status"], "BLOCKED")
        self.assertEqual(result["action_result"]["changes"], 0)
        self.assertEqual(result["resources_after_action"]["physical_pods_total"], 11)
        self.assertIn("Pod budget", result["action_result"]["reason"])

    def test_starting_differs_from_ready_and_cooldown_is_visible(self):
        sim = self.simulator(cooldown_ticks=6)
        result = sim.step(workload=workload(), elapsed_sec=10, action={"frontend": 1})
        self.assertEqual(result["state"]["frontend"]["starting"], 1)
        self.assertEqual(result["state"]["frontend"]["ready"], 1)
        self.assertGreater(result["action_history"]["cooldown_ticks"]["frontend"], 0)

    def test_queue_rejection_and_cancellation_are_distinct(self):
        kwargs = dict(specs=specs(), demand_core_seconds={s: 10.0 for s in SERVICES},
                      effective_capacity_cores={s: 0.5 for s in SERVICES},
                      startup_seconds={s: 0.0 for s in SERVICES}, drain_seconds={s: 0.0 for s in SERVICES},
                      initial_replicas={s: 1 for s in SERVICES}, min_replicas={s: 1 for s in SERVICES},
                      max_replicas={s: (1 if s == "redis-cart" else 2) for s in SERVICES},
                      tick_seconds=1.0, queue_limits=1)
        sim = RequestQueueSimulator(**kwargs)
        sim.schedule(0.0, (("frontend",),))
        sim.schedule(0.0, (("frontend",),))
        sim.advance(1)
        snapshot = sim.snapshot()
        self.assertEqual(snapshot["rejected_requests"], 1)
        self.assertEqual(snapshot["requests"]["rejected"], 1)
        self.assertEqual(snapshot["requests"]["cancelled"], 0)

    def test_deterministic_snapshot_and_no_learning(self):
        sim = self.simulator()
        result = sim.step(workload=workload(), elapsed_sec=30, action=None)
        self.assertEqual(result["time_after_sec"], 30.0)
        self.assertEqual(result["performance"]["status"], "UNSUPPORTED")
        self.assertIsNone(result["performance"]["client_operation_p95_ms"])


def run():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BehavioralAcceptance)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {"schema": "ppo105d-execution-sprint-behavioral-v1",
               "fixture_population": "TEST_FIXTURE_NOT_REAL_TELEMETRY",
               "passed": result.testsRun - len(result.failures) - len(result.errors),
               "failed": len(result.failures), "errors": len(result.errors),
               "skipped": len(result.skipped), "status": "PASS" if result.wasSuccessful() else "FAIL"}
    out = ROOT / "artifacts/ppo105d_execution_sprint/02_behavioral_tests.json"
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(run())
