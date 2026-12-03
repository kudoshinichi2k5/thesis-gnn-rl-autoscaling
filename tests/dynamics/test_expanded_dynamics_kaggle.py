import json
import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.expanded_dynamics_kaggle import (
    ACTION_SERVICES,
    _add_causal_features,
    _classify_cohort,
    _grouped_folds,
    decode_target,
    encode_target,
    run_experiment,
)


class ExpandedDynamicsContractTests(unittest.TestCase):
    def test_log1p_round_trip_keeps_raw_negative_prediction_visible(self):
        encoded = encode_target([0.0, 3.0], "log1p")
        raw = decode_target(encoded, "log1p")
        out_of_domain = decode_target([-0.5], "log1p")

        np.testing.assert_allclose(raw, [0.0, 3.0])
        self.assertLess(out_of_domain[0], 0.0)
        with self.assertRaisesRegex(ValueError, "negative"):
            encode_target([-0.1], "log1p")

    def test_logit_transform_handles_boundary_labels_without_unbounded_outputs(self):
        encoded = encode_target([0.0, 0.5, 1.0], "logit")
        decoded = decode_target(encoded, "logit")

        self.assertTrue(np.all(np.isfinite(decoded)))
        self.assertTrue(np.all((decoded > 0.0) & (decoded < 1.0)))
        with self.assertRaisesRegex(ValueError, "in \\[0, 1\\]"):
            encode_target([1.01], "logit")

    def test_cohorts_separate_direct_joint_action_from_adjacent_period(self):
        joint = type("Row", (), {
            "timestamp_epoch": 100.0,
            "action_events_json": json.dumps([{
                "epoch": 101.0,
                "delta_replicas": 1,
                "changed_service_count": 3,
            }]),
        })()
        stable_window_near_action = type("Row", (), {
            "timestamp_epoch": 120.0,
            "action_events_json": "[]",
        })()

        self.assertEqual(_classify_cohort(joint, 10.0), "joint_action")
        self.assertEqual(
            _classify_cohort(stable_window_near_action, 10.0, (101.0,)),
            "action_adjacent",
        )

    def test_grouped_folds_never_split_shared_trace_executions(self):
        rows = [
            {
                "execution_id": f"run-{index}",
                "workload_trace_group": f"trace-{index // 2}",
            }
            for index in range(12)
        ]

        folds = _grouped_folds(pd.DataFrame(rows), fold_count=5)

        self.assertEqual(len(folds), 12)
        for index in range(0, 12, 2):
            self.assertEqual(folds[f"run-{index}"], folds[f"run-{index + 1}"])

    def test_action_feature_builder_keeps_full_vector_and_load_per_ready(self):
        row = {
            "execution_id": "run-1",
            "workload_trace_group": "trace-1",
            "timestamp_epoch": 100.0,
            "step_sec": 10.0,
            "action_events_json": json.dumps([{
                "epoch": 103.0,
                "service": "frontend",
                "delta_replicas": 1,
                "changed_service_count": 1,
            }]),
            "previous_10s_client_starts": 20,
            "previous_10s_client_completions": 18,
            "previous_30s_client_starts": 50,
            "previous_30s_client_completions": 48,
            "previous_30s_client_p95_ms": 200.0,
            "pre_decision_requests_in_flight": 3,
            "designed_rps_previous_10s": 2.0,
            "action_delta_frontend": 1,
            "current_cpu_cores_frontend": 0.3,
            "current_cpu_throttle_ratio_frontend": 0.1,
        }
        for service in ACTION_SERVICES:
            row.setdefault(f"current_desired_{service}", 1)
            row.setdefault(f"current_ready_{service}", 1)
            row.setdefault(f"current_pending_{service}", 0)
            row.setdefault(f"action_delta_{service}", 0)
        row["action_delta_frontend"] = 1
        frame = pd.DataFrame([row])

        result, base_features, action_features = _add_causal_features(
            frame,
            task="resource",
            target_service="frontend",
            include_action=True,
        )

        self.assertIn("top_level_operations_per_ready_replica_frontend", base_features)
        self.assertIn("background_action_delta_sum", action_features)
        self.assertIn("focal_action_pending_interaction", action_features)
        self.assertEqual(
            result.loc[0, "top_level_operations_per_ready_replica_frontend"], 20.0
        )
        self.assertEqual(result.loc[0, "evaluation_cohort"], "upstep")

    def test_runner_refuses_model_fitting_outside_verified_kaggle_notebook(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Kaggle-only"):
                run_experiment("unused-panel", "unused-output")


if __name__ == "__main__":
    unittest.main()
