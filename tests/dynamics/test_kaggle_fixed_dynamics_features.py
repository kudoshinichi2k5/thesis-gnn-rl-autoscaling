import json
import unittest

import pandas as pd

from research.kaggle_fixed_dynamics import (
    COMMON_LOAD,
    _add_action_timing_features,
    _resource_eligible_mask,
    _with_evaluation_cohort,
)


class ActionTimingFeatureTests(unittest.TestCase):
    def test_exact_action_offset_is_added_and_no_action_remains_missing(self):
        frame = pd.DataFrame([
            {
                "timestamp_epoch": 100.0,
                "step_sec": 10.0,
                "action_events_json": json.dumps([
                    {"epoch": 104.25, "service": "frontend"},
                ]),
            },
            {
                "timestamp_epoch": 110.0,
                "step_sec": 10.0,
                "action_events_json": "[]",
            },
        ])

        result = _add_action_timing_features(frame)

        self.assertEqual(result.loc[0, "action_elapsed_sec_frontend"], 4.25)
        self.assertTrue(pd.isna(result.loc[1, "action_elapsed_sec_frontend"]))
        self.assertTrue(pd.isna(result.loc[0, "action_elapsed_sec_currencyservice"]))

    def test_action_outside_fixed_window_fails_closed(self):
        frame = pd.DataFrame([{
            "timestamp_epoch": 100.0,
            "window_end_epoch": 130.0,
            "action_events_json": json.dumps([
                {"epoch": 130.0, "service": "frontend"},
            ]),
        }])

        with self.assertRaisesRegex(ValueError, "outside its fixed-step interval"):
            _add_action_timing_features(frame)

    def test_multiple_same_service_actions_in_window_are_rejected(self):
        frame = pd.DataFrame([{
            "timestamp_epoch": 100.0,
            "step_sec": 10.0,
            "action_events_json": json.dumps([
                {"epoch": 101.0, "service": "frontend"},
                {"epoch": 102.0, "service": "frontend"},
            ]),
        }])

        with self.assertRaisesRegex(ValueError, "multiple frontend actions"):
            _add_action_timing_features(frame)

    def test_completion_lag_is_part_of_common_causal_load(self):
        self.assertIn("previous_30s_client_completions", COMMON_LOAD)

    def test_action_adjacent_and_stable_no_action_are_separate(self):
        rows = []
        for index in range(9):
            row = {
                "execution_id": "run-1",
                "elapsed_sec": index * 10,
                "timestamp_epoch": 100.0 + index * 10,
                "step_sec": 10,
                "action_count": 1 if index == 2 else 0,
                "action_events_json": json.dumps(
                    [{"epoch": 120.0, "service": "frontend"}]
                    if index == 2 else []
                ),
            }
            for service in (
                "frontend", "cartservice", "currencyservice",
                "productcatalogservice", "recommendationservice",
            ):
                row[f"current_desired_{service}"] = 1
                row[f"current_ready_{service}"] = 1
                row[f"current_pending_{service}"] = 0
            rows.append(row)

        result = _with_evaluation_cohort(pd.DataFrame(rows))

        self.assertEqual(result.loc[0, "evaluation_cohort"], "stable_no_action")
        self.assertEqual(result.loc[1, "evaluation_cohort"], "stable_no_action")
        self.assertEqual(result.loc[2, "evaluation_cohort"], "action_adjacent")
        self.assertEqual(result.loc[3, "evaluation_cohort"], "action_adjacent")
        self.assertEqual(result.loc[7, "evaluation_cohort"], "action_adjacent")
        self.assertEqual(result.loc[8, "evaluation_cohort"], "stable_no_action")

    def test_resource_models_share_persistence_eligible_population(self):
        frame = pd.DataFrame({
            "next_cpu_cores_frontend": [1.0, 2.0, 3.0, 4.0],
            "current_cpu_cores_frontend": [1.0, None, 3.0, 4.0],
        })

        eligible = _resource_eligible_mask(
            frame, "next_cpu_cores_frontend", "current_cpu_cores_frontend"
        )

        self.assertEqual(eligible.tolist(), [True, False, True, True])


if __name__ == "__main__":
    unittest.main()
