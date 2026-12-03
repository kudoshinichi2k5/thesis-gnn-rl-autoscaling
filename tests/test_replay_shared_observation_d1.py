"""Non-training tests for the replay driver. No Kaggle or K3s access needed."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

P=Path(__file__).resolve().parents[1]/'research'/'replay_shared_observation_d1.py'
SPEC=importlib.util.spec_from_file_location('shared_replay',P)
module=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class DummySim:
    def __init__(self):
        self.desired={'frontend':1,'cartservice':1,'currencyservice':1}
        self.time=300.0
    def snapshot(self):
        return {'time':self.time, 'services':{s:{'desired':v} for s,v in self.desired.items()}}
    def scale(self, action):
        out={}
        for name, delta in action.items():
            if delta:
                self.desired[name]+=delta;out[name]=delta
        return out


class ReplayDriverTests(unittest.TestCase):
    def test_joint_multi_replica_action_same_simulated_second(self):
        s=DummySim();controlled=tuple(s.desired)
        target={'frontend':3,'cartservice':2,'currencyservice':2}
        before,after,events=module.apply_target(s,target,controlled)
        self.assertEqual(before['frontend'],1)
        self.assertEqual(after,target)
        self.assertEqual(len(events),2)
        self.assertEqual(s.time,300.0)

    def test_nearest_timestamp_tolerance(self):
        samples=[(100,0.2,1),(110,0.3,2),(120,0.4,3)]
        self.assertEqual(module.nearest_metric(samples,113),(110,0.3,2))
        self.assertIsNone(module.nearest_metric(samples,126))

    def test_reject_test_data_before_simulator_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'meta.json').write_text(json.dumps({'profiling':{'split':'test'},'scenario':'pareto','step_sec':10}))
            for n in ('arrival_trace.csv','node_metrics.csv','service_metrics.csv'):
                (p/n).write_text('x\n')
            with self.assertRaises(PermissionError):module.load_run(p,expected_split='validation')

    def test_fail_closed_candidate(self):
        services=('frontend','cartservice')
        candidate={'fit_population':'D1_TRAIN_ONLY','sealed_test_accessed':False}
        for k in ('cpu_demand_core_seconds_per_invocation','effective_capacity_cores_per_ready_replica',
                  'startup_seconds','termination_drain_seconds'):
            candidate[k]=dict.fromkeys(services,1)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'nominal.json';p.write_text(json.dumps(candidate))
            self.assertEqual(module.load_candidate(p,services)['fit_population'],'D1_TRAIN_ONLY')
            candidate['sealed_test_accessed']=True;p.write_text(json.dumps(candidate))
            with self.assertRaises(ValueError):module.load_candidate(p,services)


if __name__=='__main__':unittest.main()
