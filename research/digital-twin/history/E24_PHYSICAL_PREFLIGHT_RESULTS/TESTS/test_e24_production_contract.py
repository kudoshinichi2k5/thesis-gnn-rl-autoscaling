"""Offline supervisor tests. No kubectl, SSH, workload or Prometheus calls."""
import csv,json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(os.environ.get('E23_ROOT',Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(ROOT/'SOURCE'))
from campaign_executor import SubprocessBackend
from measurement import ingest

def write_csv(folder,name,rows):
    with (folder/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def make_population(folder,base=0):
    requests=[]
    for i,(begin,end) in enumerate([(100,310),(400,401),(899,901)]):
        requests.append(dict(request_id=str(i),session_id='s',t_start=base+begin,t_end=base+end,status=200,error='',latency_ms=(end-begin)*1000,censored_at='',endpoint='/'))
    write_csv(folder,'client_requests.csv',requests)
    write_csv(folder,'sessions.csv',[dict(session_id='s',actual_start_ts=base+100,lag_ms=1,outcome='completed',censored_at='')])
    write_csv(folder,'in_flight.csv',[dict(requests_started=3,requests_completed=3,requests_in_flight=0,sessions_in_flight=0)])

class ProductionContract(unittest.TestCase):
    def test_receipt_ingestion_contract(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); folder=root/'attempt'; folder.mkdir(); base=time.time()-1021
            make_population(folder,base)
            (folder/'receipt.json').write_text(json.dumps(dict(start_epoch=base,end_epoch=base+900,drain_seconds=120,attempt_id='attempt',trace_hash='fixture')))
            backend=SubprocessBackend.__new__(SubprocessBackend)
            backend.root=root; backend.started=base; backend.active_arm=dict(duration_seconds=900,steady_start_seconds=300)
            backend.m=dict(drain_seconds=120,safety=dict(max_scheduler_lag_ms=100,max_concurrency=10,max_metric_age_seconds=10),prometheus='http://never-called.invalid',namespace='thesis',required_metrics=[])
            with patch('measurement.collect',return_value={'series':{},'missing':{}}):
                r=backend.receipt('attempt')
            self.assertEqual(r['failed_count'],0)
            self.assertEqual(r['http_error_count'],0)
            self.assertEqual(r['censored_count'],0)
    def test_window_populations(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);make_population(p)
            r=ingest(p,0,1020,max_concurrency=10,measurement_start=300,measurement_end=900,arrival_stop=900,drain_end=1020)
            self.assertTrue(r['quality_pass'])
            self.assertAlmostEqual(r['metrics']['throughput'],2/600)
            self.assertEqual(r['metrics']['p95_ms'],2000)
            self.assertEqual(r['censored_count'],0)
if __name__=='__main__':unittest.main(verbosity=2)
