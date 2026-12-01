import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'SOURCE'))
from factorial_analysis import analyze,EvidenceError
def fixture(seed=1,block='b'):
 return [dict(block_id=block,family='nhpp',seed=seed,load_level=.5,arm_id=f'{block}-{f}{c}',attempt_id=f'{block}-{f}{c}-1',retry_of=None,selected=True,status='COMPLETED',authorized=True,quality_pass=True,trace_hash='a'*64,initial_state_hash='b'*64,frontend=f,currencyservice=c,censored_count=0,failed_count=0,metrics=dict(throughput=3*f+2*c+f*c,p95_ms=10,error_fraction=0)) for f in (1,2) for c in (1,2)]
class AnalysisTests(unittest.TestCase):
 def test_interaction(self):self.assertEqual(analyze(fixture())['effects'][0]['interaction'],1)
 def test_duplicate_exact(self):
  x=fixture();x.append(copy.deepcopy(x[-1]));self.assertRaises(EvidenceError,analyze,x)
 def test_duplicate_new_attempt(self):
  x=fixture();z=copy.deepcopy(x[-1]);z['attempt_id']='bad';z['metrics']['throughput']=100;x.append(z);self.assertRaises(EvidenceError,analyze,x)
 def test_missing(self):self.assertRaises(EvidenceError,analyze,fixture()[:-1])
 def test_nonfinite(self):
  for v in (float('nan'),float('inf'),-1,'1',True):
   x=fixture();x[0]['metrics']['throughput']=v
   with self.subTest(v=v):self.assertRaises(EvidenceError,analyze,x)
 def test_flags(self):
  for k,v in [('status','FAILED'),('authorized',False),('quality_pass',False),('censored_count',1),('failed_count',1),('frontend',3),('seed',-1)]:
   x=fixture();x[0][k]=v
   with self.subTest(k=k):self.assertRaises(EvidenceError,analyze,x)
 def test_identity(self):
  for k,v in [('trace_hash','c'*64),('initial_state_hash','c'*64),('load_level',1),('family','pareto'),('seed',2)]:
   x=fixture();x[0][k]=v
   with self.subTest(k=k):self.assertRaises(EvidenceError,analyze,x)
 def test_explicit_retry(self):
  x=fixture();old=copy.deepcopy(x[0]);old.update(selected=False,status='FAILED',quality_pass=False,exclusion_reason='telemetry_missing',retry_authorization_id='retry-registration-1');x[0]['attempt_id']='retry';x[0]['retry_of']=old['attempt_id'];x.append(old)
  self.assertEqual(analyze(x)['selected_rows'],4)
 def test_retry_missing_custody(self):
  x=fixture();old=copy.deepcopy(x[0]);old.update(selected=False,status='FAILED',quality_pass=False);x[0]['attempt_id']='retry';x[0]['retry_of']=old['attempt_id'];x.append(old);self.assertRaises(EvidenceError,analyze,x)
 def test_cherry_pick_completed(self):
  x=fixture();old=copy.deepcopy(x[0]);old.update(selected=False,exclusion_reason='prefer_other',retry_authorization_id='x');x[0]['attempt_id']='retry';x[0]['retry_of']=old['attempt_id'];x.append(old);self.assertRaises(EvidenceError,analyze,x)
 def test_cluster_uncertainty(self):
  x=fixture(1,'a')+fixture(2,'b');result=analyze(x);self.assertTrue(all(s['bootstrap95'] is None for s in result['summary']))
  result=analyze(x+fixture(3,'c'),bootstrap=100);self.assertTrue(all(s['n_independent_seeds']==3 and s['bootstrap95'] is not None for s in result['summary']))
 def test_repeated_seed_not_independent(self):
  result=analyze(fixture(1,'a')+fixture(1,'b'));self.assertTrue(all(s['n_independent_seeds']==1 for s in result['summary']))
 def test_registered_hash_binding(self):
  rows=fixture();manifest=dict(initial_state_hash='b'*64,arms=copy.deepcopy(rows))
  self.assertTrue(analyze(rows,manifest=manifest)['registry_bound'])
  for r in rows:r['trace_hash']='c'*64
  self.assertRaises(EvidenceError,analyze,rows,manifest=manifest)
 def test_http_errors_are_outcome(self):
  rows=fixture();rows[0]['metrics']['error_fraction']=.02
  self.assertEqual(analyze(rows)['selected_rows'],4)
if __name__=='__main__':unittest.main()
