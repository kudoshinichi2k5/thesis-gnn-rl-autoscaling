import copy
import importlib.util
import unittest
from pathlib import Path


HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location("shadow", HERE / "shadow_controller.py")
shadow = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shadow)


def fixture():
    desired = {service: 1 for service in shadow.SERVICES}
    return {
        "schema": shadow.SCHEMA,
        "telemetry_observed_at_epoch": {
            key: 100 for key in shadow.TIMESTAMP_KEYS
        },
        "forecast_horizon_sec": 60,
        "forecast_observed_at_epoch": 100,
        "checkpoint_sha256": shadow.APPROVED_CHECKPOINT_SHA256,
        "cpu_population_mapping_verified": True,
        "desired": desired,
        "ready": dict(desired),
        "physical": dict(desired),
        "pending": {service: 0 for service in shadow.SERVICES},
        "terminating": {service: 0 for service in shadow.SERVICES},
        "forecast_cpu_cores": {
            service: (0.09 if service == "frontend" else 0.01)
            for service in shadow.CONTROLLED
        },
        "cpu_request_cores": {service: 0.1 for service in shadow.CONTROLLED},
        "cpu_throttle_ratio": {service: 0.0 for service in shadow.CONTROLLED},
        "cooldown_ticks": {service: 0 for service in shadow.CONTROLLED},
    }


class ShadowControllerTests(unittest.TestCase):
    def test_full_inventory_admits_one_display_only_scale_up(self):
        value = fixture()
        original = copy.deepcopy(value)
        result = shadow.recommend(value, now=105)
        self.assertEqual(result["action"], "RECOMMEND")
        self.assertEqual(result["action_disposition"], "DISPLAY_ONLY")
        self.assertEqual(result["proposed_replicas"]["frontend"], 2)
        self.assertEqual(result["projected_physical_pods_including_redis"], 12)
        self.assertFalse(result["mutates_cluster"])
        self.assertEqual(result["rollback_contract"]["baseline_desired_replicas"],
                         original["desired"])
        self.assertFalse(result["rollback_contract"]["live_rollback_enabled"])
        self.assertEqual(value, original)

    def test_binds_verified_frozen_forecast_to_snapshot_without_mutation(self):
        snapshot = fixture()
        inference = {
            "schema": "gatgru-shadow-serving-v1",
            "mode": "SHADOW",
            "mutates_cluster": False,
            "checkpoint_sha256": shadow.APPROVED_CHECKPOINT_SHA256,
            "observed_at_epoch": 100.0,
            "inference_computed_at_epoch": 104.0,
            "observation_age_sec": 4.0,
            "forecast_horizon_sec": [30, 60],
            "forecasts": {
                60: {
                    "cpu_cores": {
                        service: (0.09 if service == "frontend" else 0.01)
                        for service in shadow.SERVICES
                    }
                }
            },
        }
        original_timestamps = dict(snapshot["telemetry_observed_at_epoch"])
        bound = shadow.bind_verified_forecast(snapshot, inference)
        self.assertEqual(bound["telemetry_observed_at_epoch"]["forecast"], 104.0)
        self.assertEqual(bound["forecast_cpu_cores"]["frontend"], 0.09)
        self.assertEqual(snapshot["telemetry_observed_at_epoch"], original_timestamps)
        self.assertEqual(shadow.recommend(bound, now=105)["action"], "RECOMMEND")
        inference["checkpoint_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            shadow.bind_verified_forecast(snapshot, inference)

    def test_stale_missing_service_and_missing_timestamp_fail_closed(self):
        value = fixture()
        value["telemetry_observed_at_epoch"]["forecast"] = 80
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "STALE_FORECAST_TELEMETRY")
        value = fixture()
        value["forecast_observed_at_epoch"] = 84
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "STALE_FORECAST_OBSERVATION")
        value = fixture()
        del value["physical"]["redis-cart"]
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "INCOMPLETE_PHYSICAL_INVENTORY")
        value = fixture()
        del value["forecast_cpu_cores"]["frontend"]
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "INCOMPLETE_OR_INVALID_CPU_FORECAST")
        value = fixture()
        del value["telemetry_observed_at_epoch"]["cpu_throttle"]
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "MISSING_TELEMETRY_TIMESTAMPS")

    def test_transitions_cooldown_unverified_population_and_throttle_hold(self):
        value = fixture()
        value["desired"]["frontend"] = 2
        value["pending"]["frontend"] = 1
        value["physical"]["frontend"] = 2
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "POD_TRANSITION_IN_PROGRESS")
        value = fixture()
        value["physical"]["frontend"] = 2
        value["terminating"]["frontend"] = 1
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "POD_TRANSITION_IN_PROGRESS")
        value = fixture()
        value["cooldown_ticks"]["frontend"] = 1
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "NO_REPLICA_CHANGE")
        value = fixture()
        value["cpu_population_mapping_verified"] = False
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "CPU_POPULATION_MAPPING_UNVERIFIED")
        value = fixture()
        value["cpu_throttle_ratio"]["frontend"] = 0.01
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "CPU_THROTTLING_OBSERVED")

    def test_budget_includes_starting_and_terminating_pods_and_redis(self):
        value = fixture()
        value["desired"]["adservice"] = 7
        value["ready"]["adservice"] = 7
        value["physical"]["adservice"] = 7
        self.assertEqual(sum(value["physical"].values()), 17)
        self.assertEqual(shadow.recommend(value, now=105)["reason"], "PHYSICAL_BUDGET")

    def test_rejects_joint_recommendation_and_returns_no_mutation_rollback_contract(self):
        value = fixture()
        original_desired = dict(value["desired"])
        value["forecast_cpu_cores"] = {
            service: 0.09 for service in shadow.CONTROLLED
        }
        result = shadow.recommend(value, now=105)
        self.assertEqual(result["action"], "HOLD")
        self.assertEqual(result["action_disposition"], "REJECTED")
        self.assertEqual(result["reason"], "PROPOSAL_REJECTED_UNSUPPORTED_JOINT_ACTION")
        self.assertFalse(result["mutates_cluster"])
        self.assertFalse(result["rollback_contract"]["live_rollback_enabled"])
        self.assertEqual(
            result["rollback_contract"]["baseline_desired_replicas"],
            original_desired,
        )

    def test_scoped_shadow_selects_only_one_eligible_service(self):
        value = fixture()
        value["forecast_cpu_cores"]["cartservice"] = 0.2
        result = shadow.recommend(value, now=105, scope="restricted-multi-service")
        self.assertEqual(result["scope"], "restricted-multi-service")
        self.assertEqual(result["action_delta"], {"cartservice": 1})
        self.assertEqual(result["proposed_replicas"]["cartservice"], 2)
        self.assertEqual(result["proposed_replicas"]["frontend"], 1)
        self.assertFalse(result["mutates_cluster"])
        result = shadow.recommend(value, now=105, scope="frontend-only")
        self.assertEqual(result["action_delta"], {"frontend": 1})
        self.assertEqual(result["proposed_replicas"]["cartservice"], 1)

    def test_scoped_shadow_preserves_budget_freshness_and_no_downscale(self):
        value = fixture()
        value["telemetry_observed_at_epoch"]["forecast"] = 80
        self.assertEqual(shadow.recommend(value, now=105, scope="frontend-only")["reason"],
                         "STALE_FORECAST_TELEMETRY")
        value = fixture()
        value["desired"]["adservice"] = value["ready"]["adservice"] = value["physical"]["adservice"] = 7
        self.assertEqual(shadow.recommend(value, now=105, scope="frontend-only")["reason"],
                         "PHYSICAL_BUDGET")
        value = fixture()
        value["desired"]["frontend"] = value["ready"]["frontend"] = value["physical"]["frontend"] = 2
        value["forecast_cpu_cores"]["frontend"] = 0.01
        self.assertEqual(shadow.recommend(value, now=105, scope="frontend-only")["action"], "HOLD")
        with self.assertRaises(ValueError):
            shadow.recommend(value, now=105, scope="not-a-scope")

    def test_scoped_shadow_respects_matching_replica_ceiling(self):
        value = fixture()
        value["desired"]["cartservice"] = value["ready"]["cartservice"] = value["physical"]["cartservice"] = 3
        result = shadow.recommend(value, now=105, scope="frontend-only", max_replicas=2)
        self.assertEqual(result["action_delta"], {"frontend": 1})
        value["desired"]["frontend"] = value["ready"]["frontend"] = value["physical"]["frontend"] = 2
        self.assertEqual(shadow.recommend(value, now=105, scope="frontend-only",
                                          max_replicas=2)["action"], "HOLD")
        value["desired"]["frontend"] = value["ready"]["frontend"] = value["physical"]["frontend"] = 3
        self.assertEqual(shadow.recommend(value, now=105, scope="frontend-only",
                                          max_replicas=2)["reason"], "CONTROLLED_REPLICA_BOUND_EXCEEDED")

    def test_rejects_joint_scale_down_and_multi_step_proposals(self):
        desired = {service: 1 for service in shadow.SERVICES}
        physical = dict(desired)
        for proposed in (
            {service: 2 for service in shadow.CONTROLLED},
            {**{service: 1 for service in shadow.CONTROLLED}, "frontend": 0},
            {**{service: 1 for service in shadow.CONTROLLED}, "frontend": 3},
        ):
            accepted, reason = shadow.validate_proposal(
                {"action": "RECOMMEND", "mutates_cluster": False,
                 "proposed_replicas": proposed,
                 "projected_physical_pods_including_redis": 12},
                desired=desired, physical=physical,
            )
            self.assertFalse(accepted)
            self.assertIn(reason, {
                "INVALID_TARGET_REPLICAS",
                "UNSUPPORTED_JOINT_ACTION",
                "UNSUPPORTED_ACTION_STEP_OR_DOWNSCALE",
            })
        accepted, reason = shadow.validate_proposal(
            {"action": "SCALE_NOW", "mutates_cluster": False},
            desired=desired, physical=physical,
        )
        self.assertFalse(accepted)
        self.assertEqual(reason, "UNKNOWN_PROPOSAL_ACTION")
        desired["frontend"] = 3
        physical["frontend"] = 3
        accepted, reason = shadow.validate_proposal(
            {"action": "RECOMMEND", "mutates_cluster": False,
             "proposed_replicas": {**{s: 1 for s in shadow.CONTROLLED}, "frontend": 4},
             "projected_physical_pods_including_redis": 14},
            desired=desired, physical=physical,
        )
        self.assertFalse(accepted)
        self.assertEqual(reason, "INVALID_TARGET_REPLICAS")

    def test_unapproved_model_and_over_budget_inventory_hold(self):
        value = fixture()
        value["checkpoint_sha256"] = "0" * 64
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "UNAPPROVED_CHECKPOINT")
        value = fixture()
        value["physical"]["adservice"] = 8
        value["desired"]["adservice"] = 8
        value["ready"]["adservice"] = 8
        self.assertEqual(shadow.recommend(value, now=105)["reason"],
                         "CURRENT_PHYSICAL_BUDGET_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
