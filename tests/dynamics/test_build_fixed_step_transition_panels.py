import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from research.build_fixed_step_transition_panels import (
    INVENTORY_SERVICES,
    _append_state,
    _action_for_interval,
    _at_or_before,
    _capacity_event_commands,
    _prepare_request_windows,
)


class FixedStepPanelTests(unittest.TestCase):
    def test_action_at_right_boundary_belongs_to_next_interval(self):
        commands = [{
            "command_epoch": 110.0,
            "action_index": 0,
            "service": "frontend",
            "from_desired": 1,
            "from_ready": 1,
            "to_desired": 2,
            "delta_replicas": 1,
            "background_replicas_before": {
                "frontend": 1,
                "cartservice": 1,
                "currencyservice": 1,
                "productcatalogservice": 1,
                "recommendationservice": 1,
            },
        }]

        before, before_events = _action_for_interval(commands, 100.0, 110.0)
        after, after_events = _action_for_interval(commands, 110.0, 120.0)

        self.assertEqual(before["frontend"], 0)
        self.assertEqual(before_events, [])
        self.assertEqual(after["frontend"], 1)
        self.assertEqual(len(after_events), 1)
        self.assertEqual(after_events[0]["from_ready"], 1)
        self.assertEqual(
            after_events[0]["source_desired_vector_before"]["frontend"], 1
        )

    def test_p95_is_missing_below_sample_rule(self):
        requests = [{
            "t_start": "1001",
            "t_end": "1002",
            "censored_at": "",
            "latency_ms": str(index + 1),
            "status": "200",
            "error": "",
        } for index in range(19)]

        _, windows = _prepare_request_windows(requests, 1000.0, 60.0)

        self.assertEqual(windows[0]["start_cohort_latency_n"], 19)
        self.assertIsNone(windows[0]["start_cohort_p95_ms"])
        self.assertFalse(windows[0]["start_cohort_p95_available"])

    def test_observation_at_or_before_does_not_use_future_value(self):
        series = [(10.0, {"ready": 1}), (20.0, {"ready": 2})]

        observation, age = _at_or_before(series, [10.0, 20.0], 19.0, 10.0)

        self.assertEqual(observation["ready"], 1)
        self.assertEqual(age, 9.0)

    def test_previous_thirty_second_completion_is_a_strict_lag(self):
        requests = [
            {
                "t_start": str(1000.0 + offset),
                "t_end": str(1000.5 + offset),
                "censored_at": "",
                "latency_ms": "500",
                "status": "200",
                "error": "",
            }
            for offset in (1, 11, 21, 31)
        ]

        _, windows = _prepare_request_windows(requests, 1000.0, 70.0)

        self.assertEqual(windows[0]["client_completions"], 3)
        self.assertEqual(windows[1]["client_completions"], 1)

    def test_inventory_snapshot_is_preserved_and_missing_redis_stays_unknown(self):
        state = {
            service: {
                "desired": 1,
                "ready": 1,
                "pending": 0,
                "available": 1,
                "total": 1,
            }
            for service in INVENTORY_SERVICES
            if service != "redis-cart"
        }
        row = {}

        _append_state(
            row, "current_", 100.0, [(100.0, state)], [100.0], {}, {}
        )

        self.assertEqual(row["current_ready_frontend"], 1)
        self.assertIn("frontend", json.loads(row["current_capacity_inventory_json"]))
        self.assertFalse(row["current_physical_inventory_complete"])
        self.assertEqual(
            row["current_budget_status"], "unknown_incomplete_inventory"
        )

    def test_capacity_event_parser_preserves_joint_action_and_exact_times(self):
        services = ("frontend", "cartservice")
        before = {
            service: {"desired": 1, "ready": 1, "total": 1}
            for service in services
        }
        target = {"frontend": 2, "cartservice": 2}
        events = [{
            "kind": "action_start",
            "index": 7,
            "epoch": 110.0,
            "before": before,
            "target": target,
        }, {
            "kind": "command",
            "index": 7,
            "service": "frontend",
            "desired": 2,
            "epoch": 111.0,
            "started_epoch": 110.5,
            "completed_epoch": 111.5,
            "stdout": "deployment.apps/frontend scaled",
        }, {
            "kind": "command",
            "index": 7,
            "service": "cartservice",
            "desired": 2,
            "epoch": 112.0,
            "started_epoch": 111.5,
            "completed_epoch": 112.5,
            "stdout": "deployment.apps/cartservice scaled",
        }]
        execution = {
            "cell_id": "run-1",
            "split": "validation",
            "role": "study",
            "scenario": "mmpp",
            "seed": 3,
            "load_multiplier": 1.0,
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "run-1").mkdir()
            (root / "run-1" / "capacity_events.jsonl").write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )
            with patch(
                "research.build_fixed_step_transition_panels.CAMPAIGN_ROOT",
                root,
            ):
                commands, audit = _capacity_event_commands(
                    execution, origin=100.0, duration=2100.0
                )

        self.assertEqual(len(commands), 2)
        self.assertEqual({row["action_group_id"] for row in commands}, {"run-1:7"})
        self.assertTrue(all(row["changed_service_count"] == 2 for row in commands))
        self.assertEqual(commands[0]["action_epoch"], 110.0)
        self.assertEqual(commands[0]["command_epoch"], 111.0)
        self.assertEqual(commands[0]["command_started_epoch"], 110.5)
        self.assertEqual(commands[0]["command_completed_epoch"], 111.5)
        self.assertEqual(audit["action_groups_usable"], 1)
        self.assertEqual(audit["command_events_usable"], 2)

    def test_capacity_event_parser_excludes_command_vector_mismatch(self):
        events = [{
            "kind": "action_start",
            "index": 1,
            "epoch": 110.0,
            "before": {"frontend": {"desired": 1, "ready": 1}},
            "target": {"frontend": 2},
        }, {
            "kind": "command",
            "index": 1,
            "service": "cartservice",
            "desired": 2,
            "epoch": 111.0,
        }]
        execution = {
            "cell_id": "run-1",
            "split": "train",
            "role": "study",
            "scenario": "mmpp",
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "run-1").mkdir()
            (root / "run-1" / "capacity_events.jsonl").write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )
            with patch(
                "research.build_fixed_step_transition_panels.CAMPAIGN_ROOT",
                root,
            ):
                commands, audit = _capacity_event_commands(
                    execution, origin=100.0, duration=2100.0
                )

        self.assertEqual(commands, [])
        self.assertEqual(audit["command_events_recorded"], 1)
        self.assertEqual(audit["command_events_usable"], 0)
        self.assertEqual(
            audit["excluded_action_groups_by_reason"],
            {"command_service_vector_mismatch": 1},
        )


if __name__ == "__main__":
    unittest.main()
