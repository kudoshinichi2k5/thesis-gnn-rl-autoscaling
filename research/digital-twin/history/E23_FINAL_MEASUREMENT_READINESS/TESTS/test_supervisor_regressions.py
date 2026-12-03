"""Run against an extracted E22 (or repaired E23) root. Offline only.
Usage: E22_ROOT=/path/to/root python test_supervisor_regressions.py -v
These tests are expected to FAIL against E22; use as acceptance regressions.
"""
import csv, os, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(os.environ.get('E22_ROOT', '.')).resolve()
sys.path[:0] = [str(ROOT/'TESTS'), str(ROOT/'SOURCE')]
from test_executor import fixture, Mock
from campaign_executor import Executor, digest, GateError
from measurement import ingest

class SupervisorRegressions(unittest.TestCase):
    def test_second_arm_after_owned_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp); b=Mock(s)
            m['deployment_resource_versions']={n:s['deployments'][n]['metadata']['resourceVersion'] for n in m['services']}
            arm2=dict(arm,arm_id='arm2',frontend=1,currencyservice=1)
            m['arms'].append(arm2); a['manifest_sha256']=digest(m)
            e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
            self.assertEqual(e.run_arm(arm)['status'],'COMPLETED')
            self.assertEqual(e.run_arm(arm2)['status'],'COMPLETED')
    def test_replication_before_qualification_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            m,a,arm,s=fixture(tmp); b=Mock(s)
            arm.update(stage='REPLICATION',order=3)
            a['manifest_sha256']=digest(m)
            e=Executor(m,a,b,Path(tmp)/'out',b.sleep,lambda:b.t)
            with self.assertRaises(GateError):e.run_arm(arm)
            self.assertEqual(b.mutations,0)
    def test_inconsistent_raw_population_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def write(n,rs):
                with (p/n).open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=rs[0]);w.writeheader();w.writerows(rs)
            write('client_requests.csv',[dict(request_id='1',session_id='nonexistent',t_start=1,t_end=2,status=200,error='',latency_ms=1000,censored_at='',endpoint='/')])
            write('sessions.csv',[dict(session_id='s1',actual_start_ts=1,lag_ms=2,outcome='driver_exception',driver_error='test',censored_at='')])
            write('in_flight.csv',[dict(requests_started=999,requests_completed=999,requests_in_flight=0,sessions_in_flight=0)])
            try:r=ingest(p,0,10,max_concurrency=10)
            except (ValueError,GateError):return
            self.assertFalse(r['quality_pass'])
if __name__=='__main__':unittest.main()
