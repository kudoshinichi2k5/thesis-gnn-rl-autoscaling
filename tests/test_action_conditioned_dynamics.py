import unittest

import numpy as np

from research.fit_action_conditioned_dynamics import (
    _simulated_source_replica_vector,
    _source_replica_vector,
    feature_row,
    fit_ridge,
    predict_ridge,
    read_d1_train,
    serialize_ridge_models,
    TARGETS,
    validate_phase_boundaries,
    support_rows,
)


class ActionConditionedDynamicsTests(unittest.TestCase):
    def test_ridge_imputes_missing_features_and_predicts_finite_values(self):
        x = np.asarray([[0.0], [1.0], [2.0], [3.0], [np.nan], [5.0]])
        y = np.asarray([1.0, 3.0, 5.0, 7.0, 9.0, 11.0])
        model = fit_ridge(x, y, alpha=0.01)
        prediction = predict_ridge(model, np.asarray([[4.0], [np.nan]]))
        self.assertTrue(np.all(np.isfinite(prediction)))
        self.assertAlmostEqual(float(prediction[0]), 9.0, delta=0.2)

    def test_serialized_ridge_model_names_missingness_features(self):
        fitted = {
            ("held-out", "ridge_history", "target_cpu_cores_mean"): {
                "feature_names": ["load", "replicas"],
                "model": {
                    "medians": np.zeros(2),
                    "means": np.zeros(4),
                    "scales": np.ones(4),
                    "beta": np.zeros(5),
                    "y_mean": 1.0,
                    "y_scale": 2.0,
                },
            },
            ("held-out", "persistence", "target_cpu_cores_mean"): None,
        }
        payload = serialize_ridge_models(
            fitted,
            [{"run_id": "held-out"}, {"run_id": "fit-run"}],
        )
        model = payload["models"][0]
        self.assertEqual(
            model["expanded_feature_names"],
            [
                "load", "replicas",
                "load__missing_indicator", "replicas__missing_indicator",
            ],
        )
        self.assertEqual(len(model["expanded_feature_names"]), len(model["x_means"]))
        self.assertEqual(
            len(model["expanded_feature_names"]) + 1,
            len(model["standardized_coefficients_with_intercept"]),
        )
        self.assertEqual(payload["parameterless_persistence_baseline_count"], 1)

    def test_future_outcome_changes_do_not_change_feature_vector(self):
        command = {
            "command_epoch": 100.0,
            "elapsed_at_command_sec": 90.0,
            "service": "frontend",
            "from_desired": 1.0,
            "from_ready": 1.0,
            "to_desired": 2.0,
            "delta_replicas": 1.0,
            "transition_is_one_step": "True",
            "readiness_observed": "True",
            "background_replicas_before": {
                "frontend": 1, "cartservice": 1, "currencyservice": 1,
                "productcatalogservice": 1, "recommendationservice": 1,
            },
        }
        source = {
            "phase_end_epoch": 100.0,
            "designed_frontend_rps_mean": 50.0,
            "trace_designed_frontend_rps_mean": 50.0,
            **{metric: 1.0 for metric in (
                "target_cpu_cores_mean", "target_cpu_throttle_ratio_mean",
                "client_starts_per_sec", "client_start_cohort_p95_ms",
                "client_interval_mean_concurrency", "frontend_cpu_cores_mean",
                "frontend_cpu_throttle_ratio_mean", "target_sampled_server_p95_ms_mean",
            )},
        }
        target = {
            "phase_end_epoch": 110.0,
            "designed_frontend_rps_mean": 55.0,
            "trace_designed_frontend_rps_mean": 55.0,
            **{metric: 2.0 for metric in TARGETS},
        }
        sample = {
            "source": source, "target": target, "command": command,
            "source_phase": "pre_action_30s", "scenario": "nhpp",
            "service": "frontend", "run_id": "fixture",
        }
        original = feature_row(sample, action_conditioned=True)
        changed_target = dict(target)
        changed_target["client_start_cohort_p95_ms"] = 99999.0
        changed_target["target_cpu_cores_mean"] = 999.0
        changed = feature_row(
            {**sample, "target": changed_target},
            action_conditioned=True,
        )
        self.assertEqual(original, changed)

    def test_recursive_replica_state_uses_supported_startup_bound_not_observed_ready(self):
        command = {
            "command_epoch": 10.0,
            "service": "frontend",
            "delta_replicas": 1,
            "to_desired": 2,
            "action_index": 0,
        }
        startup = {
            "frontend": {"execution_count": 3, "observed_upper_bound_sec": 30.0},
        }
        at_command = {
            "source": {"phase_end_epoch": 10.0},
            "command": command,
        }
        at_25 = {
            "source": {"phase_end_epoch": 25.0},
            "command": command,
        }
        at_45 = {
            "source": {"phase_end_epoch": 45.0},
            "command": command,
        }
        initial = {
            "frontend": 1, "cartservice": 1, "currencyservice": 1,
            "productcatalogservice": 1, "recommendationservice": 1,
        }
        run_commands = [command]
        self.assertEqual(
            _simulated_source_replica_vector(at_command, run_commands, initial, startup)[0]["frontend"],
            1.0,
        )
        desired, ready, pending = _simulated_source_replica_vector(
            at_25, run_commands, initial, startup
        )
        self.assertEqual((desired["frontend"], ready["frontend"], pending["frontend"]), (2.0, 1.0, 1.0))
        desired, ready, pending = _simulated_source_replica_vector(
            at_45, run_commands, initial, startup
        )
        self.assertEqual((desired["frontend"], ready["frontend"], pending["frontend"]), (2.0, 2.0, 0.0))

    def test_scale_down_ready_state_remains_unsupported(self):
        command = {
            "service": "frontend",
            "from_desired": 3.0,
            "from_ready": 3.0,
            "to_desired": 1.0,
            "delta_replicas": -2.0,
            "background_replicas_before": {
                "frontend": 3, "cartservice": 1, "currencyservice": 1,
                "productcatalogservice": 1, "recommendationservice": 1,
            },
            "readiness_observed": "False",
        }
        sample = {"command": command, "source_phase": "post_ready_0_30s"}
        _, ready, _ = _source_replica_vector(sample)
        self.assertTrue(np.isnan(ready["frontend"]))

    def test_actual_d1_train_phase_contract_and_boundaries(self):
        phases, commands, _ = read_d1_train()
        report = validate_phase_boundaries(phases, commands)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["executions_checked"], 11)
        self.assertEqual(report["phase_groups_checked"], 33)
        self.assertEqual(
            report["workload_trace_validation"]["phase_intervals_covered"], 132
        )
        support = {
            (row["service"], row["from_replicas"], row["to_replicas"]):
            row["train_execution_count"]
            for row in support_rows(commands)
        }
        for service in (
            "frontend", "cartservice", "currencyservice",
            "productcatalogservice", "recommendationservice",
        ):
            self.assertEqual(support[(service, 2, 1)], 0)
            self.assertEqual(support[(service, 3, 2)], 0)


if __name__ == "__main__":
    unittest.main()
