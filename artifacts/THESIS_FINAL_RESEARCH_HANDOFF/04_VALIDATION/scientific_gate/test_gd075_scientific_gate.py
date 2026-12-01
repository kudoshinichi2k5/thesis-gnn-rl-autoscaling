import unittest

from research.ppo105d_v2.scientific_gate import evaluate_scientific_gate


class ScientificGateTests(unittest.TestCase):
    def test_missing_and_attestation_evidence_fail_closed(self):
        report = evaluate_scientific_gate(
            {"split": "D1_VALID", "sealed_test_accessed": False, "attestation_only": True},
            config={"min_channel_coverage": 1.0, "max_forecast_shift_ratio": 1.0},
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["scientific_go"])
        self.assertTrue(any("attestation" in reason for reason in report["reasons"]))

    def test_complete_numeric_evidence_can_pass_only_with_declared_domain(self):
        metrics = {
            "node_coverage_fraction": 1.0, "edge_coverage_fraction": 1.0,
            "forecast_shift_metric": 0.2, "forecast_reference_metric": 1.0,
            "desired_available_alignment_fraction": 1.0,
            "client_p95_response_metric": 0.1, "error_response_metric": 0.01,
            "action_support_fraction": 1.0,
        }
        evidence = {"split": "D1_VALID", "sealed_test_accessed": False,
                    "raw_source_hashed": True, "attestation_only": False,
                    "action_domain": {"enforced": True}, "train_fit_only": True,
                    "metrics": metrics}
        report = evaluate_scientific_gate(evidence, config={"min_channel_coverage": 1.0, "max_forecast_shift_ratio": 1.0})
        self.assertEqual(report["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
