import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import pandas as pd

from research.analyze_expanded_dynamics_results import (
    ResultsContractError,
    analyze_results,
)


def _prediction_rows(disagree=False):
    rows = []
    samples = [
        ("s1", "trace-a", "stable_no_action", 1.0, 1.5, 1.2, 1.1),
        ("s2", "trace-b", "upstep", 2.0, 2.4, 2.2, 2.1),
        ("s3", "trace-c", "downstep", 3.0, 3.5, 3.2, 3.1),
        ("s4", "trace-d", "joint_action", 4.0, 4.5, 4.3, 4.2),
    ]
    for sample, trace, cohort, actual, persistence, load, action in samples:
        for model, prediction in (
            ("persistence", persistence),
            ("load_history", load),
            ("action_response", action),
            ("local_interpolation", action),
        ):
            if model == "local_interpolation" and sample == "s1":
                prediction = -0.2
            rows.append({
                "sample_id": sample,
                "target_id": "cpu_cores",
                "service": "frontend",
                "model": model,
                "fold_id": 0,
                "execution_id": "exec-" + sample,
                "workload_trace_group": trace,
                "scenario": "nhpp",
                "elapsed_sec": 30,
                "evaluation_cohort": cohort,
                "actual": actual + (1 if disagree and model == "action_response" else 0),
                "persistence_value": persistence,
                "raw_prediction": prediction,
                "transform": "log1p",
                "target_unit": "cores",
                "lookup_supported": model == "local_interpolation" and sample == "s1",
                "lookup_support_count": 1 if sample == "s1" else 0,
                "lookup_nearest_distance": 0.1 if sample == "s1" else None,
                "conditional_action_effect_raw": (
                    0.2 if model == "action_response" else None
                ),
                "sealed_TEST_opened": False,
            })
    return pd.DataFrame(rows)


def _write_bundle(path, disagree=False, sealed_test=False, empty_matched=False):
    support = pd.DataFrame([
        {
            "service": service,
            "from_replicas": before,
            "to_replicas": after,
            "direction": direction,
            "service_command_events": 3,
            "action_group_count": 2,
            "execution_count": 3,
            "workload_trace_group_count": 2,
            "joint_action_group_count": int(joint),
            "split_counts": {"train": 1, "validation": 2, "control": 0},
            "definitive_budget_violation_observable": False,
            "budget_validity": "unknown_incomplete_inventory",
        }
        for service, before, after, direction, joint in (
            ("frontend", 1, 2, "up", True),
            ("cartservice", 2, 1, "down", False),
        )
    ])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("export_manifest.json", json.dumps({
            "mandatory_status": "COMPLETED",
            "PPO_training": False,
            "sealed_TEST_opened": sealed_test,
        }))
        archive.writestr("dynamics_report.json", json.dumps({
            "schema": "expanded-dynamics-kaggle-results-v1",
            "status": "COMPLETED",
            "primary_fit_population": "D1 TRAIN study + D1 VALIDATION lịch sử",
            "primary_execution_count": 19,
            "primary_trace_group_count": 12,
            "source_panel_manifest_sha256": "a" * 64,
            "action_effect_sign": {"matched_rows": 0 if empty_matched else 1},
            "measurement_semantics": {
                "test_opened": False,
                "historical_validation_is_independent_confirmation": False,
            },
        }))
        archive.writestr("rollout_diagnostics.json", json.dumps({
            "autonomous_action_rollout_executed": False,
            "candidate_models_authorized_for_PPO_environment": False,
        }))
        archive.writestr(
            "out_of_fold_predictions.csv",
            _prediction_rows(disagree=disagree).to_csv(index=False),
        )
        archive.writestr("action_support_by_service.csv", support.to_csv(index=False))
        archive.writestr("action_vs_load_uncertainty.csv", pd.DataFrame([{
            "target_id": "cpu_cores",
            "evaluation_cohort": "stable_no_action",
            "paired_sample_count": 1,
            "trace_group_count": 1,
            "mean_load_minus_action_absolute_error": 0.1,
            "cluster_bootstrap_95pct_low": -0.1,
            "cluster_bootstrap_95pct_high": None,
            "bootstrap_replicates": 1000,
        }]).to_csv(index=False))
        archive.writestr("matched_effect_signs.csv", "\n" if empty_matched else pd.DataFrame([{
            "service": "frontend",
            "delta_replicas": 1,
            "effect_sign_match": True,
            "workload_trace_group": "trace-a",
        }]).to_csv(index=False))


class ExpandedDynamicsResultsAnalysisTests(unittest.TestCase):
    def test_analyzes_zip_and_exports_paired_action_and_support_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "results.zip"
            _write_bundle(archive)
            output = root / "analysis"
            result = analyze_results(archive, output)
            self.assertEqual(result["schema"], "expanded-dynamics-results-analysis-v1")
            contribution = result["model_contribution"]["by_target_service_cohort"]
            self.assertEqual(len(contribution), 4)
            self.assertTrue(all(
                row["action_residual_vs_load_direct_delta_mae"] <= 0
                for row in contribution
            ))
            frontend_support = next(
                row for row in result["action_support_by_service"]
                if row["service"] == "frontend"
            )
            self.assertEqual(frontend_support["action_group_count"], 2)
            frontend_lookup = next(
                row for row in result["lookup_coverage"]
                if row["service"] == "frontend"
                and row["evaluation_cohort"] == "stable_no_action"
            )
            self.assertEqual(frontend_lookup["supported_samples"], 1)
            self.assertEqual(
                result["case_coverage"]["upstep"]["sample_count"], 1
            )
            self.assertEqual(
                result["case_coverage"]["downstep"]["sample_count"], 1
            )
            self.assertEqual(
                result["case_coverage"]["joint_action"]["sample_count"], 1
            )
            physical_violation = next(
                row for row in result["physical_domain_diagnostics"]
                if row["model"] == "local_interpolation"
            )
            self.assertEqual(physical_violation["raw_domain_violation_count"], 1)
            self.assertEqual(
                result["action_information"]["matched_effect_signs"][0]
                ["sign_agreement_fraction"],
                1.0,
            )
            self.assertIsNone(
                result["action_information"]["uncertainty_rows"][0]
                ["cluster_bootstrap_95pct_high"]
            )
            self.assertTrue((output / "analysis_report.json").is_file())
            self.assertTrue((output / "paired_errors_by_trace_group.csv").is_file())

    def test_rejects_inconsistent_primary_population_and_sealed_test_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "results.zip"
            _write_bundle(archive, disagree=True)
            with self.assertRaises(ResultsContractError):
                analyze_results(archive)

            invalid = Path(temp) / "invalid.zip"
            _write_bundle(invalid, sealed_test=True)
            with self.assertRaises(ResultsContractError):
                analyze_results(invalid)

    def test_shared_sample_ids_across_services_and_empty_matched_file(self):
        from research.analyze_expanded_dynamics_results import _validate_predictions
        first = _prediction_rows()
        second = first.copy()
        second["service"] = "cartservice"
        second["actual"] += 5
        frame = _validate_predictions(pd.concat([first, second], ignore_index=True))
        self.assertEqual(len(frame), 32)
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "results.zip"
            _write_bundle(archive, empty_matched=True)
            report = analyze_results(archive)
            self.assertEqual(report["action_information"]["matched_effect_signs"], [])

    def test_malformed_nonempty_matched_effect_is_rejected(self):
        from research.analyze_expanded_dynamics_results import _matched_effect_summary
        with self.assertRaises(ResultsContractError):
            _matched_effect_summary(pd.DataFrame([{"service": "frontend"}]))

    def test_paired_errors_and_lookup_use_identical_finite_samples(self):
        from research.analyze_expanded_dynamics_results import (
            _lookup_coverage, _paired_error_table, _validate_predictions,
        )
        frame = _prediction_rows()
        frame.loc[(frame.sample_id == "upstep-0") & (frame.model == "action_response"),
                  "raw_prediction"] = float("nan")
        frame = _validate_predictions(frame)
        pairs = _paired_error_table(frame)
        up = pairs.loc[pairs.evaluation_cohort == "upstep"].iloc[0]
        self.assertEqual(up["persistence_n"], 1)
        self.assertEqual(up["load_history_n"], 1)
        self.assertEqual(up["action_response_n"], 1)
        lookup = _lookup_coverage(frame)
        up_lookup = lookup.loc[lookup.evaluation_cohort == "upstep"].iloc[0]
        self.assertEqual(up_lookup["identical_supported_population_count"], 0)
        self.assertTrue(all(v is None for v in up_lookup["supported_population_mae"].values()))


if __name__ == "__main__":
    unittest.main()
