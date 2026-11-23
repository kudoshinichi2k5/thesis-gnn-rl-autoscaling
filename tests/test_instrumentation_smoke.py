import csv
import hashlib
import importlib.util
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "load-testing" / "instrumentation_smoke.py"
SPEC = importlib.util.spec_from_file_location("instrumentation_smoke", MODULE_PATH)
SMOKE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SMOKE)


class InstrumentationSmokeTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(SMOKE.DEFAULT_PLAN.read_text(encoding="utf-8"))
        self.phase = self.plan["phases"][0]

    def test_budget_uses_one_baseline_stability_interval_and_matched_seed(self):
        self.assertEqual(SMOKE.validate_plan(self.plan), 1050)
        self.assertEqual(self.plan["seed"], 2026111901)
        self.assertTrue(self.plan["safety"]["abort_rules"])

    def test_disappeared_pod_without_container_evidence_is_unobserved(self):
        snapshots = [
            {
                "observed_epoch": 1.0,
                "pods": [{
                    "uid": "u1", "name": "frontend-a", "owners": [],
                    "creation_timestamp": "2026-01-01T00:00:00Z",
                    "deletion_timestamp": "2026-01-01T00:01:00Z",
                    "container_statuses": [],
                }],
            },
            {"observed_epoch": 2.0, "pods": []},
        ]
        row = SMOKE.summarize_lifecycle(snapshots)[0]
        self.assertFalse(row["termination_observed"])
        self.assertFalse(row["right_censored"])
        self.assertEqual(
            row["termination_observation_status"],
            "pod_disappeared_without_container_termination_evidence",
        )
        self.assertFalse(row["endpoint_removal_is_drain_proof"])

    def test_pending_to_ready_transition_is_recorded_through_stability(self):
        inventories = [
            self.inventory(10, desired=2, ready=1, physical=2, pending=1,
                           terminating=0, uids=("u1", "u2")),
            self.inventory(12, desired=2, ready=2, physical=2, pending=0,
                           terminating=0, uids=("u1", "u2")),
            self.inventory(14, desired=2, ready=2, physical=2, pending=0,
                           terminating=0, uids=("u1", "u2")),
            self.inventory(15, desired=2, ready=2, physical=2, pending=0,
                           terminating=0, uids=("u1", "u2")),
        ]
        live = _FakeLive(inventories)
        clock = [0.0]

        def fake_json(command):
            if "pods" in command:
                return {"items": live.pod_objects()}
            return {"items": []}

        with patch.object(SMOKE, "_json", side_effect=fake_json), \
             patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(SMOKE.time, "time", side_effect=lambda: live.current["observed_epoch"] if live.current else 10), \
             patch.object(SMOKE.time, "sleep", side_effect=lambda value: clock.__setitem__(0, clock[0] + value)):
            snapshots = []
            result = SMOKE.wait_ready_with_lifecycle(
                SimpleNamespace(), self.plan, self.snapshot(), 2, 2,
                "audit.jsonl", snapshots, live,
            )

        self.assertEqual(result["deployments"]["frontend"]["ready"], 2)
        self.assertEqual(
            [row["deployment_inventory"]["deployments"]["frontend"]["pending"]
             for row in snapshots[:1]],
            [1],
        )
        self.assertTrue(snapshots[0]["pods"][1]["conditions"])
        self.assertEqual(len(snapshots), 4)

    def test_pod_identity_change_restarts_readiness_stability(self):
        inventories = [
            self.inventory(10, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u1",)),
            self.inventory(12, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u2",)),
            self.inventory(14, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u2",)),
            self.inventory(16, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u2",)),
            self.inventory(17, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u2",)),
        ]
        live = _FakeLive(inventories)
        clock = [0.0]

        def fake_json(command):
            if "pods" in command:
                return {"items": live.pod_objects()}
            return {"items": []}

        with patch.object(SMOKE, "_json", side_effect=fake_json), \
             patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(SMOKE.time, "time", side_effect=lambda: live.current["observed_epoch"] if live.current else 10), \
             patch.object(SMOKE.time, "sleep", side_effect=lambda value: clock.__setitem__(0, clock[0] + value)):
            snapshots = []
            SMOKE.wait_ready_with_lifecycle(
                SimpleNamespace(), self.plan, self.snapshot(), 1, 2,
                "audit.jsonl", snapshots, live,
            )

        self.assertEqual(len(snapshots), 5)
        self.assertEqual(
            snapshots[0]["deployment_inventory"]["deployments"]["frontend"]["pod_uids"],
            ["u1"],
        )
        self.assertEqual(
            snapshots[1]["deployment_inventory"]["deployments"]["frontend"]["pod_uids"],
            ["u2"],
        )

    def test_terminating_pod_is_recorded_before_ready_stability(self):
        inventories = [
            self.inventory(20, desired=1, ready=1, physical=2, pending=0,
                           terminating=1, uids=("u1", "u2")),
            self.inventory(22, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u1",)),
            self.inventory(24, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u1",)),
            self.inventory(25, desired=1, ready=1, physical=1, pending=0,
                           terminating=0, uids=("u1",)),
        ]
        live = _FakeLive(inventories)
        clock = [0.0]

        def fake_json(command):
            if "pods" in command:
                return {"items": live.pod_objects()}
            return {"items": []}

        with patch.object(SMOKE, "_json", side_effect=fake_json), \
             patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(SMOKE.time, "time", side_effect=lambda: live.current["observed_epoch"] if live.current else 20), \
             patch.object(SMOKE.time, "sleep", side_effect=lambda value: clock.__setitem__(0, clock[0] + value)):
            snapshots = []
            result = SMOKE.wait_ready_with_lifecycle(
                SimpleNamespace(), self.plan, self.snapshot(), 1, 2,
                "audit.jsonl", snapshots, live,
            )

        self.assertEqual(result["deployments"]["frontend"]["physical"], 1)
        self.assertEqual(
            snapshots[0]["deployment_inventory"]["deployments"]["frontend"]["terminating"],
            1,
        )
        self.assertEqual(len(snapshots), 4)

    def test_slow_api_probe_uses_start_to_start_cadence_without_false_gap_reset(self):
        clock = [0.0]
        base_epoch = 1000.0
        live = _FakeLive([])
        live.current = self.inventory(
            base_epoch, desired=1, ready=1, physical=1, pending=0,
            terminating=0, uids=("u1",),
        )

        def cluster_inventory(_args):
            clock[0] += 2.6
            live.current["observed_epoch"] = base_epoch + clock[0]
            return deepcopy(live.current)

        endpoint_queries = []

        def fake_json(command):
            clock[0] += 0.8
            if "endpointslices.discovery.k8s.io" in command:
                endpoint_queries.append(command)
                return {"items": []}
            return {"items": live.pod_objects()}

        live.cluster_inventory = cluster_inventory
        plan = deepcopy(self.plan)
        plan["timing"].update({
            "poll_sec": 2,
            "readiness_max_observation_gap_sec": 4,
            "readiness_max_observation_age_sec": 10,
            "readiness_max_probe_sec": 10,
        })
        emitted = []
        with patch.object(SMOKE, "_json", side_effect=fake_json), \
             patch.object(SMOKE.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(SMOKE.time, "time", side_effect=lambda: base_epoch + clock[0]), \
             patch.object(SMOKE.time, "sleep", side_effect=lambda value: clock.__setitem__(0, clock[0] + value)):
            result = SMOKE.wait_ready_with_lifecycle(
                SimpleNamespace(), plan, self.snapshot(), 1, 4,
                "audit.jsonl", [], live, emit=emitted.append,
            )

        observations = [row for row in emitted if row["kind"] == "READINESS_OBSERVATION"]
        self.assertEqual(result["deployments"]["frontend"]["ready"], 1)
        self.assertGreaterEqual(len(observations), 3)
        for row in observations:
            self.assertAlmostEqual(row["readiness"]["probe_duration_sec"], 3.4)
        self.assertTrue(all(row["readiness"]["observation_gap_ok"] for row in observations))
        self.assertFalse(any(
            "observation_gap_exceeded" in row["readiness"]["stability_reset_reasons"]
            for row in observations
        ))
        self.assertEqual(len(endpoint_queries), 1)

    def test_full_mocked_acquisition_scales_holds_restores_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "smoke"
            args = SimpleNamespace(
                approve_live=True,
                output=str(output),
                kube_context="test-context",
                namespace="online-boutique",
            )
            live = _FakeLive([])
            live.actions = []
            live.current = self.inventory(
                100, desired=1, ready=1, physical=1, pending=0,
                terminating=0, uids=("u1",),
            )
            live.kubectl_base = lambda _args: ["kubectl"]
            live.admission = lambda *_args, **_kwargs: True
            live.scale_frontend = lambda _args, _plan, _snapshot, target, _audit: (
                live.actions.append(target),
                live.set_replicas(target),
            )
            live.cluster_inventory = lambda _args: deepcopy(live.current)
            live.restore_all = lambda _args, _plan, original, _audit: (
                live.set_replicas(original["deployments"]["frontend"]["desired"]),
                deepcopy(live.current),
            )[1]
            live.current["fresh_after_epoch"] = 101
            live.append_audit = lambda path, event, **fields: _append_audit(
                path, event, **fields
            )
            live.release_executor_lock = lambda _args, name, owner: (
                self.assertEqual(name, "cross-scenario-executor-lock"),
                self.assertTrue(owner),
            )

            def fake_lifecycle(_args, _live, inventory=None):
                return _lifecycle_for(inventory or live.current)

            def fake_wait(_args, _plan, _snapshot, _target, _stable, _audit, snapshots, _live):
                inventory = deepcopy(live.current)
                snapshots.append(fake_lifecycle(None, None, inventory))
                return inventory

            def fake_phase(_args, _plan, phase, _root, _baseline, _snapshots,
                           _audit, _live, _safety_state, _istio_status):
                return {
                    "trace_identity": "a" * 64,
                    "session_conservation": {"planned": 1, "started": 1},
                    "phase": phase["name"],
                }

            preflight = {
                "status": "PASS",
                "smoke_code_sha256": "b" * 64,
                "istio_telemetry_preflight": "UNAVAILABLE",
            }
            with patch.object(SMOKE, "lifecycle_snapshot", side_effect=fake_lifecycle), \
                 patch.object(SMOKE, "wait_ready_with_lifecycle", side_effect=fake_wait), \
                 patch.object(SMOKE, "run_phase", side_effect=fake_phase), \
                 patch.object(SMOKE.subprocess, "run"):
                reports = SMOKE.execute(args, self.plan, live, preflight)

            self.assertEqual(live.actions, [1, 2, 1])
            self.assertEqual(len(reports), 3)
            status = json.loads((output / "run_status.json").read_text())
            self.assertEqual(status["status"], "COMPLETED")
            self.assertTrue(status["restore_verified"])
            self.assertTrue(status["executor_lock_released"])

    def test_valid_raw_artifacts_keep_jaeger_and_istio_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_valid_artifacts(root)
            report = SMOKE.validate_phase_artifacts(
                root, self.plan, self.phase, istio_status="UNAVAILABLE"
            )
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["istio_request_counters_and_histograms_collected"])
        self.assertIn("Jaeger sampled spans", report["jaeger_trace_availability"]["source"])
        self.assertTrue(report["client_operations"]["session_arrivals_are_a_separate_population"])
        self.assertEqual(report["session_conservation"]["planned"], 1)

    def test_invalid_session_conservation_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_valid_artifacts(root)
            driver_path = root / "driver_report.json"
            driver = json.loads(driver_path.read_text())
            driver["dropped"] = 1
            driver_path.write_text(json.dumps(driver))
            with self.assertRaisesRegex(ValueError, "conservation"):
                SMOKE.validate_phase_artifacts(root, self.plan, self.phase)

    def test_missing_raw_cpu_metric_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_valid_artifacts(root)
            with (root / "node_metrics.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["timestamp", "service", "cpu_cores"])
                writer.writeheader()
                writer.writerow({"timestamp": 1000, "service": "frontend", "cpu_cores": 1})
            with self.assertRaisesRegex(ValueError, "missing fields"):
                SMOKE.validate_phase_artifacts(root, self.plan, self.phase)

    def inventory(self, epoch, desired, ready, physical, pending, terminating, uids):
        return {
            "observed_epoch": epoch,
            "context": "test-context",
            "namespace": "online-boutique",
            "physical_total": physical,
            "hpa_count": 0,
            "competing_scalers": [],
            "deployments": {
                "frontend": {
                    "uid": "deployment-uid",
                    "resource_version": str(epoch),
                    "template_sha256": "template",
                    "ownership_sha256": "ownership",
                    "desired": desired,
                    "ready": ready,
                    "physical": physical,
                    "pending": pending,
                    "terminating": terminating,
                    "pod_uids": list(uids),
                },
            },
        }

    def snapshot(self):
        return {
            "deployments": {
                "frontend": {
                    "uid": "deployment-uid",
                    "template_sha256": "template",
                    "ownership_sha256": "ownership",
                    "desired": 1,
                },
            },
        }

    def write_valid_artifacts(self, root):
        schemas = {
            "client_requests.csv": [
                "session_id", "endpoint", "t_start", "t_end", "status",
                "latency_ms", "redirect_count", "error", "request_id", "method",
                "redirect_chain", "censored_at",
            ],
            "sessions.csv": [
                "session_id", "scheduled_ts", "actual_start_ts", "planned_size",
                "actual_size", "end_ts", "dropped", "kind", "source",
                "planned_requests", "lag_ms", "outcome", "driver_error", "censored_at",
            ],
            "in_flight.csv": [
                "timestamp", "elapsed_sec", "sessions_started", "sessions_completed",
                "driver_exceptions", "sessions_in_flight", "requests_started",
                "requests_completed", "requests_in_flight",
            ],
            "node_metrics.csv": [
                "timestamp", "service", "cpu_cores", "cpu_throttle_ratio",
                "replicas", "replicas_desired",
            ],
            "cpu_counter_10s.csv": [
                "timestamp", "series_id", "service", "cpu_seconds_total",
            ],
            "service_metrics.csv": [
                "timestamp", "service", "request_count", "error_count",
                "latency_p95_ms",
            ],
            "edge_metrics.csv": [
                "timestamp", "source", "target", "call_count", "error_count",
                "latency_p50_ms", "latency_p95_ms",
            ],
            "jaeger_server_spans.csv": [
                "timestamp", "bucket_timestamp", "service", "latency_ms", "error",
                "operation", "trace_id", "span_id", "end_timestamp", "endpoint",
                "effective_service_latency_ms",
            ],
            "arrival_trace.csv": ["t", "kind", "source", "size", "state"],
        }
        rows = {
            "client_requests.csv": [{
                "session_id": "session-1", "endpoint": "/", "t_start": 1001,
                "t_end": 1002, "status": 200, "latency_ms": 100,
                "redirect_count": 0, "error": "", "request_id": "request-1",
                "method": "GET", "redirect_chain": "[]", "censored_at": "",
            }],
            "sessions.csv": [{
                "session_id": "session-1", "scheduled_ts": 1001,
                "actual_start_ts": 1001, "planned_size": 1, "actual_size": 1,
                "end_ts": 1002, "dropped": 0, "kind": "session", "source": 0,
                "planned_requests": 1, "lag_ms": 0, "outcome": "completed",
                "driver_error": "", "censored_at": "",
            }],
            "in_flight.csv": [{
                "timestamp": 1002, "elapsed_sec": 1, "sessions_started": 1,
                "sessions_completed": 1, "driver_exceptions": 0,
                "sessions_in_flight": 0, "requests_started": 1,
                "requests_completed": 1, "requests_in_flight": 0,
            }],
            "node_metrics.csv": [{
                "timestamp": 1000, "service": "frontend", "cpu_cores": 0.1,
                "cpu_throttle_ratio": 0, "replicas": 1, "replicas_desired": 1,
            }],
            "cpu_counter_10s.csv": [{
                "timestamp": 1000, "series_id": "frontend", "service": "frontend",
                "cpu_seconds_total": 1,
            }],
            "service_metrics.csv": [{
                "timestamp": 1000, "service": "frontend", "request_count": 1,
                "error_count": 0, "latency_p95_ms": 100,
            }],
            "edge_metrics.csv": [{
                "timestamp": 1000, "source": "frontend", "target": "cartservice",
                "call_count": 1, "error_count": 0, "latency_p50_ms": 1,
                "latency_p95_ms": 2,
            }],
            "jaeger_server_spans.csv": [{
                "timestamp": 1000, "bucket_timestamp": 1000, "service": "frontend",
                "latency_ms": 10, "error": 0, "operation": "GET /",
                "trace_id": "trace-1", "span_id": "span-1",
                "end_timestamp": 1000.01, "endpoint": "/", "effective_service_latency_ms": 10,
            }],
            "arrival_trace.csv": [{
                "t": 0, "kind": "session", "source": 0, "size": 1, "state": "steady",
            }],
        }
        for name, fields in schemas.items():
            with (root / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows[name])

        trace_hash = hashlib.sha256((root / "arrival_trace.csv").read_bytes()).hexdigest()
        identity = "a" * 64
        abort_rules = self.plan["safety"]["abort_rules"]
        (root / "driver_report.json").write_text(json.dumps({
            "scenario": self.plan["scenario"], "seed": self.plan["seed"],
            "duration": self.phase["duration_sec"], "trace_start_epoch": 1000.25,
            "trace_events_total": 1, "planned": 1, "started": 1, "dropped": 0,
            "completed": 1, "failed": 0, "unfinished": 0,
            "execution_logging_error": None,
        }))
        (root / "driver_started.json").write_text(json.dumps({
            "scenario": self.plan["scenario"], "seed": self.plan["seed"],
            "trace_start_epoch": 1000.25, "trace_sha256": identity,
        }))
        (root / "trace_meta.json").write_text(json.dumps({
            "trace_sha256": identity, "n_events": 1,
        }))
        (root / "meta.json").write_text(json.dumps({
            "scenario": self.plan["scenario"], "seed": self.plan["seed"],
            "duration_sec": self.phase["duration_sec"], "start": 1000,
            "trace_sampling_percentage": "10", "trace_sha256": trace_hash,
            "load_multiplier": self.plan["load_multiplier"],
            "code_sha256": {
                name: "b" * 64 for name in (
                    "locustfile.py", "arrival_models.py", "collect_metrics.py",
                    "run-profile-loadgen.sh", "nhpp.py",
                )
            },
            "profiling": {
                "protocol": self.plan["schema"], "phase": self.phase["name"],
                "frontend_replicas": self.phase["frontend_replicas"],
                "seed": self.plan["seed"], "repeat": 0,
                "abort_rules": abort_rules,
            },
        }))
        (root / "collect_report.json").write_text(json.dumps({
            "prometheus_query_failures": [],
            "jaeger_failed_queries": [],
            "jaeger_truncated_windows": 0,
        }))


class _FakeLive:
    def __init__(self, inventories):
        self.inventories = list(inventories)
        self.current = None

    def cluster_inventory(self, _args):
        if self.inventories:
            self.current = self.inventories.pop(0)
        return deepcopy(self.current)

    def transition_admission(self, inventory, _plan, _snapshot, target):
        self.assert_transition(inventory, target)

    def append_audit(self, path, event, **fields):
        _append_audit(path, event, **fields)

    def assert_transition(self, inventory, target):
        item = inventory["deployments"]["frontend"]
        if item["desired"] != target:
            raise RuntimeError("unexpected desired replicas")

    def kubectl_base(self, _args):
        return ["kubectl"]

    def pod_objects(self):
        item = self.current["deployments"]["frontend"]
        objects = []
        for index, uid in enumerate(item["pod_uids"]):
            pending = item["pending"] and index > 0
            terminating = item["terminating"] and index > 0
            objects.append({
                "metadata": {
                    "name": f"frontend-{uid}",
                    "uid": uid,
                    "ownerReferences": [{"kind": "ReplicaSet", "name": "frontend-rs"}],
                    "creationTimestamp": "2026-01-01T00:00:00Z",
                    "deletionTimestamp": "2026-01-01T00:01:00Z" if terminating else None,
                },
                "spec": {"nodeName": "node-a"},
                "status": {
                    "phase": "Pending" if pending else "Running",
                    "conditions": [{"type": "Ready", "status": "False" if pending else "True"}],
                    "containerStatuses": [{
                        "name": "frontend",
                        "ready": not pending,
                        "state": {"waiting": {"reason": "ContainerCreating"}} if pending
                        else {"running": {"startedAt": "2026-01-01T00:00:01Z"}},
                    }],
                },
            })
        return objects

    def set_replicas(self, target):
        current = self.current["deployments"]["frontend"]
        self.current["observed_epoch"] += 1
        current["desired"] = target
        current["ready"] = target
        current["physical"] = target
        current["pending"] = 0
        current["terminating"] = 0
        current["pod_uids"] = ["u1"] if target == 1 else ["u1", "u2"]
        self.current["physical_total"] = target


def _lifecycle_for(inventory):
    item = inventory["deployments"]["frontend"]
    return {
        "observed_epoch": inventory["observed_epoch"],
        "deployment_inventory": deepcopy(inventory),
        "pods": [
            {"uid": uid, "name": f"frontend-{uid}", "owners": [],
             "creation_timestamp": "2026-01-01T00:00:00Z",
             "deletion_timestamp": None, "container_statuses": []}
            for uid in item["pod_uids"]
        ],
        "endpoint_slices": [],
    }


def _append_audit(path, event, **fields):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": event, **fields}) + "\n")


if __name__ == "__main__":
    unittest.main()
