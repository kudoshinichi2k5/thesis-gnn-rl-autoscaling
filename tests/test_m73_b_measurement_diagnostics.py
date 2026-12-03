"""M7.3-B report must preserve split protection and missingness."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'))
from m73_b_train_valid_measurement_diagnostics import audit, audit_one, discover


def fixture(root, split, *, missing=False):
    p=root/split;p.mkdir()
    (p/'replay_report.json').write_text(json.dumps({'split':split,'run_id':'fixture-'+split}))
    nodes=[dict(start_sec=0,end_sec=10,service='frontend',
                sim_invocations_per_second_NOT_JAEGER='5',
                real_Jaeger_sampled_span_rate='' if missing else '1',
                sim_stage_p95_ms_NOT_JAEGER='100',real_Jaeger_span_latency_p95_ms='50',
                sim_cpu_cores_40s='0.5',real_cpu_cores='0.6',
                sim_ready_replicas='1',real_available_replicas='1',
                sim_mem_mib='',sim_net_rx_kBps='',sim_net_tx_kBps='',
                dl_10x3_ready='False')]
    edges=[dict(start_sec=0,end_sec=10,source='frontend',target='currencyservice',
                real_Jaeger_sampled_call_rate='0',sim_caller_callee_count='',
                sim_edge_latency_p95_ms='',parity_valid='False',
                declared_stage_starts_DIAGNOSTIC_NOT_JAEGER='2')]
    for name,data in [('observation_windows.csv',nodes),('real_edge_telemetry_separate_domain.csv',edges)]:
        with (p/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    return p


class MeasurementDiagnosticsTests(unittest.TestCase):
    def test_run_level_report_never_approves_training(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            t=fixture(root,'train');v=fixture(root,'validation')
            d=audit(t,v)
            self.assertFalse(d['ppo_105d_training_authorized'])
            self.assertFalse(d['sampling_probability_identified'])
            self.assertEqual(d['train']['services']['frontend']['stage_over_jaeger_rate_ratio_DESCRIPTIVE_NOT_SAMPLING']['median'],5)
            self.assertEqual(d['valid']['edges']['frontend->currencyservice']['stage_over_sampled_edge_rate_DESCRIPTIVE_NOT_SAMPLING']['n'],0)
            self.assertEqual(d['train']['services']['frontend']['mem_available_bins'],0)

    def test_missing_is_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            v=fixture(Path(tmp),'validation',missing=True)
            r=audit_one(v,'validation')
            self.assertEqual(r['services']['frontend']['jaeger_missing_bins'],1)
            self.assertEqual(r['services']['frontend']['jaeger_zero_bins'],0)
            self.assertIsNone(r['services']['frontend']['stage_over_jaeger_rate_ratio_DESCRIPTIVE_NOT_SAMPLING']['median'])

    def test_edge_count_to_rate_unit_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=fixture(Path(tmp),'train')
            fp=t/'real_edge_telemetry_separate_domain.csv'
            text=fp.read_text().replace('currencyservice,0,', 'currencyservice,2,')
            fp.write_text(text)
            got=audit_one(t,'train')['edges']['frontend->currencyservice']
            # Two declared stage starts in a 10s bin -> 0.2 stage starts/s,
            # not 2 starts/s. Compared to 2 observed sampled spans/s -> 0.1.
            self.assertAlmostEqual(got['stage_over_sampled_edge_rate_DESCRIPTIVE_NOT_SAMPLING']['median'],0.1)

    def test_sealed_test_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=fixture(Path(tmp),'train')
            with self.assertRaises(PermissionError):audit_one(t,'validation')
            (t/'replay_report.json').write_text(json.dumps({'split':'test'}))
            with self.assertRaises(PermissionError):audit_one(t,'train')

    def test_duplicate_bin_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=fixture(Path(tmp),'train')
            fp=t/'observation_windows.csv'
            text=fp.read_text();fp.write_text(text+text.splitlines()[-1]+'\n')
            with self.assertRaisesRegex(ValueError,'Duplicate node bin'):
                audit_one(t,'train')

    def test_discover_ignores_test_and_non_replay_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fixture(root,'train');fixture(root,'validation')
            self.assertEqual(len(discover(root)),2)
            (root/'train'/'replay_report.json').write_text(json.dumps({'split':'test'}))
            self.assertEqual(len(discover(root)),1)

if __name__=='__main__':unittest.main()
