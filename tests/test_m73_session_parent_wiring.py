"""M7.3-A2: parent labels are opt-in declared metadata, never inferred from stage order."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'modeling-common'))
from session_workload import SessionWorkload, _Client, _Session


class SpySim:
    def __init__(self):
        self.time = 0.0
        self.calls = []

    def schedule(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return len(self.calls) - 1


def drive(provider=None):
    sim = SpySim()
    replay = SessionWorkload(simulator=sim, events=[], model='onoff', seed=1,
                             think_mean_sec=1, stage_parent_provider=provider)
    session = _Session(_Client(random.Random(9)), operations=['browse'])
    replay._start_operation(session, 'browse')
    return sim, replay, session


class WiringTests(unittest.TestCase):
    def test_default_schedule_preserves_legacy_two_args(self):
        sim, replay, session = drive()
        self.assertEqual(len(sim.calls), 1)
        self.assertEqual(sim.calls[0][1], {})
        self.assertEqual(replay.counts['operations_started'], 1)
        self.assertEqual(session.request_id, 0)

    def test_no_parent_metadata_stays_unattributed(self):
        sim, _, _ = drive(lambda operation, count, groups: None)
        self.assertEqual(sim.calls[0][1], {})

    def test_declared_parent_propagates_without_inference(self):
        seen = []
        def provider(operation, count, groups):
            seen.append((operation, count))
            parents = tuple(tuple('frontend' if service == 'currencyservice' else None
                                  for service in group) for group in groups)
            return (parents, 'synthetic-test-declaration-NOT-trace-proof')
        sim, _, _ = drive(provider)
        self.assertEqual(seen, [('browse', 0)])
        _, kwargs = sim.calls[0]
        self.assertEqual(kwargs['caller_provenance'], 'synthetic-test-declaration-NOT-trace-proof')
        self.assertEqual(len(kwargs['callers_by_group']), len(sim.calls[0][0][1]))
        self.assertIn('frontend', sum((list(g) for g in kwargs['callers_by_group']), []))

    def test_malformed_provider_fail_closed(self):
        sim = SpySim()
        replay = SessionWorkload(simulator=sim, events=[], model='onoff', seed=1,
                                 think_mean_sec=1, stage_parent_provider=lambda *a: 'wrong')
        with self.assertRaises(ValueError):
            replay._start_operation(_Session(_Client(random.Random(2)), ['browse']), 'browse')
        self.assertFalse(sim.calls)

    def test_noncallable_provider_rejected(self):
        with self.assertRaises(ValueError):
            SessionWorkload(simulator=SpySim(), events=[], model='onoff', seed=1,
                            think_mean_sec=1, stage_parent_provider={})


if __name__ == '__main__':
    unittest.main()
