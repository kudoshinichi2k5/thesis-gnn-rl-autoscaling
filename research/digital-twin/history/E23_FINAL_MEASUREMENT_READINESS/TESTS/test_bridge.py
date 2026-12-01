import json,sys,tempfile,unittest,csv
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'SOURCE'))
import workload_bridge as b
class Bridge(unittest.TestCase):
 def test_registered_trace(self):
  sys.path.insert(0,str(b.P/'native'));from d3_locust_adapter import build_trace_from_registration
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'trace.json';x=build_trace_from_registration('nhpp',22,10,.5);p.write_text(json.dumps(x));b.validate_trace(p,'nhpp',22,10,.5)
   x['events']=[];p.write_text(json.dumps(x))
   with self.assertRaises(ValueError):b.validate_trace(p,'nhpp',22,10,.5)
 def test_health_failure(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'latest_health.json').write_text(json.dumps({'status':'FAILED'}))
   with self.assertRaises(ValueError):b.progress(p,'a')
 def test_progress_population(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'latest_health.json').write_text(json.dumps(dict(status='RUNNING',observed_epoch=100,dropped=1)))
   (p/'sessions.csv').write_text('lag_ms\n20\n');(p/'client_requests.csv').write_text('t_end,censored_at,latency_ms,error,status\n99,,12,,200\n')
   x=b.progress(p,'a');self.assertEqual(x['dropped_arrivals'],1);self.assertEqual(x['p95_ms'],12)
if __name__=='__main__':unittest.main()
