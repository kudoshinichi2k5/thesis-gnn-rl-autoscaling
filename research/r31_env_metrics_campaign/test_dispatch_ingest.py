import csv,importlib.util,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('r31_e24_measurement',ROOT/'research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py')
measurement=importlib.util.module_from_spec(spec);spec.loader.exec_module(measurement)

def write(path, fields, rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

class DispatchIngestTest(unittest.TestCase):
    def test_final_receipt_uses_dispatch_lag_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            write(p/'client_requests.csv',['request_id','session_id','t_start','t_end','latency_ms','status','error','censored_at','endpoint'],
                  [{'request_id':'r1','session_id':'s1','t_start':1,'t_end':2,'latency_ms':1000,'status':200,'error':'','censored_at':'','endpoint':'home'}])
            write(p/'sessions.csv',['session_id','actual_start_ts','lag_ms','outcome'],
                  [{'session_id':'s1','actual_start_ts':1.2,'lag_ms':200,'outcome':'completed'}])
            write(p/'dispatch_events.csv',['session_id','dispatch_ts','lag_ms','dropped'],
                  [{'session_id':'s1','dispatch_ts':1,'lag_ms':5,'dropped':0}])
            write(p/'in_flight.csv',['requests_started','requests_completed','requests_in_flight','sessions_in_flight'],
                  [{'requests_started':1,'requests_completed':1,'requests_in_flight':0,'sessions_in_flight':0}])
            result=measurement.ingest(p,0,10,max_lag_ms=100,max_concurrency=400)
            self.assertTrue(result['quality_pass'])
            self.assertEqual(result['max_scheduler_lag_ms'],5)
            self.assertEqual(result['scheduler_lag_semantics'],'dispatch_monotonic_minus_scheduled_monotonic_ms')
            (p/'dispatch_events.csv').unlink()
            legacy=measurement.ingest(p,0,10,max_lag_ms=100,max_concurrency=400)
            self.assertFalse(legacy['quality_pass'])
            self.assertEqual(legacy['scheduler_lag_semantics'],'legacy_worker_start_ms')

if __name__=='__main__': unittest.main()
