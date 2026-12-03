"""Source-guided stage parent diagnostics: source alignment, never trace parity."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'modeling-common'))
from boutique_request_paths import operation_stages
from control_oriented_simulator import SERVICE_EDGES
from m73_source_guided_stage_parents import source_guided_stage_parents, PROVENANCE
from session_workload import SessionWorkload
from shared_observation_ledger import SharedObservationLedger
from test_m73_explicit_stage_attribution import make_sim


class StageProvenanceTests(unittest.TestCase):
    def test_all_operations_all_valid_cart_counts_and_graph_membership(self):
        for op in ('browse','product','view_cart','add','currency','checkout'):
            for count in range(10):
                if count == 0 and op in ('add','checkout'):
                    continue
                groups = operation_stages(op,cart_items=count)
                parents,prov=source_guided_stage_parents(op,count,groups)
                with self.subTest(op=op,count=count):
                    self.assertEqual(len(parents),len(groups))
                    self.assertEqual(prov,PROVENANCE)
                    self.assertTrue(all(len(x)==len(group) for x,group in zip(parents,groups)))
                    self.assertTrue(all((caller,callee) in SERVICE_EDGES
                        for group,pp in zip(groups,parents)
                        for callee,caller in zip(group,pp) if caller is not None))

    def test_specific_proven_ancestry(self):
        groups=operation_stages('checkout',cart_items=2)
        parents,_=source_guided_stage_parents('checkout',2,groups)
        paired=list(zip((g[0] for g in groups),(p[0] for p in parents)))
        self.assertIn(('checkoutservice','frontend'),paired)
        self.assertIn(('productcatalogservice','checkoutservice'),paired)
        self.assertIn(('redis-cart','cartservice'),paired)
        self.assertIn(('productcatalogservice','recommendationservice'),paired)
        self.assertIn(('paymentservice','checkoutservice'),paired)
        self.assertIn(('emailservice','checkoutservice'),paired)

    def test_no_false_attribution_for_redirect_roots(self):
        for op in ('add','currency'):
            groups=operation_stages(op,cart_items=1)
            parents,_=source_guided_stage_parents(op,1,groups)
            self.assertEqual(sum(g[0]=='frontend' and p[0] is None for g,p in zip(groups,parents)),2)

    def test_mutated_stage_fails_closed(self):
        groups=operation_stages('browse',cart_items=0)
        changed=groups[:2]+(('adservice',),)+groups[3:]
        with self.assertRaisesRegex(ValueError,'DRIFT'):
            source_guided_stage_parents('browse',0,changed)

    def test_unknown_operation_fails_closed(self):
        with self.assertRaises(ValueError):
            source_guided_stage_parents('not-operation',0,())

    def test_opt_in_physics_invariance_and_diagnostic_edges(self):
        events=[{'t':0.0,'kind':'request','source':0,'size':1}]
        sim_plain=make_sim()
        ledger=SharedObservationLedger()
        sim_labeled=make_sim(ledger)
        a=SessionWorkload(simulator=sim_plain,events=events,model='onoff',seed=10,think_mean_sec=1)
        b=SessionWorkload(simulator=sim_labeled,events=events,model='onoff',seed=10,think_mean_sec=1,
                          stage_parent_provider=source_guided_stage_parents)
        first_bin_snapshot = None
        for t in range(30):
            a.before_tick(); b.before_tick()
            sim_plain.advance(1);sim_labeled.advance(1)
            a.after_tick();b.after_tick()
            self.assertEqual(sim_plain.snapshot(),sim_labeled.snapshot())
            if t == 9:
                first_bin_snapshot = sim_labeled.snapshot()
        ledger.capture_snapshot(sim_labeled.snapshot())
        self.assertTrue(ledger.assert_conservation())
        # Observation must not be promoted: no sampled Jaeger-equivalent 10+3 model.
        first = ledger.window(0,first_bin_snapshot)
        self.assertIsNone(first['edges'])
        self.assertFalse(first['dl_10x3_ready'])
        self.assertTrue(first['attributed_stage_edges_diagnostic_only'])
        self.assertGreater(sum(v['started'] for v in first['attributed_stage_edges_diagnostic_only'].values()),0)


if __name__=='__main__':
    unittest.main()
