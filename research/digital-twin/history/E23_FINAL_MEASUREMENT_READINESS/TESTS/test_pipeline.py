import copy,csv,json,tempfile,unittest
from pathlib import Path
from test_executor import fixture,Mock,Executor,digest
from measurement import ingest
from factorial_analysis import analyze

class Pipeline(unittest.TestCase):
 def test_four_arm_raw_to_factorial(self):
  with tempfile.TemporaryDirectory() as tmp:
   m,auth,base,s=fixture(tmp)
   names=['frontend','currencyservice','adservice','cartservice','checkoutservice','emailservice','paymentservice','productcatalogservice','recommendationservice','shippingservice','redis-cart']
   for n in names:
    if n not in s['deployments']:
     d=copy.deepcopy(s['deployments']['adservice']);d['metadata']['uid']='uid-'+n;d['spec']['template']['metadata']['labels']['app']=n;d['spec']['template']['spec']['containers'][0]['name']=n;s['deployments'][n]=d
   from campaign_executor import fingerprint
   m.update(services=names,baseline={n:1 for n in names},deployment_uids={n:'uid-'+n for n in names},pod_budget=20,template_fingerprint=fingerprint(s,names))
   m['arms']=[dict(base,arm_id=f'f{f}c{c}',frontend=f,currencyservice=c) for f,c in [(1,1),(2,1),(1,2),(2,2)]]
   m['initial_state_hash']=digest({'baseline':{k:v for k,v in m['baseline'].items() if k not in ['frontend','currencyservice']},'template_fingerprint':m['template_fingerprint']})
   auth['manifest_sha256']=digest(m)
   class RawMock(Mock):
    def receipt(self,attempt):
     directory=Path(tmp)/attempt;directory.mkdir();n={ (1,1):10,(2,1):12,(1,2):13,(2,2):16}[(self.arm['frontend'],self.arm['currencyservice'])]
     def put(name,rows):
      with (directory/name).open('w',newline='') as file:w=csv.DictWriter(file,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
     put('client_requests.csv',[dict(request_id=str(i),t_start=.1,t_end=1,status=200,error='',latency_ms=900,censored_at='',endpoint='/') for i in range(n)])
     put('sessions.csv',[dict(session_id='s',actual_start_ts=.1,lag_ms=1,outcome='completed',censored_at='')]);put('in_flight.csv',[dict(requests_started=n,requests_completed=n,requests_in_flight=0,sessions_in_flight=0)])
     result=ingest(directory,0,2,max_concurrency=100);result['failed_count']=len(result['violations']);return dict(result,attempt_id=attempt,trace_hash=self.arm['trace_hash'],elapsed_seconds=2)
   backend=RawMock(s);backend.s['deployments']['redis-cart']['metadata']['uid']='uid-redis-cart';backend.sync();m['template_fingerprint']=fingerprint(backend.s,names);m['initial_state_hash']=digest({'baseline':{k:v for k,v in m['baseline'].items() if k not in ['frontend','currencyservice']},'template_fingerprint':m['template_fingerprint']});auth['manifest_sha256']=digest(m);e=Executor(m,auth,backend,Path(tmp)/'output',backend.sleep,lambda:backend.t)
   receipts=[e.run_arm(a) for a in m['arms']];result=analyze(receipts,manifest=m)
   self.assertTrue(result['registry_bound']);self.assertEqual(result['blocks'],1)
   throughput=next(x for x in result['effects'] if x['metric']=='throughput');self.assertEqual(throughput['interaction'],.5)
   self.assertEqual(backend.s['deployments']['redis-cart']['spec']['replicas'],1)
   self.assertTrue(all(x['status']=='COMPLETED' for x in e.state['attempts']))
   out=Path(__file__).resolve().parents[1]/'TEST_RESULTS';out.mkdir(exist_ok=True)
   (out/'mock_pipeline.json').write_text(json.dumps({'classification':'SYNTHETIC_MOCK','arms':4,'services':11,'raw_ingestion':True,'registry_bound':True,'interaction':.5,'restored':True},indent=2))
if __name__=='__main__':unittest.main()
