import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.ppo105d_v2.readiness_delay_model import (  # noqa: E402
    fit_train_profile, simulator_maps, evaluate_valid,
)


class ReadinessDelayModelTests(unittest.TestCase):
    def test_train_fit_uses_service_direction_and_pooled_fallback(self):
        rows = [
            {"service": "frontend", "action_category": "UP_PLUS_ONE", "available_stable_hit_lag_lower_s": "20", "available_stable_hit_lag_upper_s": "30"},
            {"service": "frontend", "action_category": "UP_PLUS_ONE", "available_stable_hit_lag_lower_s": "30", "available_stable_hit_lag_upper_s": "40"},
            {"service": "frontend", "action_category": "DOWN_BULK", "available_stable_hit_lag_lower_s": "10", "available_stable_hit_lag_upper_s": "20"},
        ]
        profile = fit_train_profile(rows)
        self.assertEqual(profile["params"]["frontend:UP"]["fit_source"], "service_direction")
        self.assertEqual(profile["params"]["adservice:UP"]["fit_source"], "pooled_direction")
        startup, drain = simulator_maps(profile)
        self.assertGreater(startup["frontend"], 0)
        self.assertGreater(drain["frontend"], 0)

    def test_valid_evaluation_is_labeled_single_run(self):
        profile = fit_train_profile([
            {"service": "frontend", "action_category": "UP_PLUS_ONE", "available_stable_hit_lag_lower_s": "20", "available_stable_hit_lag_upper_s": "30"},
            {"service": "frontend", "action_category": "UP_PLUS_ONE", "available_stable_hit_lag_lower_s": "20", "available_stable_hit_lag_upper_s": "30"},
            {"service": "frontend", "action_category": "DOWN_BULK", "available_stable_hit_lag_lower_s": "10", "available_stable_hit_lag_upper_s": "20"},
        ])
        report = evaluate_valid(profile, [{"service": "frontend", "direction": "UP", "available_interval_midpoint_seconds": 30}])
        self.assertEqual(report["eval_split"], "D1 VALID")
        self.assertEqual(report["events"][0]["support_scope"], "single_VALID_run")


if __name__ == "__main__":
    unittest.main()
