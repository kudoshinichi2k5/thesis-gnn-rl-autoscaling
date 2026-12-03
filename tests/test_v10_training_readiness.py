import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))

from v10_environment_repair.training_readiness import (  # noqa: E402
    EDGE_FEATURES,
    NODE_FEATURES,
    evaluate,
)


class V10TrainingReadinessTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "uses_frozen_gat_actual_prediction": True,
            "forecast_receives_action_conditioned_history": True,
            "policy_training_performed": False,
            "training_timesteps": 0,
        }
        self.features = pd.DataFrame(
            [
                {
                    "kind": kind,
                    "feature": feature,
                    "zero_fraction": 1.0 if feature in {
                        "mem_mib", "net_rx_kBps", "net_tx_kBps"
                    } else 0.0,
                }
                for kind, names in (("node", NODE_FEATURES), ("edge", EDGE_FEATURES))
                for feature in names
            ]
        )
        self.paired = pd.DataFrame(
            [
                {
                    "family": family,
                    "decision": decision,
                    "max_edge_feature_delta": 0.0 if family != "pareto" else 0.1,
                    "max_gat_forecast_delta": 0.01,
                }
                for family in ("nhpp", "mmpp", "onoff", "pareto")
                for decision in range(3)
            ]
        )

    def test_feature_mismatch_keeps_main_ppo_blocked(self):
        result = evaluate(self.report, self.features, self.paired)
        self.assertEqual(result["decision"], "DO_NOT_TRAIN_MAIN_PREDICTIVE_PPO")
        for feature in ("mem_mib", "net_rx_kBps", "net_tx_kBps"):
            self.assertTrue(
                any(feature in issue for issue in result["blocking_findings"])
            )
        self.assertTrue(result["structural_closed_loop_verified"])

    def test_missing_action_conditioned_forecast_is_blocking(self):
        self.report["forecast_receives_action_conditioned_history"] = False
        result = evaluate(self.report, self.features, self.paired)
        self.assertTrue(
            any("action-conditioned history" in issue
                for issue in result["blocking_findings"])
        )
        self.assertFalse(result["structural_closed_loop_verified"])

    def test_missing_diagnostic_schema_fails_explicitly(self):
        with self.assertRaisesRegex(ValueError, "feature diagnostics require columns"):
            evaluate(self.report, pd.DataFrame(), self.paired)


if __name__ == "__main__":
    unittest.main()
