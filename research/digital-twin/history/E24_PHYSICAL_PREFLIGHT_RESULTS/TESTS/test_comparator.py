import sys,unittest,json,csv,math
from pathlib import Path
from collections import deque
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'SIMULATOR_COMPARISON'))
import comparator as c
class ComparatorTests(unittest.TestCase):
 def test_authoritative_custody(self):c.load();c.custody()
 def test_exact_nine_factorials(self):
  registry,_=c.load()
  with (ROOT/'INPUT/E19_exact_factorial.csv').open(encoding='utf-8-sig') as f:refs=list(csv.DictReader(f))
  self.assertEqual(len(refs),9)
  for ref in refs:
   for f,cu in [(1,1),(2,1),(1,2),(2,2)]:
    ready=dict.fromkeys(registry['services'],1);ready.update(frontend=f,currencyservice=cu)
    self.assertAlmostEqual(c.predict_capacity(ref['scenario'],ready)['capacity'],float(ref[f'c{f}{cu}']),places=9)
 def sample(self):
  registry,_=c.load();ready=dict.fromkeys(registry['services'],1);p=c.predict_capacity('original',ready);p.update(window_start=0,window_end=30,trace_sha256='a'*64)
  r=dict(metric='completed_http_operations',quality_pass=True,count=600,window_start=0,window_end=30,trace_sha256='a'*64,ready=ready)
  conversion=dict(source_unit='http_operation',target_unit='client_equivalent',factor=.5,uncertainty_relative=.1,evidence_path='TESTS/test_comparator.py',evidence_sha256=c.sha(Path(__file__).read_bytes()))
  return r,p,conversion
 def test_explicit_conversion(self):
  r,p,v=self.sample();self.assertEqual(c.compare_physical(r,p,v)['observed_client_equivalent_rps'],10)
 def test_fail_closed_measurement(self):
  for mutation in ['unit','quality','window','trace','replica','nan','hash','missing']:
   r,p,v=self.sample()
   if mutation=='unit':v['source_unit']='session'
   if mutation=='quality':r['quality_pass']=False
   if mutation=='window':p['window_end']=31
   if mutation=='trace':r['trace_sha256']='c'*64
   if mutation=='replica':r['ready']={}
   if mutation=='nan':r['count']=math.nan
   if mutation=='hash':v['evidence_sha256']=''
   if mutation=='missing':v=None
   with self.assertRaises(ValueError):c.compare_physical(r,p,v)
 def test_full_configuration_required(self):
  with self.assertRaises(ValueError):c.predict_capacity('original',{'frontend':1,'currencyservice':1})
 def test_accepted_source_analytic(self):
  legacy,corrected=c.custody()
  for q,rate,capacity,expected in [(0,20,10,5000),(100,0,10,5000),(50,0,10,1250),(0,5,10,0)]:
   outputs=[]
   for source in [legacy,corrected]:
    ns=dict(np=np,DT=10.,LAG={'fixture':np.array([1.])},LIMIT=np.full(11,capacity),IDLE=np.zeros(11),WORK=np.ones(11),REQUEST=np.ones(11),QCOEF=np.array([0.]),QUEUE_GAIN=1.,POD_BUDGET=18,SI={'redis-cart':9},qos_features=lambda rate,ready:np.zeros(1),sensors=lambda *args:(np.zeros(1),np.zeros(1),np.zeros(11)))
    exec(source,ns);obj=ns['ReducedCore'].__new__(ns['ReducedCore']);obj.family='fixture';obj.time=0.;obj.bin=0;obj.lag=np.array([[rate]]);obj.ready=np.ones(11,int);obj.desired=obj.ready.copy();obj.physical=obj.ready.copy();obj.transitions=[];obj.backlog=q;obj.total_arrived=q;obj.total_done=0.;obj.rate40=deque(maxlen=4);obj.cpu40=deque(maxlen=4);obj.history=deque(maxlen=18);obj.edges=deque(maxlen=18);obj.prev_rps=np.zeros(11)
    outputs.append(obj.advance_bin())
   self.assertAlmostEqual(outputs[1]['queue_wait_proxy_ms'],expected)
   for field in ['completed','backlog','cost','backlog_area']:self.assertAlmostEqual(outputs[0][field],outputs[1][field])
if __name__=='__main__':unittest.main()
