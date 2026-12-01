import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from e46_r1_executor import TimedPilot, GateError, digest, validate_manifest

ROOT=Path(__file__).parent
MAN=json.loads((ROOT/'manifest.json').read_text())

class Backend:
    def __init__(self, mode='ok'):
        self.mode=mode; self.t=0.; self.actions=[]; self.ready_calls=0; self.rolled=False
    def snapshot(self): return {'replicas':dict(MAN['baseline'])}
    def launch(self, trace, duration): self.launched=True; self.t=0.
    def hold(self): self.actions.append(('HOLD',self.t)); return {'ack':True,'request_epoch':self.t,'ack_epoch':self.t}
    def scale(self, service, target):
        self.actions.append(('UP',self.t)); return {'ack':self.mode!='failed_action','request_epoch':self.t,'ack_epoch':self.t}
    def ready(self, service, target, timeout):
        self.ready_calls+=1
        return self.mode!='delayed_ready' or self.ready_calls >= 2
    def aborted(self): return self.mode=='abort' and self.t>=300
    def tick(self): self.t += 300
    def receipt(self):
        return {'start_epoch':0.,'operations':[{'request_id':'r1','t_start':250.,'t_end':251.,'latency_ms':'100','status':'200','error':'','censored_at':''},{'request_id':'r2','t_start':350.,'t_end':351.,'latency_ms':'600','status':'200','error':'','censored_at':''}]}
    def rollback(self, baseline):
        if self.mode=='rollback_failure': raise RuntimeError('restore uncertain')
        self.rolled=True

class TestExecutor(unittest.TestCase):
    def auth(self, arm): return {'approved':True,'manifest_sha256':digest(MAN),'permitted_arm_ids':[arm],'order':next(a['order'] for a in MAN['arms'] if a['arm_id']==arm),'allow_workload':True,'allow_rollback':True}
    def execute(self, mode='ok', arm='E46-A-UP-1-2'):
        b=Backend(mode); p=TimedPilot(MAN,b,self.auth(arm),clock=lambda:b.t)
        return p.run(arm),b
    def test_up_at_anchor_and_accounting(self):
        out,b=self.execute(); self.assertEqual(b.actions[0][1],300.); self.assertEqual(out['accounting']['windows']['post_all']['late'],1); self.assertTrue(b.rolled)
    def test_hold_no_write(self):
        out,b=self.execute(arm='E46-A-HOLD-1'); self.assertEqual(b.actions,[('HOLD',300.)]); self.assertEqual(out['rollback'],'PASS')
    def test_delayed_readiness(self): self.execute('delayed_ready')
    def test_failed_action(self):
        with self.assertRaises(GateError): self.execute('failed_action')
    def test_abort(self):
        with self.assertRaises(GateError): self.execute('abort')
    def test_unauthorized_arm(self):
        b=Backend(); p=TimedPilot(MAN,b,self.auth('E46-A-HOLD-1'),clock=lambda:b.t)
        with self.assertRaisesRegex(GateError,'arm_not_authorized'): p.run('E46-A-UP-1-2')
    def test_rollback_failure(self):
        with self.assertRaisesRegex(GateError,'rollback_failure'): self.execute('rollback_failure')
    def test_cli_schema(self):
        with tempfile.TemporaryDirectory() as d:
            r=subprocess.run([sys.executable,str(ROOT/'e46_r1_executor.py'),'--manifest',str(ROOT/'manifest.json'),'--preflight','--out',d],capture_output=True,text=True)
            self.assertEqual(r.returncode,0); self.assertIn('OFFLINE_PREFLIGHT_SCHEMA_PASS',r.stdout)
    def test_manifest(self): self.assertTrue(validate_manifest(MAN))

if __name__=='__main__': unittest.main(verbosity=2)
