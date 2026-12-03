import csv,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'SOURCE'))
import measurement as m
class Measurement(unittest.TestCase):
 def test_raw_counter_preserved(self):
  r=m.collect('http://mock','thesis',0,10,fetch=lambda u:{'status':'success','data':{'result':[{'metric':{'container':'istio-proxy'},'values':[[1,'2']]}]}})
  self.assertIn('throttled_periods_raw',r['series']);self.assertFalse(r['missing'])
 def test_missing_not_zero(self):
  r=m.collect('http://mock','thesis',0,10,fetch=lambda u:{'status':'success','data':{'result':[]}});self.assertFalse(r['series']);self.assertTrue(r['missing'])
 def test_nonfinite(self):
  with self.assertRaises(ValueError):m.finite('nan')
 def test_ingestion(self):
  with tempfile.TemporaryDirectory() as d:
   def write(name,rs):
    with (Path(d)/name).open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=rs[0]);w.writeheader();w.writerows(rs)
   req=dict(request_id='1',t_start=1,t_end=2,status=200,error='',latency_ms=1000,censored_at='',endpoint='/')
   write('client_requests.csv',[req]);write('sessions.csv',[dict(session_id='s1',actual_start_ts=1,lag_ms=2,outcome='completed',censored_at='')]);write('in_flight.csv',[dict(requests_started=1,requests_completed=1,requests_in_flight=0,sessions_in_flight=0)])
   r=m.ingest(d,0,10,max_concurrency=10);self.assertTrue(r['quality_pass']);self.assertEqual(r['metrics']['throughput'],.1)
   write('client_requests.csv',[req,req])
   with self.assertRaisesRegex(ValueError,'duplicate'):m.ingest(d,0,10,max_concurrency=10)
if __name__=='__main__':unittest.main()
