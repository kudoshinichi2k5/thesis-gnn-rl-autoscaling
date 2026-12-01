import importlib.util, json, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
AUDIT=load('audit_10x3','research/audit_10x3_replay_domain.py')
PROBE=load('probe_10x3','research/local-tools/probe_k3s_10x3_sources.py')
HISTORY=load('historical_10x3','research/audit_historical_10x3_coverage.py')
K3S=load('k3s_transition','research/audit_k3s_transition_intervals.py')

class DomainAuditTests(unittest.TestCase):
    def setUp(self):
        self.r=ROOT/'artifacts/local-evidence'/'replay_full'
    def run_audit(self):
        return AUDIT.audit(self.r/'train'/'observation_windows.csv',
            self.r/'train'/'real_edge_telemetry_separate_domain.csv',
            self.r/'valid'/'observation_windows.csv',
            self.r/'valid'/'real_edge_telemetry_separate_domain.csv')
    def test_replay_domains_fail_closed(self):
        r=self.run_audit();self.assertFalse(r['ppo_105d_training_authorized'])
        for s in ('train','valid'):
            self.assertEqual(r[s]['n_services'],11)
            self.assertEqual(r[s]['n_edges'],15)
            self.assertEqual(r[s]['sim_edge_attributed_rows'],0)
            self.assertEqual(r[s]['sim_edge_latency_rows'],0)
            self.assertEqual(r[s]['services']['frontend']['sim_mem_coverage'],0)
    def test_reproduces_recorded_cpu_ready(self):
        r=self.run_audit()
        self.assertAlmostEqual(r['train']['macro_cpu_mae_cores'],0.02768896,places=5)
        self.assertAlmostEqual(r['valid']['macro_cpu_mae_cores'],0.02312598,places=5)
        self.assertAlmostEqual(r['valid']['macro_ready_mae'],0.01174424,places=5)
    def test_missing_is_not_zero(self):
        self.assertIsNone(AUDIT.number(''));self.assertEqual(AUDIT.number('0'),0.)
        self.assertIsNone(AUDIT.number('nan'))
    def test_corrupted_readiness_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'bad.csv'
            p.write_text('dl_10x3_ready\nTrue\n')
            with self.assertRaises(ValueError):AUDIT.read_csv(p,AUDIT.NODE_COLS)
    def test_historical_data_grid_coverage_and_redis_absence(self):
        d=HISTORY.audit(ROOT/'artifacts/local-evidence'/'real_d1'/'train',ROOT/'artifacts/local-evidence'/'real_d1'/'valid')
        self.assertFalse(d['ppo_105d_training_authorized'])
        self.assertEqual(d['runs']['train']['grid_coverage']['redis_cart_server_span_row_count'],0)
        self.assertEqual(d['runs']['valid']['grid_coverage']['cart_to_redis_span_edge_row_count'],0)
        self.assertLess(d['runs']['valid']['grid_coverage']['service_grid_fraction'],0.90)
        self.assertIn('1024',d['feature_mapping']['net_rx_kBps'])
    def test_k3s_transition_intervals_not_point_estimates(self):
        result=K3S.audit(ROOT/'artifacts/local-evidence'/'real_d1'/'train'/'capacity_events.jsonl')
        self.assertEqual(result['action_count'],3)
        self.assertFalse(result['ppo_105d_training_authorized'])
        for item in result['observations']:
            x=item['readiness']['available']
            self.assertTrue(x['interval_censored'])
            self.assertLess(x['lower_exclusive_s'],x['upper_inclusive_s'])
    def test_probe_does_not_certify_though_metrics_present(self):
        def fake(url,endpoint,query,timeout):
            if endpoint=='api/services':return {'data':['frontend','cartservice']}
            return {'status':'success','data':{'result':[{'value':[123,'99']} ]}}
        d=PROBE.probe('http://local:9090','http://local:16686',request=fake)
        self.assertFalse(d['ppo_105d_training_authorized'])
        self.assertTrue(all(v['present'] for v in d['metrics'].values()))
        self.assertTrue(d['jaeger_discovery']['reachable'])
    def test_probe_handles_unavailable_endpoints(self):
        def fail(*a,**kw):raise ConnectionError('no connection')
        d=PROBE.probe('http://127.0.0.1:9090','http://127.0.0.1:16686',request=fail)
        self.assertFalse(d['jaeger_discovery']['reachable'])
        self.assertTrue(all(not v['present'] for v in d['metrics'].values()))

if __name__=='__main__':unittest.main()
