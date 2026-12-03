"""M7.3-A bounded diagnostics: explicit provenance, invariants, not Jaeger parity."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'modeling-common'))
from control_oriented_simulator import SERVICES, ServiceSpec
from request_queue_simulator import RequestQueueSimulator, CONTROLLED
from shared_observation_ledger import SharedObservationLedger


def make_sim(ledger=None, *, demand_frontend=.2):
    specs = {s: ServiceSpec(cpu_request_cores=.2, cpu_limit_cores=2) for s in SERVICES}
    return RequestQueueSimulator(
        specs=specs,
        demand_core_seconds={s: (demand_frontend if s == 'frontend' else .1) for s in SERVICES},
        effective_capacity_cores={s: 1.0 for s in SERVICES},
        startup_seconds={s: 0.0 for s in SERVICES},
        drain_seconds={s: 2.0 for s in SERVICES},
        initial_replicas={s: 1 for s in SERVICES},
        min_replicas={s: 1 for s in SERVICES},
        max_replicas={s: 1 if s == 'redis-cart' else 4 for s in SERVICES},
        observation_ledger=ledger,
    )


PATH = (('frontend',), ('cartservice',), ('redis-cart',))
DECLARED = ((None,), ('frontend',), ('cartservice',))


class ExplicitStageAttributionTests(unittest.TestCase):
    def test_no_implicit_attribution_or_parity(self):
        ledger = SharedObservationLedger()
        sim = make_sim(ledger)
        sim.schedule(0, PATH)
        sim.advance(10)
        ledger.capture_snapshot(sim.snapshot())
        window = ledger.window(0, sim.snapshot())
        self.assertEqual(window['attributed_stage_edges_diagnostic_only'], {})
        self.assertIsNone(window['edges'])
        self.assertFalse(window['dl_10x3_ready'])
        self.assertEqual(ledger.total_started['cartservice'], 1)
        self.assertTrue(ledger.assert_conservation())

    def test_opt_in_explicit_caller_and_strict_parent_provenance(self):
        ledger = SharedObservationLedger()
        sim = make_sim(ledger)
        sim.schedule(0, PATH, callers_by_group=DECLARED,
                     caller_provenance='operator-reviewed-example-not-trace-evidence')
        sim.advance(10)
        ledger.capture_snapshot(sim.snapshot())
        row = ledger.window(0, sim.snapshot())
        diagnostics = row['attributed_stage_edges_diagnostic_only']
        self.assertEqual(diagnostics['frontend->cartservice']['started'], 1)
        self.assertEqual(diagnostics['cartservice->redis-cart']['started'], 1)
        self.assertEqual(diagnostics['frontend->cartservice']['completed'], 1)
        self.assertIsNotNone(diagnostics['frontend->cartservice']['stage_enqueue_to_completion_p95_ms'])
        self.assertEqual(diagnostics['frontend->cartservice']['declared_parent_provenance'],
                         ['operator-reviewed-example-not-trace-evidence'])
        self.assertIsNone(row['edges'])
        self.assertFalse(row['dl_10x3_ready'])
        self.assertTrue(ledger.assert_conservation())

    def test_annotations_do_not_change_simulator_physics(self):
        plain = make_sim()
        ledger = SharedObservationLedger()
        annotated = make_sim(ledger)
        for t in range(30):
            if t % 3 == 0:
                plain.schedule(t, PATH)
                annotated.schedule(t, PATH, callers_by_group=DECLARED,
                                   caller_provenance='unit-test-declaration')
            if t in (6, 11):
                a = {s: 0 for s in CONTROLLED}
                a['frontend'] = 1 if t == 6 else -1
                self.assertEqual(plain.scale(a), annotated.scale(a))
            plain.advance(1)
            annotated.advance(1)
            self.assertEqual(plain.snapshot(), annotated.snapshot())
            self.assertTrue(ledger.assert_conservation())

    def test_invalid_metadata_fails_before_request_is_registered(self):
        sim = make_sim(SharedObservationLedger())
        for parents, provenance in ((DECLARED, None),
                                    (((None,), ('redis-cart',), ('cartservice',)), 'trace'),
                                    (((None,), ('frontend',)), 'trace')):
            with self.assertRaises(ValueError):
                sim.schedule(0, PATH, callers_by_group=parents,
                             caller_provenance=provenance)
        self.assertEqual(sim.offered_requests, 0)
        self.assertEqual(sim.next_id, 0)

    def test_action_changes_observed_stage_outcome_but_not_jaeger_parity(self):
        def run(scale_up):
            ledger = SharedObservationLedger()
            sim = make_sim(ledger, demand_frontend=1.2)
            for _ in range(30):
                sim.schedule(0, PATH, callers_by_group=DECLARED,
                             caller_provenance='synthetic-test-declaration')
            if scale_up:
                actions = {s: 0 for s in CONTROLLED}
                actions['frontend'] = 1
                self.assertEqual(sim.scale(actions)['frontend'], 1)
            sim.advance(10)
            ledger.capture_snapshot(sim.snapshot())
            self.assertTrue(ledger.assert_conservation())
            row = ledger.window(0, sim.snapshot())
            self.assertIsNone(row['edges'])
            return row['attributed_stage_edges_diagnostic_only']['frontend->cartservice']['started']
        self.assertGreater(run(True), run(False))


if __name__ == '__main__':
    unittest.main()
