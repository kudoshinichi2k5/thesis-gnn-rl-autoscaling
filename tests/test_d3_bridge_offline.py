"""Cross-process E2E with fake SSH/SCP binaries, no external network or K3s."""
from __future__ import annotations
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_d3_e2e_gate import D3, FakeKubernetes, D3OfflineE2ETests

_FAKE_SSH=r'''#!/usr/bin/env python3
import csv,json,os,shlex,sys,time,hashlib
from datetime import datetime,timezone
from pathlib import Path
cmd=sys.argv[-1]
if os.environ.get('D3_FAKE_SSH_FAILURE')=='1':sys.exit(42)
if 'time.time_ns()' in cmd:
    print(time.time_ns());sys.exit(0)
args=shlex.split(cmd)
def arg(name):return args[args.index(name)+1]
run=arg('--run-id'); pair=arg('--pair-id'); duration=int(arg('--duration'))
root=Path(arg('--out-base'))/'d3'/pair/run
root.mkdir(parents=True,exist_ok=True)
started=time.time_ns()
start={'schema':'d3_workload_start_receipt_v1','d3_run_id':run,'pair_id':pair,
       'scenario':arg('--scenario'),'seed':int(arg('--seed')),
       'arrival_trace_hash':arg('--expected-trace-hash'),
       'planned_event_hash':arg('--expected-event-hash'),
       'planned_event_count':int(arg('--expected-event-count')),
       'run_duration_simulated_seconds':duration,
       'workload_multiplier':float(arg('--multiplier')),
       'verified_start_utc':datetime.fromtimestamp(started/1e9,timezone.utc).isoformat(),
       'producer':'locust-d3-adapter'}
(root/'start_receipt.json').write_text(json.dumps(start),encoding='utf-8')
print('FAKE_START',flush=True)
time.sleep(duration+0.25)
with (root/'client_requests.csv').open('w',newline='',encoding='utf-8') as f:
    w=csv.writer(f);w.writerow(['request_id','session_id','endpoint','t_start','t_end'])
    rows=[['a','sa','/','0','0.2'],['b','sb','/product','1','1.2']]
    if 'MATCHED_HOLD' in run:rows.reverse()
    w.writerows(rows)
sys.path.insert(0,os.environ['D3_FAKE_MODULE_DIR'])
from d3_e2e_contract import write_final_from_csv
write_final_from_csv(root/'final_receipt.json',start,root/'client_requests.csv',
                     0,started,time.time_ns())
print('FAKE_FINAL',flush=True)
'''
_FAKE_SCP=r'''#!/usr/bin/env python3
import sys,shutil
from pathlib import Path
src=sys.argv[-2].split(':',1)[-1];dst=sys.argv[-1]
if not Path(src).is_file():sys.exit(1)
shutil.copy2(src,dst)
'''

class FakeSSHBridgeTests(unittest.TestCase):
    def _environment(self,base:Path,fail=False):
        bin_dir=base/'fake_bins';bin_dir.mkdir()
        for name,src in [('ssh',_FAKE_SSH),('scp',_FAKE_SCP)]:
            p=bin_dir/name;p.write_text(src,encoding='utf-8');p.chmod(0o755)
        return {'PATH':str(bin_dir)+os.pathsep+os.environ.get('PATH',''),
                'D3_FAKE_MODULE_DIR':str(D3.LOAD_TESTING),
                'D3_FAKE_SSH_FAILURE':'1' if fail else '0'}

    def _runner(self,root:Path):
        client=FakeKubernetes()
        baseline={s:{'uid':f'uid-{s}','generation':5} for s in D3.SERVICES}
        bridge=D3.LOAD_TESTING/'d3_ssh_bridge.py'
        cmd=[sys.executable,str(bridge),'ubuntu@fake','http://frontend.fake',
             '--remote-results-base',str(root/'remote_results'),
             '--remote-workdir',str(root/'fake_remote_workdir')]
        runner=D3.D3Runner(
            client,root/'evidence',set(D3.SCALABLE_SERVICES),3,cmd,
            poll_sec=0.2,settle_sec=0.1,restore_timeout_sec=3,
            telemetry_collector=lambda clock:{'source':'fake-metrics',
                                              'cpu_cores':0.2,'missingness':{'cpu_cores':False}},
            admission={'preflight':{'namespace':'online-boutique','kube_context':'fake-k3s',
                                    'deployments':baseline},
                       'proof':{'expires_epoch':4102444800}},
            startup_wait_sec=10,completion_wait_sec=10,
        )
        return runner,client

    def test_cross_process_pair_receipts_and_fake_ssh_transfer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runner,client=self._runner(root)
            with patch.dict(os.environ,self._environment(root)):
                rows=runner.run_pair(D3OfflineE2ETests()._rows())
            self.assertEqual(len(rows),2)
            self.assertTrue(all(r['status']=='COMPLETED' and r['final_receipt_verified'] for r in rows))
            self.assertTrue(all(r['clock_anchor']['scientific_timing_validated'] for r in rows))
            self.assertEqual(client.vector['recommendationservice'],1)
            self.assertEqual(len(client.calls),2)
            summary=json.loads((root/'evidence'/'pair_B7_11001_summary.json').read_text())
            self.assertTrue(summary['paired_evidence_ready'])
            self.assertFalse(summary['treatment_effect_allowed'])
            for r in rows:
                out=root/'evidence'/r['run_id']
                self.assertTrue(all((out/n).exists() for n in
                                    ('start_receipt.json','final_receipt.json','client_requests.csv',
                                     'clock_bound.json','telemetry.jsonl','run.json')))

    def test_remote_ssh_failure_never_scales(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runner,client=self._runner(root)
            with patch.dict(os.environ,self._environment(root,fail=True)):
                with self.assertRaises(D3.D3ExecutionError):
                    runner.run_row(D3OfflineE2ETests()._rows()[0],dict(client.vector))
            self.assertEqual(client.calls,[])
            self.assertEqual(client.vector['recommendationservice'],1)

if __name__=='__main__':unittest.main()
