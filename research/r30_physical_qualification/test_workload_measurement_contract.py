"""Offline contract tests; no cluster or workload launch."""
import sys
import json
import tempfile
import time
import os
import csv
from unittest.mock import patch
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "load-testing"))
import workload_measurement_contract as contract
from r30_remote_backend import RemoteBackend
import integrated_pipeline as r30
import r30_remote_runner as runner


class LagContractTests(unittest.TestCase):
    def test_dispatch_lag_and_worker_delay_are_separate(self):
        self.assertAlmostEqual(contract.dispatch_lag_ms(10.05, 8, 2), 50)

    def test_cumulative_max_and_rolling_p99_differ(self):
        rows = [{"session_id": f"s{i}", "scheduled_ts": 100 + i,
                 "dispatch_ts": 100 + i, "actual_start_ts": 100 + i,
                 "lag_ms": 136 if i == 19 else 6,
                 "worker_start_lag_ms": 136 if i == 19 else 6}
                for i in range(20)]
        status = contract.lag_status(rows, 120, 30, 20)
        self.assertEqual(status["cumulative_max_ms"], 136)
        self.assertEqual(status["cumulative_max_row"]["session_id"], "s19")
        self.assertEqual(status["rolling_p99_ms"], 6)
        self.assertEqual(status["rolling_count"], 20)

    def test_rolling_p99_requires_minimum_sample_count(self):
        rows = [{"session_id": "old", "dispatch_ts": 50, "lag_ms": 500},
                {"session_id": "new", "dispatch_ts": 100, "lag_ms": 5}]
        status = contract.lag_status(rows, 100, 30, 20)
        self.assertEqual(status["cumulative_max_ms"], 500)
        self.assertEqual(status["rolling_count"], 1)
        self.assertIsNone(status["rolling_p99_ms"])

    def test_controller_preserves_max_trigger_with_rolling_p99_context(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "attempt").mkdir()
            (root / "attempt/remote_status.jsonl").write_text("{}\n")
            backend = RemoteBackend.__new__(RemoteBackend)
            backend.root = root
            backend.started = time.time() - 60
            backend.m = {"safety": {"max_progress_age_seconds": 15,
                                    "max_p95_ms": 5000, "max_error_fraction": .05,
                                    "max_scheduler_lag_ms": 100}}
            lag = {"cumulative_max_ms": 136, "rolling_p99_ms": 6,
                   "cumulative_max_row": {"session_id": "s19", "lag_ms": 136}}
            backend.status = lambda attempt: {
                "checked_epoch": time.time(), "owner_alive": True, "final_exists": False,
                "health": {"observed_epoch": time.time(), "status": "RUNNING",
                           "recorder_error": None, "driver_exceptions": 0, "dropped": 0},
                "recent_p95_ms": 200, "recent_error_fraction": 0,
                "max_scheduler_lag_ms": 136, "lag_contract": lag}
            with self.assertRaisesRegex(r30.GateError, "remote_safety_lag"):
                backend.health("attempt")
            trigger = json.loads((root / "attempt/safety_trigger.json").read_text())
            self.assertEqual(trigger["guard_class"], "trace_fidelity")
            self.assertEqual(trigger["lag_contract"]["rolling_p99_ms"], 6)
            self.assertEqual(trigger["lag_contract"]["cumulative_max_row"]["session_id"], "s19")

    def test_verified_terminal_health_after_final_receipt_is_not_abort(self):
        backend = RemoteBackend.__new__(RemoteBackend)
        backend.started = time.time() - 60
        backend.m = {"safety": {"max_progress_age_seconds": 15,
                                "max_p95_ms": 5000, "max_error_fraction": .05,
                                "max_scheduler_lag_ms": 100}}
        backend.status = lambda attempt: {
            "checked_epoch": time.time(), "owner_alive": False, "final_exists": True,
            "health": {"observed_epoch": time.time(), "status": "STOPPED_VERIFIED",
                       "recorder_closed": True, "recorder_error": None,
                       "driver_exceptions": 0, "dropped": 0},
            "recent_p95_ms": 200, "recent_error_fraction": 0,
            "max_scheduler_lag_ms": 77, "lag_contract": None}
        backend.health("completed")

    def test_remote_runner_reads_live_dispatch_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "owner.json").write_text(json.dumps({"nonce": "n", "uid": 1000}))
            now = time.time()
            (folder / "latest_health.json").write_text(json.dumps({"observed_epoch": now}))
            with (folder / "dispatch_events.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["session_id", "scheduled_ts",
                                                            "dispatch_ts", "lag_ms", "dropped"])
                writer.writeheader()
                for i in range(20):
                    writer.writerow({"session_id": f"s{i}", "scheduled_ts": now - 10,
                                     "dispatch_ts": now - 10, "lag_ms": 136 if i == 19 else 6,
                                     "dropped": 0})
            with patch.object(runner, "owned_alive", return_value=True), \
                 patch.object(runner.os, "getuid", return_value=1000, create=True):
                status = runner.status_owned(folder, "n")
            self.assertEqual(status["max_scheduler_lag_ms"], 136)
            self.assertEqual(status["lag_contract"]["rolling_p99_ms"], 6)
            self.assertEqual(status["lag_contract"]["cumulative_max_row"]["session_id"], "s19")


if __name__ == "__main__": unittest.main()
