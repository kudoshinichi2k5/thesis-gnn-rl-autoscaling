import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
import audit_d1_feature_contract_v2 as audit


class D1FeatureContractAuditTests(unittest.TestCase):
    def test_report_does_not_assume_sampling_probability(self):
        report = audit.build_report()
        self.assertIsNone(report["runs"][0]["rps_in_contract"]["sampling_probability_assumed"])
        self.assertIn("rps_in", report["recommended_smallest_defensible_set"]["blocked_until_evidence"])

    def test_raw_contract_has_cpu_replicas_and_edges(self):
        report = audit.build_report()
        for run in report["runs"]:
            self.assertTrue(run["cpu"]["present"])
            self.assertTrue(run["replicas"]["present"])
            self.assertTrue(run["edge_events"]["call_count_present"])


if __name__ == "__main__":
    unittest.main()
