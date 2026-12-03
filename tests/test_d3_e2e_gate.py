"""Offline, FAKE-only E2E pair: no real Kubernetes, SSH, Locust, or signatures.

Exercises the production D3Runner live-admission branch and real START/FINAL
artifact contract. It does NOT imply live authorization or causal inference.
"""
from __future__ import annotations
import csv
import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
# When placed in repo/tests, root is parents[1]; in package tests root is work/.
if not (ROOT/'research'/'d3'/'d3_prospective_collection.py').is_file():
    ROOT=ROOT.parent
sys.path.insert(0,str(ROOT/'load-testing'))
p=ROOT/'research'/'d3'/'d3_prospective_collection.py'
spec=importlib.util.spec_from_file_location('d3_e2e_test_module',p)
D3=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=D3
spec.loader.exec_module(D3)
from d3_e2e_contract import operation_evidence,verify_start,verify_final,write_final_from_csv,EvidenceError


class FakeKubernetes:
    context='fake-k3s'
    namespace='online-boutique'
    def __init__(self):
        self.vector={s:1 for s in D3.SERVICES}
        self.gen={s:5 for s in D3.SERVICES}
        self.calls=[]
    def json(self,*args):
        if args[0]=='get' and args[1]=='deployments':
            return {'items':[
                {'metadata':{'name':s,'uid':f'uid-{s}','generation':self.gen[s]},
                 'spec':{'replicas':n,'template':{'spec':{}}},
                 'status':{'readyReplicas':n,'availableReplicas':n,'observedGeneration':self.gen[s]}}
                for s,n in self.vector.items()]}
        return {'items':[]}
    def cluster_json(self,*args):
        if args[0]=='get' and args[1]=='nodes':
            return {'items':[
                {'metadata':{'name':n},'status':{'conditions':[{'type':'Ready','status':'True'}]}}
                for n in ('node-app','node-app-worker-1','node-app-worker-2')]}
        return {'items':[]}
    def mutate(self,*args):
        service=args[1].split('/')[-1]
        original=int(next(a.split('=',1)[1] for a in args if a.startswith('--current-replicas=')))
        target=int(next(a.split('=',1)[1] for a in args if a.startswith('--replicas=')))
        if self.vector[service]!=original:raise RuntimeError('replica CAS mismatch')
        self.vector[service]=target
        self.gen[service]+=1
        self.calls.append((service,original,target))


def write_csv(path: Path, swap=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',newline='',encoding='utf-8') as out:
        wr=csv.writer(out)
        wr.writerow(['request_id','session_id','endpoint','t_start','t_end'])
        rows=[['r1','s1','/','0','0.1'],['r2','s2','/product','1','1.2']]
        if swap:rows.reverse()
        wr.writerows(rows)


class FakeRemoteLocust:
    def __init__(self,env,clock,drop_final=False):
        self.env=env
        self.clock=clock
        self.done=False
        self.returncode=None
        self.drop_final=drop_final
        out=Path(env['D3_START_RECEIPT_PATH']).parent
        out.mkdir(parents=True,exist_ok=True)
        self.start={
            'schema':'d3_workload_start_receipt_v1',
            'd3_run_id':env['D3_RUN_ID'],'pair_id':env['D3_PAIR_ID'],
            'scenario':env['D3_SCENARIO'],'seed':int(env['D3_SEED']),
            'arrival_trace_hash':env['D3_PLANNED_TRACE_HASH'],
            'planned_event_hash':env['D3_PLANNED_EVENT_HASH'],
            'planned_event_count':int(env['D3_PLANNED_EVENT_COUNT']),
            'run_duration_simulated_seconds':int(env['D3_EXPECTED_DURATION_SEC']),
            'workload_multiplier':float(env['D3_REGISTERED_MULTIPLIER']),
            'verified_start_utc':D3.utc_now(),'producer':'locust-d3-adapter',
        }
        Path(env['D3_START_RECEIPT_PATH']).write_text(json.dumps(self.start),encoding='utf-8')
        bound={'schema':'d3_ssh_midpoint_bound_v1','d3_run_id':env['D3_RUN_ID'],
               'remote_to_local_wall_offset_ns':0,'uncertainty_bound_ns':10_000_000,
               'sampled_local_wall_ns':time.time_ns()}
        (out/'clock_bound.json').write_text(json.dumps(bound),encoding='utf-8')
        self.start_ns=time.time_ns()
    def poll(self):
        horizon=int(self.env['D3_EXPECTED_DURATION_SEC'])
        if self.clock[0]>=horizon and not self.done:
            self.done=True
            self.returncode=0
            if not self.drop_final:
                csv_path=Path(self.env['D3_CLIENT_CSV_PATH'])
                write_csv(csv_path,swap='MATCHED_HOLD' in self.env['D3_RUN_ID'])
                write_final_from_csv(Path(self.env['D3_FINAL_RECEIPT_PATH']),
                                     self.start,csv_path,0,
                                     self.start_ns,self.start_ns+int((horizon+0.2)*1e9))
        return self.returncode
    def wait(self,timeout=None):
        self.clock[0]=max(self.clock[0],int(self.env["D3_EXPECTED_DURATION_SEC"])+0.25)
        return self.poll()
    def terminate(self):self.returncode=-15
    def kill(self):self.returncode=-9


class D3OfflineE2ETests(unittest.TestCase):
    def _rows(self):
        rows=[dict(r) for r in D3.load_manifest() if r['pair_id']=='B7_11001']
        self.assertEqual(len(rows),2)
        for r in rows:
            r['duration_sec']=3
            r['action_time_sec']=1
            # Same trace identity in both arms (only time horizon shortened for fixture).
            r['planned_trace_hash']='synthetic-trace'
            r['planned_event_hash']='synthetic-event-hash'
            r['planned_event_count']=2
            r['registered_multiplier']=1.0
        return rows
    def _runner(self,clock,client,out):
        preflight={'namespace':'online-boutique','kube_context':'fake-k3s',
                   'deployments':{s:{'uid':f'uid-{s}','generation':5}
                                  for s in D3.SERVICES}}
        return D3.D3Runner(
            client,out,set(D3.SCALABLE_SERVICES),3,['fake-remote-locust'],
            poll_sec=0.5,settle_sec=0,restore_timeout_sec=2,
            monotonic=lambda:clock[0],
            sleeper=lambda sec:clock.__setitem__(0,clock[0]+sec),
            telemetry_collector=lambda c:{'source':'fake-prometheus',
                                          'cpu_cores':0.25,'missingness':{'cpu_cores':False}},
            admission={'preflight':preflight,'proof':{'expires_epoch':4102444800}},
        )
    def test_full_fake_pair_and_journal(self):
        client=FakeKubernetes()
        clock=[0.0]
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            runner=self._runner(clock,client,out)
            def fake_popen(command,env,text):
                clock[0]=0.0  # independent trial time origin
                return FakeRemoteLocust(env,clock)
            with patch.object(D3.subprocess,'Popen',side_effect=fake_popen):
                rows=runner.run_pair(self._rows())
            self.assertEqual([r['status'] for r in rows],['COMPLETED','COMPLETED'])
            self.assertTrue(all(r['final_receipt_verified'] for r in rows))
            self.assertTrue(all(r['restore']['status']=='STABLE' for r in rows))
            self.assertEqual(client.vector['recommendationservice'],1)
            self.assertIn(('recommendationservice',1,2),client.calls)
            self.assertIn(('recommendationservice',2,1),client.calls)
            journal=out/'mutation_journal.jsonl'
            self.assertTrue(journal.exists())
            self.assertGreaterEqual(len(journal.read_text().splitlines()),4)
            summary=json.loads((out/'pair_B7_11001_summary.json').read_text())
            self.assertTrue(summary['paired_evidence_ready'])
            self.assertFalse(summary['treatment_effect_allowed'])
            self.assertFalse(summary['actual_client_operations_identical'])
    def test_missing_final_aborts_without_false_completion(self):
        client=FakeKubernetes();clock=[0.0]
        with tempfile.TemporaryDirectory() as tmp:
            runner=self._runner(clock,client,Path(tmp))
            with patch.object(D3.subprocess,'Popen',side_effect=lambda command,env,text:FakeRemoteLocust(env,clock,drop_final=True)):
                with self.assertRaisesRegex(D3.D3ExecutionError,'FINAL'):
                    runner.run_row(self._rows()[0],dict(client.vector))
            self.assertEqual(client.vector['recommendationservice'],1)
    def test_ambiguous_api_ack_is_persisted_and_not_blindly_restored(self):
        class LostAck(FakeKubernetes):
            def mutate(self,*args):
                super().mutate(*args)  # K8s accepted write
                raise ConnectionError("API ack lost after accepted scale")
        client=LostAck();clock=[0.0]
        with tempfile.TemporaryDirectory() as tmp:
            runner=self._runner(clock,client,Path(tmp))
            record={"_expected_vector":dict(client.vector),"scale_requests":[]}
            with self.assertRaises(ConnectionError):
                runner._scale(record,'recommendationservice',2,1)
            lines=(Path(tmp)/'mutation_journal.jsonl').read_text().splitlines()
            self.assertEqual(len(lines),1)
            self.assertEqual(json.loads(lines[0])['reason'],'INTENT_intervention')
            self.assertEqual(client.vector['recommendationservice'],2)
            with self.assertRaisesRegex(D3.D3ExecutionError,'ambiguous'):
                runner._restore_original(record,{s:1 for s in D3.SERVICES})
            self.assertEqual(client.vector['recommendationservice'],2)

    def test_grouped_prometheus_uses_four_queries_and_preserves_pods(self):
        from d3_grouped_prometheus import GroupedPrometheusTelemetryCollector
        class Stub(GroupedPrometheusTelemetryCollector):
            def __init__(self):
                super().__init__('http://fake','online-boutique')
                self.calls=[]
            def _query(self,q):
                self.calls.append(q)
                return [{'metric':{'pod':'recommendationservice-abc'},'value':[0,'0.2']}]
        c=Stub()
        got=c({'monotonic_ns':123})
        self.assertEqual(len(c.calls),4)
        self.assertEqual(got['query_count'],4)
        self.assertEqual(len(got['metrics']['recommendationservice']['cpu_cores']),1)
        self.assertIsNone(got['metrics']['cartservice']['cpu_cores'])
        self.assertTrue(got['missingness']['cartservice']['cpu_cores'])

    def test_real_kubectl_client_without_admission_never_mutates(self):
        client=D3.KubectlClient('online-boutique','fake')
        with tempfile.TemporaryDirectory() as tmp:
            runner=D3.D3Runner(client,Path(tmp),set(D3.SCALABLE_SERVICES),3,[])
            with self.assertRaisesRegex(D3.D3ExecutionError,'verified live admission'):
                runner._admission_check({},'recommendationservice')

    def test_jaeger_deduplicates_returned_trace_ids(self):
        from unittest.mock import patch
        payload={'data':[{'traceID':'abc','spans':[{'startTime':10000,'duration':100}]}]}
        class Response:
            def __enter__(self):return self
            def __exit__(self,*x):return False
            def read(self):return json.dumps(payload).encode('utf-8')
        collector=D3.JaegerTelemetryCollector('http://fake')
        collector.start_us=5000
        with patch.object(D3,'urlopen',return_value=Response()):
            a=collector({'clock':1})
            b=collector({'clock':2})
        self.assertEqual(a['trace_count'],1)
        self.assertEqual(b['trace_count'],0)
        self.assertTrue(b['missingness']['traces'])

    def test_tampered_final_csv_rejected(self):
        start={'d3_run_id':'x','pair_id':'B7','scenario':'pareto','seed':11001,
               'arrival_trace_hash':'a','planned_event_hash':'b','planned_event_count':2,
               'workload_multiplier':1.0,'verified_start_utc':D3.utc_now(),
               'producer':'locust-d3-adapter'}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);csv_path=p/'client_requests.csv';write_csv(csv_path)
            write_final_from_csv(p/'final_receipt.json',start,csv_path,0,1000000000,5000000000)
            with csv_path.open('a') as f:f.write('r3,s3,/cart,3,3.1\n')
            with self.assertRaises(EvidenceError):
                verify_final(p/'final_receipt.json',start,csv_path,3)
    def test_missing_or_bad_csv_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'no.csv'
            with self.assertRaises(EvidenceError):operation_evidence(p)
            p.write_text('request_id,session_id,endpoint,t_start,t_end\n')
            with self.assertRaises(EvidenceError):operation_evidence(p)
            p.write_text('request_id,session_id,endpoint,t_start,t_end\na,s,/,0,1\na,s,/,1,2\n')
            with self.assertRaises(EvidenceError):operation_evidence(p)

if __name__=='__main__':unittest.main()
