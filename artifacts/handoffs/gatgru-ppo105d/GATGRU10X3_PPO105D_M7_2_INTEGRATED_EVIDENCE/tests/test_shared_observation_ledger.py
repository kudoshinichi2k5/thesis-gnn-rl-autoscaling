import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'modeling-common' if (ROOT/'modeling-common').is_dir() else ROOT/'src'/'modeling-common'))
sys.path.insert(0,str(ROOT/'tests'))
from control_oriented_simulator import SERVICES, ServiceSpec
from request_queue_simulator import RequestQueueSimulator
from old_request_queue_simulator import RequestQueueSimulator as OriginalSimulator
from shared_observation_ledger import SharedObservationLedger
from boutique_request_paths import operation_stages


def sim(cls, *, led=None, queue_limit=10000):
    specs={s:ServiceSpec(cpu_request_cores=.2,cpu_limit_cores=2) for s in SERVICES}
    params={'specs':specs,'demand_core_seconds':{s:0.12 for s in SERVICES},
            'effective_capacity_cores':{s:1.0 for s in SERVICES},
            'startup_seconds':{s:4.0 for s in SERVICES},
            'drain_seconds':{s:2.0 for s in SERVICES},
            'initial_replicas':{s:1 for s in SERVICES},
            'min_replicas':{s:1 for s in SERVICES},
            'max_replicas':{s:1 if s=='redis-cart' else 4 for s in SERVICES},
            'queue_limits':queue_limit}
    if led is not None:params['observation_ledger']=led
    return cls(**params)


class ObservationLedgerTests(unittest.TestCase):
    def test_snapshots_identical_to_original_with_observer(self):
        original=sim(OriginalSimulator)
        ledger=SharedObservationLedger()
        observed=sim(RequestQueueSimulator,led=ledger)
        for sec in range(0,70):
            if sec % 4 == 0:
                group=operation_stages(('browse','product','checkout','view_cart')[(sec//4)%4],cart_items=2)
                original.schedule(sec,group)
                observed.schedule(sec,group)
            if sec in (13,22,30,50):
                action={s:0 for s in SERVICES if s!='redis-cart'}
                action['frontend']=1 if sec in (13,30) else -1
                self.assertEqual(original.scale(action),observed.scale(action))
            original.advance(1); observed.advance(1)
            self.assertEqual(original.snapshot(),observed.snapshot(),f'difference at sec {sec}')
            ledger.assert_conservation()
            if (sec+1) % 10 ==0:
                ledger.capture_snapshot(observed.snapshot())
                # Capture at t=10 rather than t=0 still allows 40s CPU from t=50.
                if sec>=49:
                    row=ledger.window(sec+1-10,observed.snapshot())
                    self.assertFalse(row['dl_10x3_ready'])
                    self.assertIsNone(row['edges'])
                    self.assertIsNone(row['nodes']['frontend']['mem_mib'])
                    self.assertIsNotNone(row['nodes']['frontend']['cpu_cores_trailing_40s'])
        self.assertGreater(ledger.total_started['frontend'],0)

    def test_cancel_and_reject_are_counted(self):
        led=SharedObservationLedger()
        instance=sim(RequestQueueSimulator,led=led,queue_limit=1)
        for i in range(6):instance.schedule(0, (('frontend',),))
        instance.advance(1)
        self.assertGreater(instance.rejected_requests,0)
        led.assert_conservation()
        for s in SERVICES:
            self.assertEqual(led.total_started[s],
                             led.total_completed[s]+led.total_rejected[s]+led.total_cancelled[s]
                             +sum(v[0]==s for v in led._active.values()))

    def test_scale_down_can_cancel_work_without_metric_fabrication(self):
        ledger=SharedObservationLedger()
        a=sim(RequestQueueSimulator,led=ledger)
        a.schedule(0,(('frontend',),))
        # Install a long job to exercise termination/cancellation paths.
        a.demand['frontend']=50.0
        a.advance(1)
        up={s:0 for s in SERVICES if s!='redis-cart'}
        up['frontend']=1
        a.scale(up)
        a.advance(5)  # new Pod becomes ready
        up['frontend']=-1
        a.scale(up)
        a.advance(3)
        ledger.assert_conservation()
        # The instrumentation is not allowed to invent a Jaeger edge or latency.
        a.advance(1)
        ledger.capture_snapshot(a.snapshot())
        row=ledger.window(0,a.snapshot())
        self.assertIsNone(row['edges'])
        self.assertFalse(row['dl_10x3_ready'])

    def test_reading_uncaptured_window_is_rejected(self):
        ledger=SharedObservationLedger()
        with self.assertRaises(Exception):
            ledger.window(0)

    def test_unavailable_is_not_zero_and_no_invented_rpc_edges(self):
        led=SharedObservationLedger()
        instance=sim(RequestQueueSimulator,led=led)
        instance.schedule(0,(('frontend',),('cartservice',),('redis-cart',)))
        for _ in range(10):instance.advance(1)
        led.capture_snapshot(instance.snapshot())
        obs=led.window(0,instance.snapshot())
        self.assertIsNone(obs['edges'])
        self.assertIsNone(obs['nodes']['cartservice']['jaeger_rps_in'])
        self.assertTrue(obs['nodes']['cartservice']['simulated_invocations_per_second'] > 0)
        self.assertIsNone(obs['nodes']['cartservice']['cpu_cores_trailing_40s'])
        self.assertEqual(obs['provenance'],'SIMULATED_STAGE_EVENTS_NOT_JAEGER')


if __name__=='__main__':unittest.main()
