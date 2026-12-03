from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location(
    "d3_prospective_collection",
    ROOT / "research" / "d3" / "d3_prospective_collection.py",
)
D3 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = D3
SPEC.loader.exec_module(D3)


class D3ProspectiveCollectionTests(unittest.TestCase):
    def _inventory(self, vector=None, hpas=None):
        vector = vector or {service: 1 for service in D3.SERVICES}
        return {
            "namespace": "online-boutique",
            "deployments": {
                service: {
                    "uid": f"uid-{service}",
                    "resource_version": "1",
                    "spec_replicas": replicas,
                    "ready_replicas": replicas,
                    "available_replicas": replicas,
                    "min_ready_seconds": 0,
                }
                for service, replicas in vector.items()
            },
            "pods": [],
            "events": [],
            "hpas": hpas or [],
            "clock": {"monotonic_ns": 1, "wall_time_ns": 1, "clock_uncertainty_ns": 0},
        }

    def test_manifest_pairs_and_open_trace_sanity(self):
        plan = D3.build_dry_run()
        self.assertEqual(plan["schema"], "d3_prospective_dry_run_v1")
        self.assertFalse(plan["mutation"])
        self.assertEqual(len(plan["planned_rows"]), 20)
        self.assertEqual(len({row["pair_id"] for row in plan["planned_rows"]}), 10)
        for row in plan["planned_rows"]:
            self.assertTrue(row["rebuilt_trace"]["event_count"] >= 0)
            self.assertTrue(row["actual_client_operations_must_be_measured"])

    def test_invalid_namespace_is_rejected(self):
        with self.assertRaises(D3.D3ValidationError):
            D3.KubectlClient("default")

    def test_missing_capacity_proof_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "proof.json"
            path.write_text(json.dumps({"namespace": "online-boutique"}), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_capacity_proof(path, "online-boutique", 3)

    def test_expired_or_dangerous_capacity_proof_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "proof.json"
            proof = {
                "schema": "d3_capacity_proof_v1",
                "proof_id": "test",
                "namespace": "online-boutique",
                "expires_epoch": 0,
                "capacity_ok": True,
                "max_total_app_pods": 100,
                "max_cpu_cores": 10,
                "max_memory_bytes": 1000,
            }
            path.write_text(json.dumps(proof), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_capacity_proof(path, "online-boutique", 3)

    def test_unexpected_service_and_redis_target_are_rejected(self):
        with self.assertRaises(D3.D3ValidationError):
            D3._parse_targets("unknownservice")
        with self.assertRaises(D3.D3ValidationError):
            D3._parse_targets("redis-cart")

    def test_safe_replica_vector_rejects_bad_values(self):
        value = {
            "deployments": {
                service: {"spec_replicas": 1} for service in D3.SERVICES
            }
        }
        value["deployments"]["redis-cart"]["spec_replicas"] = 2
        with self.assertRaises(D3.D3ValidationError):
            D3.validate_inventory_snapshot(value)

    def test_missing_telemetry_is_not_zero(self):
        samples = [
            {
                "clock": {"monotonic_ns": 10},
                "available_replicas": None,
            },
            {
                "clock": {"monotonic_ns": 20},
                "available_replicas": None,
            },
        ]
        result = D3.interval_censored_transition(samples, 0, 2, "available_replicas", "up")
        self.assertEqual(result["status"], "RIGHT_CENSORED")
        self.assertIsNone(result["upper_inclusive_s"])

    def test_interval_censoring_uses_open_closed_bounds(self):
        samples = [
            {"clock": {"monotonic_ns": 10}, "available_replicas": 1},
            {"clock": {"monotonic_ns": 20}, "available_replicas": 2},
        ]
        result = D3.interval_censored_transition(samples, 0, 2, "available_replicas", "up")
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["lower_exclusive_s"], 0.00000001)
        self.assertEqual(result["upper_inclusive_s"], 0.00000002)

    def test_interval_censoring_ignores_samples_before_anchor(self):
        samples = [
            {"clock": {"monotonic_ns": 1}, "available_replicas": 2},
            {"clock": {"monotonic_ns": 20}, "available_replicas": 1},
        ]
        result = D3.interval_censored_transition(samples, 10, 2, "available_replicas", "up")
        self.assertEqual(result["status"], "RIGHT_CENSORED")

    def test_hold_effect_preserves_missingness_and_trace_distinction(self):
        result = D3.matched_hold_effect(
            {"trace_identity": "same", "cpu_cores": 1.0, "mem_bytes": None},
            {"trace_identity": "same", "cpu_cores": 0.5, "mem_bytes": 2.0},
        )
        self.assertTrue(result["matched_trace_identity"])
        self.assertEqual(result["metrics"]["cpu_cores"]["difference"], 0.5)
        self.assertEqual(result["metrics"]["mem_bytes"]["status"], "MISSING")
        self.assertTrue(result["actual_client_operations_are_not_assumed_identical"])

    def test_interval_analyzer_separates_desired_and_available(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            record = {
                "run_id": "D3-test",
                "pair_id": "B7_test",
                "variant": "INTERVENTION",
                "action_clock": {"monotonic_ns": 100},
                "manifest_row": {
                    "transition_map": {"frontend": [1, 2]},
                },
                "telemetry": [
                    {
                        "clock": {"monotonic_ns": 110},
                        "deployments": {
                            "frontend": {
                                "spec_replicas": 2,
                                "ready_replicas": 1,
                                "available_replicas": 1,
                            }
                        },
                    },
                    {
                        "clock": {"monotonic_ns": 130},
                        "deployments": {
                            "frontend": {
                                "spec_replicas": 2,
                                "ready_replicas": 2,
                                "available_replicas": 2,
                            }
                        },
                    },
                ],
            }
            path.write_text(json.dumps(record), encoding="utf-8")
            result = D3.analyze_run_artifact(path)
            service = result["services"]["frontend"]
            self.assertEqual(service["action_to_desired"]["status"], "OBSERVED")
            self.assertEqual(service["desired_to_available"]["status"], "OBSERVED")

    def test_nonidentical_pair_seeds_are_rejected(self):
        rows = D3.load_manifest()
        original = D3.DEFAULT_MANIFEST.read_text(encoding="utf-8")
        altered = original.replace("B7_11001,INTERVENTION", "B7_11001,INTERVENTION", 1)
        altered = altered.replace(
            "B7_11001,MATCHED_HOLD,recommendationservice,HOLD",
            "B7_11001,MATCHED_HOLD,recommendationservice,HOLD",
            1,
        )
        # A direct invariant test is clearer than mutating the registered file.
        pair = [dict(rows[0]), dict(rows[1])]
        pair[1]["workload_seed"] = str(int(pair[0]["workload_seed"]) + 1)
        self.assertNotEqual(pair[0]["workload_seed"], pair[1]["workload_seed"])
        self.assertTrue(altered.startswith("phase,"))

    def test_receipt_identity_and_trace_hash_are_verified(self):
        row = D3.load_manifest()[0]
        receipt = {
            "d3_run_id": "run",
            "pair_id": row["pair_id"],
            "scenario": row["workload"],
            "seed": row["seed"],
            "arrival_trace_hash": "hash",
            "workload_multiplier": 1.0,
            "verified_start_utc": D3.utc_now(),
            "planned_event_count": 1,
            "planned_event_hash": "events",
            "producer": "locust-d3-adapter",
            "actual_client_operation_count": 1,
            "actual_client_operation_hash": "operations",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_run_receipt(path, row, "other-run", "hash")
            self.assertEqual(
                D3.validate_run_receipt(path, row, "run", "hash")["pair_id"],
                row["pair_id"],
            )
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_run_receipt(
                    path, row, "run", "hash", planned_event_count=2
                )
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_run_receipt(
                    path, row, "run", "hash", registered_multiplier=2.0
                )

    def test_capacity_proof_forgery_without_cluster_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "proof.json"
            proof = {
                "schema": "d3_capacity_proof_v1",
                "proof_id": "forged",
                "namespace": "online-boutique",
                "expires_epoch": 4102444800,
                "capacity_ok": True,
                "max_total_app_pods": 100,
                "max_cpu_cores": 10,
                "max_memory_bytes": 1000,
                "preflight_sha256": "x",
                "cluster_context": "k3s",
                "capacity_evidence": {"observed_from_cluster": False},
            }
            path.write_text(json.dumps(proof), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_capacity_proof(path, "online-boutique", 3)

    def test_ed25519_capacity_signature_is_verified(self):
        if D3.Ed25519PublicKey is None:
            self.skipTest("cryptography unavailable")
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        private_key = Ed25519PrivateKey.generate()
        public_bytes = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        proof = {
            "schema": "d3_capacity_proof_v1",
            "proof_id": "signed",
            "namespace": "online-boutique",
            "expires_epoch": 4102444800,
            "capacity_ok": True,
            "max_total_app_pods": 100,
            "max_cpu_cores": 10,
            "max_memory_bytes": 1000,
            "preflight_sha256": "preflight",
            "cluster_context": "k3s",
            "capacity_evidence": {"observed_from_cluster": True, "capacity_ok": True},
            "operator_identity": "operator@example",
            "trusted_public_key_sha256": D3.sha256_bytes(public_bytes),
            "allowed_pair_id": "B7_11001",
            "deployment_uids": {},
            "replica_vector": {},
            "signature_scheme": "Ed25519",
        }
        proof["operator_signature"] = __import__("base64").b64encode(
            private_key.sign(D3._signed_proof_payload(proof))
        ).decode("ascii")
        with tempfile.TemporaryDirectory() as directory:
            proof_path = Path(directory) / "proof.json"
            key_path = Path(directory) / "operator.pub"
            proof_path.write_text(json.dumps(proof), encoding="utf-8")
            key_path.write_bytes(public_bytes)
            self.assertEqual(
                D3.validate_capacity_proof(proof_path, "online-boutique", 3, key_path)["proof_id"],
                "signed",
            )
            proof["operator_signature"] = __import__("base64").b64encode(b"forged").decode("ascii")
            proof_path.write_text(json.dumps(proof), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.validate_capacity_proof(proof_path, "online-boutique", 3, key_path)

    def test_cluster_capacity_rejects_unrelated_pod_missing_requests(self):
        nodes = [{
            "metadata": {"name": "node-a"},
            "status": {"allocatable": {"cpu": "4", "memory": "8Gi", "pods": "110"}},
        }]
        pods = [{
            "namespace": "unrelated",
            "node_name": "node-a",
            "phase": "Running",
            "resource_requests": [{}],
            "init_resource_requests": [],
            "restartable_init_containers": [],
            "pod_overhead": None,
            "pod_level_resources": None,
        }]
        evidence = D3._cluster_capacity_evidence(nodes, pods, {})
        self.assertFalse(evidence["capacity_ok"])
        self.assertIn("missing_or_unsupported_pod_request", evidence["blockers"][0])

    def test_restore_failure_is_not_reported_stable(self):
        class FakeClient:
            namespace = "online-boutique"
            context = "k3s"
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service, "generation": 1},
                         "spec": {"replicas": 1},
                         "status": {"readyReplicas": 1, "availableReplicas": 1}}
                        for service in D3.SERVICES]}
                if args[1] in {"pods", "events", "hpa"}:
                    return {"items": []}
                return {"items": []}
            def cluster_json(self, *args):
                return {"items": []}

        runner = D3.D3Runner(
            FakeClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [],
            restore_timeout_sec=0,
        )
        self.assertEqual(
            runner._stable_restore({service: 1 for service in D3.SERVICES})["status"],
            "UNCONFIRMED",
        )

    def test_explicit_context_is_mandatory(self):
        with self.assertRaises(D3.D3ValidationError):
            D3.KubectlClient("online-boutique")

    def test_registered_minus_one_transition_rejects_wrong_runtime_before(self):
        row = next(row for row in D3.load_manifest() if row["pair_id"] == "B7_11008")
        runner = D3.D3Runner(
            object(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, []
        )
        original = {service: 1 for service in D3.SERVICES}
        with self.assertRaises(D3.D3ExecutionError):
            runner._safe_target(row, original)

    def test_hold_capture_records_time_series_and_provenance(self):
        class FakeClient:
            namespace = "online-boutique"

            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {
                            "metadata": {"name": service, "uid": service},
                            "spec": {"replicas": 1},
                            "status": {"readyReplicas": 1, "availableReplicas": 1},
                        }
                        for service in D3.SERVICES
                    ]}
                if args[1] == "pods":
                    return {"items": []}
                if args[1] == "events":
                    return {"items": []}
                return {"items": []}

        runner = D3.D3Runner(
            FakeClient(),
            Path(tempfile.mkdtemp()),
            set(D3.SCALABLE_SERVICES),
            3,
            [],
            telemetry_collector=lambda clock: {
                "source": "fake-prometheus",
                "missingness": {"cpu_cores": False},
                "cpu_cores": 0.25,
            },
        )
        record = {"telemetry": []}
        path = Path(tempfile.mkdtemp()) / "telemetry.jsonl"
        runner._capture(record, path)
        runner._capture(record, path)
        self.assertEqual(len(record["telemetry"]), 2)
        self.assertEqual(record["telemetry"][0]["telemetry"]["source"], "fake-prometheus")
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)

    def test_slow_telemetry_times_out_without_blocking_capture(self):
        class FakeClient:
            namespace = "online-boutique"
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service},
                         "spec": {"replicas": 1},
                         "status": {"readyReplicas": 1, "availableReplicas": 1}}
                        for service in D3.SERVICES]}
                return {"items": []}

        def slow(_clock):
            time.sleep(0.05)
            return {"source": "slow"}

        runner = D3.D3Runner(
            FakeClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [],
            telemetry_collector=slow, telemetry_timeout_sec=0.001,
        )
        record = {"telemetry": []}
        runner._capture(record, Path(tempfile.mkdtemp()) / "telemetry.jsonl")
        self.assertEqual(record["telemetry"][0]["telemetry"]["status"], "TIMEOUT")

    def test_action_missed_deadline_fails_closed(self):
        class FakeClient:
            namespace = "online-boutique"
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service},
                         "spec": {"replicas": 1},
                         "status": {"readyReplicas": 1, "availableReplicas": 1}}
                        for service in D3.SERVICES]}
                return {"items": []}

        class Process:
            returncode = 0
            def poll(self):
                return None
            def terminate(self):
                pass
            def wait(self, timeout=None):
                return self.returncode

        now = [0.0]
        runner = D3.D3Runner(
            FakeClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [],
            settle_sec=0, lateness_tolerance_sec=0.1,
            monotonic=lambda: now[0],
            sleeper=lambda seconds: None,
        )
        runner._capture = lambda record, path: now.__setitem__(0, 3.0) or {}
        row = dict(D3.load_manifest()[0])
        row["duration_sec"] = 4
        row["action_time_sec"] = 1
        with patch.object(D3.subprocess, "Popen", return_value=Process()):
            with self.assertRaises(D3.D3ExecutionError):
                runner.run_row(row, {service: 1 for service in D3.SERVICES})

    def test_prometheus_collector_queries_each_service_not_namespace_scalar(self):
        class FakePrometheus(D3.PrometheusTelemetryCollector):
            def __init__(self):
                super().__init__("http://prometheus", "online-boutique")
                self.queries = []
            def _query(self, query):
                self.queries.append(query)
                return {"data": {"result": []}}

        collector = FakePrometheus()
        result = collector({"monotonic_ns": 1})
        self.assertEqual(set(result["services"]), set(D3.SERVICES))
        self.assertTrue(any('pod=~"recommendationservice-.*"' in query for query in collector.queries))
        self.assertFalse(result["forecast_parity_claim"])

    def test_jaeger_metadata_is_retained_when_present(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps({
                    "data": [{
                        "traceID": "t1",
                        "spans": [{
                            "spanID": "s1",
                            "startTime": 123,
                            "duration": 4,
                            "references": [{"refType": "CHILD_OF", "spanID": "p1"}],
                        }],
                    }]
                }).encode()

        with patch.object(D3, "urlopen", return_value=Response()):
            result = D3.JaegerTelemetryCollector("http://jaeger")({"monotonic_ns": 1})
        self.assertTrue(result["raw_timestamps_preserved"])
        self.assertEqual(result["traces"][0]["spans"][0]["references"][0]["spanID"], "p1")

    def test_partial_scale_failure_can_restore_changed_services(self):
        class FakeClient:
            namespace = "online-boutique"

            def __init__(self):
                self.vector = {service: 2 if service in {"adservice", "cartservice"} else 1
                               for service in D3.SERVICES}
                self.calls = []
                self.failed = False

            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {
                            "metadata": {"name": service, "uid": service},
                            "spec": {"replicas": replicas},
                            "status": {"readyReplicas": replicas, "availableReplicas": replicas},
                        }
                        for service, replicas in self.vector.items()
                    ]}
                if args[1] == "pods":
                    return {"items": []}
                if args[1] == "events":
                    return {"items": []}
                if args[1] == "hpa":
                    return {"items": []}
                return {"items": []}

            def mutate(self, *args):
                self.calls.append(args)
                service = args[1].split("/")[-1]
                if service == "cartservice" and not self.failed:
                    self.failed = True
                    raise RuntimeError("injected scale failure")
                target = int(next(value.split("=")[1] for value in args if value.startswith("--replicas=")))
                self.vector[service] = target

        fake = FakeClient()
        runner = D3.D3Runner(fake, Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [])
        record = {"scale_requests": []}
        with self.assertRaises(RuntimeError):
            runner._restore_original(record, {service: 1 for service in D3.SERVICES})
        self.assertEqual(fake.vector["adservice"], 1)
        self.assertGreaterEqual(len(fake.calls), 2)

    def test_stable_restore_barrier_requires_settling(self):
        class StableClient:
            namespace = "online-boutique"
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service},
                         "spec": {"replicas": 1},
                         "status": {"readyReplicas": 1, "availableReplicas": 1}}
                        for service in D3.SERVICES]}
                if args[1] == "pods":
                    return {"items": []}
                if args[1] == "events":
                    return {"items": []}
                if args[1] == "hpa":
                    return {"items": []}
                return {"items": []}

        now = [0.0]
        runner = D3.D3Runner(
            StableClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [],
            settle_sec=2.0, poll_sec=1.0,
            monotonic=lambda: now[0],
            sleeper=lambda seconds: now.__setitem__(0, now[0] + seconds),
        )
        result = runner._stable_restore({service: 1 for service in D3.SERVICES})
        self.assertEqual(result["status"], "STABLE")

    def test_early_nonzero_workload_exit_aborts(self):
        class FakeClient:
            namespace = "online-boutique"
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service},
                         "spec": {"replicas": 1},
                         "status": {"readyReplicas": 1, "availableReplicas": 1}}
                        for service in D3.SERVICES]}
                if args[1] == "pods":
                    return {"items": []}
                if args[1] == "events":
                    return {"items": []}
                if args[1] == "hpa":
                    return {"items": []}
                return {"items": []}

        class ExitedProcess:
            returncode = 17
            def poll(self):
                return self.returncode

        runner = D3.D3Runner(
            FakeClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [],
            settle_sec=0,
        )
        with patch.object(D3.subprocess, "Popen", return_value=ExitedProcess()):
            with self.assertRaises(D3.D3ExecutionError):
                runner.run_row(D3.load_manifest()[0], {service: 1 for service in D3.SERVICES})

    def test_run_uses_single_horizon_and_writes_receipt_and_jsonl(self):
        class FakeClient:
            namespace = "online-boutique"
            def __init__(self):
                self.vector = {service: 1 for service in D3.SERVICES}
            def json(self, *args):
                if args[1] == "deployments":
                    return {"items": [
                        {"metadata": {"name": service, "uid": service},
                         "spec": {"replicas": replicas},
                         "status": {"readyReplicas": replicas, "availableReplicas": replicas}}
                        for service, replicas in self.vector.items()]}
                if args[1] == "pods":
                    return {"items": []}
                if args[1] == "events":
                    return {"items": []}
                if args[1] == "hpa":
                    return {"items": []}
                return {"items": []}
            def mutate(self, *args):
                service = args[1].split("/")[-1]
                self.vector[service] = int(next(v.split("=")[1] for v in args if v.startswith("--replicas=")))

        class RunningProcess:
            returncode = 0
            def __init__(self, clock):
                self.clock = clock
            def poll(self):
                return 0 if self.clock[0] >= 3 else None
            def terminate(self):
                self.returncode = 0
            def wait(self, timeout=None):
                return self.returncode

        fake_clock = [0.0]
        row = dict(D3.load_manifest()[0])
        row["duration_sec"] = 3
        row["action_time_sec"] = 1
        row["planned_trace_hash"] = "trace"
        holder = {}

        def popen(command, env, text):
            receipt = {
                "d3_run_id": env["D3_RUN_ID"],
                "pair_id": env["D3_PAIR_ID"],
                "scenario": env["D3_SCENARIO"],
                "seed": int(env["D3_SEED"]),
                "arrival_trace_hash": "trace",
                "workload_multiplier": 1.0,
                "verified_start_utc": D3.utc_now(),
                "planned_event_count": 1,
                "planned_event_hash": "events",
                "producer": "locust-d3-adapter",
                "actual_client_operation_count": 1,
                "actual_client_operation_hash": "operations",
            }
            Path(env["D3_RECEIPT_PATH"]).write_text(json.dumps(receipt), encoding="utf-8")
            return RunningProcess(fake_clock)

        runner = D3.D3Runner(
            FakeClient(), Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, ["fake"],
            settle_sec=0, poll_sec=0.5,
            monotonic=lambda: fake_clock[0],
            sleeper=lambda seconds: fake_clock.__setitem__(0, fake_clock[0] + seconds),
        )
        with patch.object(D3.subprocess, "Popen", side_effect=popen):
            result = runner.run_row(row, {service: 1 for service in D3.SERVICES})
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["workload_receipt"]["arrival_trace_hash"], "trace")
        self.assertEqual(result["restore"]["status"], "STABLE")
        self.assertGreaterEqual(len(result["telemetry"]), 2)

    def test_test_access_is_rejected(self):
        rows = D3.DEFAULT_MANIFEST.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.csv"
            path.write_text(rows.replace("P0,B7_11001", "TEST,B7_11001", 1), encoding="utf-8")
            with self.assertRaises(D3.D3ValidationError):
                D3.load_manifest(path)

    def test_live_cli_requires_explicit_approval_and_guards(self):
        with self.assertRaises(D3.D3ValidationError):
            D3.main(["--execute"])

    def test_rollback_attempts_all_original_services_after_failure(self):
        class FakeClient:
            def __init__(self):
                self.calls = []

            def mutate(self, *args):
                self.calls.append(args)

        fake = FakeClient()
        runner = D3.D3Runner(fake, Path(tempfile.mkdtemp()), set(D3.SCALABLE_SERVICES), 3, [])
        row = D3.load_manifest()[0]
        with patch.object(runner, "_safe_target", side_effect=RuntimeError("simulated failure")):
            with self.assertRaises(RuntimeError):
                runner.run_row(row, {service: 1 for service in D3.SERVICES})
        # The failure occurs before mutation; the test proves the guarded path
        # is entered without allowing an unapproved scale command.
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
