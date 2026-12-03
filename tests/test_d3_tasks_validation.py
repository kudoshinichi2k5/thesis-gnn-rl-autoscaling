"""Validation tests for D3 pilot readiness tasks (Task 1, 2, 3).

Fault-injection tests for:
- Task 1: rollback tolerates D3-caused generation drift, rejects external changes
- Task 2: D3 Locust adapter receipt construction and verification
- Task 3: effective K3s resource accounting (init containers, sidecars, overhead)
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "load-testing"))
sys.path.insert(0, str(ROOT / "research" / "d3"))

import importlib.util

D3_SPEC = importlib.util.spec_from_file_location(
    "d3_prospective_collection",
    ROOT / "research" / "d3" / "d3_prospective_collection.py",
)
D3 = importlib.util.module_from_spec(D3_SPEC)
sys.modules[D3_SPEC.name] = D3
assert D3_SPEC.loader is not None
D3_SPEC.loader.exec_module(D3)

import d3_locust_adapter as adapter  # noqa: E402


class FakeClient:
    """Injectable kubectl client for unit tests."""

    def __init__(self, deployments=None, pods=None, nodes=None, hpas=None):
        self.deployments = deployments or {}
        self.pods = pods or {"items": []}
        self.nodes = nodes or {"items": []}
        self.hpas = hpas or {"items": []}
        self.context = "test-context"
        self.namespace = "online-boutique"
        self.mutated = []

    def json(self, *args):
        if args[0] == "get" and args[1] == "deployments":
            return {"items": list(self.deployments.values())}
        if args[0] == "get" and args[1] == "pods":
            return self.pods
        if args[0] == "get" and args[1] == "events":
            return {"items": []}
        if args[0] == "get" and args[1] == "hpa":
            return self.hpas
        return {}

    def cluster_json(self, *args):
        if args[0] == "get" and args[1] == "nodes":
            return self.nodes
        if args[0] == "get" and args[1] == "pods":
            return self.pods
        return {}

    def mutate(self, *args):
        self.mutated.append(args)


def make_deployment(service, replicas=1, uid="uid", generation=1):
    return {
        "metadata": {"name": service, "uid": uid, "generation": generation},
        "spec": {"replicas": replicas, "template": {"spec": {}}},
        "status": {
            "readyReplicas": replicas,
            "availableReplicas": replicas,
            "observedGeneration": generation,
        },
    }


def make_node(name, cpu="4", memory="8Gi", ready=True):
    conditions = []
    if ready:
        conditions.append({"type": "Ready", "status": "True"})
    return {
        "metadata": {"name": name},
        "status": {
            "conditions": conditions,
            "allocatable": {"cpu": cpu, "memory": memory, "pods": "8"},
        },
    }


class Task1RollbackAdmissionTests(unittest.TestCase):
    """Task 1: rollback tolerates D3-caused generation drift."""

    def test_rollback_tolerates_generation_drift_by_d3(self):
        client = FakeClient(
            deployments={
                "recommendationservice": make_deployment(
                    "recommendationservice", replicas=2, uid="uid-rec", generation=5
                )
            },
            nodes={"items": [make_node("node-1")]},
        )
        runner = D3.D3Runner(
            client,
            Path(tempfile.mkdtemp()),
            set(D3.SCALABLE_SERVICES),
            3,
            ["fake"],
            settle_sec=0,
            poll_sec=0.01,
            admission={
                "proof": {"expires_epoch": 9999999999},
                "preflight": {
                    "namespace": "online-boutique",
                    "kube_context": "test-context",
                    "deployments": {
                        "recommendationservice": {"uid": "uid-rec", "generation": 4}
                    },
                },
            },
        )
        runner._record_mutation(
            "recommendationservice", "uid-rec", 4, 1, 2, "intervention"
        )
        record = {}
        runner._admission_check(
            record, "recommendationservice", mode="rollback"
        )
        self.assertEqual(runner.mutation_journal["recommendationservice"][-1]["to_replicas"], 2)

    def test_rollback_rejects_external_generation_drift(self):
        client = FakeClient(
            deployments={
                "recommendationservice": make_deployment(
                    "recommendationservice", replicas=2, uid="uid-rec", generation=99
                )
            },
            nodes={"items": [make_node("node-1")]},
        )
        runner = D3.D3Runner(
            client,
            Path(tempfile.mkdtemp()),
            set(D3.SCALABLE_SERVICES),
            3,
            ["fake"],
            settle_sec=0,
            poll_sec=0.01,
            admission={
                "proof": {"expires_epoch": 9999999999},
                "preflight": {
                    "namespace": "online-boutique",
                    "kube_context": "test-context",
                    "deployments": {
                        "recommendationservice": {"uid": "uid-rec", "generation": 1}
                    },
                },
            },
        )
        with self.assertRaises(D3.D3ExecutionError):
            runner._admission_check(
                {}, "recommendationservice", mode="rollback"
            )

    def test_rollback_never_disables_uid_check(self):
        client = FakeClient(
            deployments={
                "recommendationservice": make_deployment(
                    "recommendationservice", replicas=1, uid="uid-external", generation=1
                )
            },
            nodes={"items": [make_node("node-1")]},
        )
        runner = D3.D3Runner(
            client,
            Path(tempfile.mkdtemp()),
            set(D3.SCALABLE_SERVICES),
            3,
            ["fake"],
            settle_sec=0,
            poll_sec=0.01,
            admission={
                "proof": {"expires_epoch": 9999999999},
                "preflight": {
                    "namespace": "online-boutique",
                    "kube_context": "test-context",
                    "deployments": {
                        "recommendationservice": {"uid": "uid-rec", "generation": 1}
                    },
                },
            },
        )
        runner._record_mutation("recommendationservice", "uid-rec", 1, 1, 1, "intervention")
        with self.assertRaises(D3.D3ExecutionError):
            runner._admission_check({}, "recommendationservice", mode="rollback")

    def test_intervention_still_enforces_generation(self):
        client = FakeClient(
            deployments={
                "recommendationservice": make_deployment(
                    "recommendationservice", replicas=2, uid="uid-rec", generation=5
                )
            },
            nodes={"items": [make_node("node-1")]},
        )
        runner = D3.D3Runner(
            client,
            Path(tempfile.mkdtemp()),
            set(D3.SCALABLE_SERVICES),
            3,
            ["fake"],
            settle_sec=0,
            poll_sec=0.01,
            admission={
                "proof": {"expires_epoch": 9999999999},
                "preflight": {
                    "namespace": "online-boutique",
                    "kube_context": "test-context",
                    "deployments": {
                        "recommendationservice": {
                            "uid": "uid-rec",
                            "generation": 1,
                        }
                    },
                },
            },
        )
        with self.assertRaises(D3.D3ExecutionError):
            runner._admission_check({}, "recommendationservice", mode="intervention")


class Task3CapacityEvidenceTests(unittest.TestCase):
    """Task 3: correct K3s capacity accounting."""

    def test_effective_pod_request_one_shot_init_plus_sidecar(self):
        # istio-init: 100m CPU one-shot
        # istio-proxy: 100m CPU restartPolicy Always (sidecar)
        # server: 150m CPU
        # Expected effective: 100m + max(150m, 100m) = 250m CPU
        pod = {
            "resource_requests": [{"cpu": "150m"}],
            "init_containers": [
                {"name": "istio-init", "restart_policy": None, "requests": {"cpu": "100m", "memory": "128Mi"}},
                {"name": "istio-proxy", "restart_policy": "Always", "requests": {"cpu": "100m", "memory": "128Mi"}},
            ],
            "pod_overhead": {},
        }
        cpu = D3._effective_pod_request(pod, "cpu")
        self.assertEqual(cpu, 0.25)  # 250m

        pod_mem = {
            "resource_requests": [{"memory": "256Mi"}],
            "init_containers": [
                {"name": "istio-init", "restart_policy": None, "requests": {"memory": "128Mi"}},
                {"name": "istio-proxy", "restart_policy": "Always", "requests": {"memory": "128Mi"}},
            ],
            "pod_overhead": {},
        }
        memory = D3._effective_pod_request(pod_mem, "memory")
        # 384Mi = 128Mi (one-shot init) + max(256Mi server, 128Mi sidecar)
        self.assertEqual(memory, 384 * 1024 * 1024)

    def test_missing_request_is_not_headroom(self):
        pod = {
            "resource_requests": [{}],
            "init_containers": [],
            "pod_overhead": {},
        }
        self.assertIsNone(D3._effective_pod_request(pod, "cpu"))

    def test_pod_level_resources_fail_closed(self):
        pod = {
            "resource_requests": [{"cpu": "100m"}],
            "init_containers": [],
            "pod_overhead": {},
            "pod_level_resources": {"cpu": "50m"},
        }
        self.assertIsNone(D3._effective_pod_request(pod, "cpu"))

    def test_cluster_capacity_evidence_reports_missing_requests(self):
        pods = [
            {
                "node_name": "node-1",
                "phase": "Running",
                "resource_requests": [{}],
                "init_containers": [],
                "pod_overhead": {},
            }
        ]
        nodes = [make_node("node-1")]
        evidence = D3._cluster_capacity_evidence(nodes, pods, {})
        self.assertFalse(evidence["capacity_ok"])
        self.assertIn("missing_or_unsupported_pod_request", evidence["per_node"]["node-1"]["reasons"])

    def test_pending_pod_without_node_is_blocker(self):
        pods = [
            {
                "node_name": None,
                "phase": "Pending",
                "resource_requests": [{"cpu": "100m"}],
                "init_containers": [],
                "pod_overhead": {},
            }
        ]
        nodes = [make_node("node-1")]
        evidence = D3._cluster_capacity_evidence(nodes, pods, {})
        self.assertFalse(evidence["capacity_ok"])
        self.assertIn("pending_pod_without_node", evidence["per_node"]["node-1"]["reasons"])

    def test_taints_require_scheduler_verification(self):
        nodes = [
            {
                "metadata": {"name": "node-1"},
                "spec": {"taints": [{"key": "dedicated", "value": "ml"}]},
                "status": {
                    "conditions": [{"type": "Ready", "status": "True"}],
                    "allocatable": {"cpu": "4", "memory": "8Gi", "pods": "8"},
                },
            }
        ]
        evidence = D3._cluster_capacity_evidence(nodes, [], {})
        self.assertFalse(evidence["capacity_ok"])
        self.assertTrue(
            any("taints_or_tolerations_require_scheduler_verification" in b for b in evidence["blockers"])
        )



class Task2LocustAdapterTests(unittest.TestCase):
    """Task 2: D3 Locust adapter receipt construction and verification."""

    def test_start_and_final_receipt_atomic_writes(self):
        tmp = Path(tempfile.mkdtemp())
        out_dir = adapter.run_directory(tmp, "D3-B7_11001-INTERVENTION-xyz", "B7_11001")
        trace = adapter.build_trace_from_registration("pareto", 11001, 600, 1.0)

        start_path = adapter.write_start_receipt(
            out_dir,
            "D3-B7_11001-INTERVENTION-xyz",
            "B7_11001",
            "pareto",
            11001,
            trace,
            1.0,
        )
        self.assertTrue(start_path.exists())
        tmp_files = list(out_dir.glob("*.tmp"))
        self.assertEqual(tmp_files, [])

        start_receipt = json.loads(start_path.read_text(encoding="utf-8"))
        self.assertEqual(start_receipt["d3_run_id"], "D3-B7_11001-INTERVENTION-xyz")
        self.assertEqual(start_receipt["pair_id"], "B7_11001")
        self.assertEqual(start_receipt["seed"], 11001)
        self.assertEqual(start_receipt["scenario"], "pareto")
        self.assertEqual(start_receipt["producer"], "locust-d3-adapter")

        final_path = adapter.write_final_receipt(
            out_dir,
            start_receipt,
            "D3-B7_11001-INTERVENTION-xyz",
            "B7_11001",
            exit_code=0,
            actual_client_operation_count=42,
            actual_client_operation_hash="abc123",
            actual_operations_timestamps=None,
            artifact_hashes={"driver_report.json": "sha256:deadbeef"},
            wall_start_ns=1,
            wall_end_ns=2,
        )
        self.assertTrue(final_path.exists())
        final_receipt = json.loads(final_path.read_text(encoding="utf-8"))
        self.assertEqual(final_receipt["exit_code"], 0)
        self.assertEqual(final_receipt["actual_client_operation_count"], 42)
        self.assertEqual(final_receipt["actual_client_operation_hash"], "abc123")

    def test_verify_start_rejects_wrong_seed(self):
        tmp = Path(tempfile.mkdtemp())
        trace = adapter.build_trace_from_registration("pareto", 11001, 600, 1.0)
        start_path = adapter.write_start_receipt(
            tmp,
            "D3-RUN-1",
            "B7_11001",
            "pareto",
            11001,
            trace,
            1.0,
        )
        pe_hash = adapter.planned_event_hash(trace)
        with self.assertRaises(ValueError):
            adapter.verify_start_receipt(
                start_path,
                "D3-RUN-1",
                "B7_11001",
                99999,
                adapter.am.trace_identity(trace),
                pe_hash,
                1.0,
            )

    def test_verify_final_rejects_missing_exit_code(self):
        tmp = Path(tempfile.mkdtemp())
        trace = adapter.build_trace_from_registration("pareto", 11001, 600, 1.0)
        pe_hash = adapter.planned_event_hash(trace)
        start_receipt = {
            "scenario": "pareto",
            "seed": 11001,
            "arrival_trace_hash": adapter.am.trace_identity(trace),
            "planned_event_hash": pe_hash,
            "planned_event_count": len(trace.get("events", [])),
            "workload_multiplier": 1.0,
        }
        final_path = adapter.write_final_receipt(
            tmp,
            start_receipt,
            "D3-RUN-1",
            "B7_11001",
            exit_code=None,
            actual_client_operation_count=0,
            actual_client_operation_hash="",
            actual_operations_timestamps=None,
            artifact_hashes=None,
            wall_start_ns=None,
            wall_end_ns=None,
        )
        with self.assertRaises(ValueError):
            adapter.verify_final_receipt(
                final_path,
                "D3-RUN-1",
                "B7_11001",
                11001,
                adapter.am.trace_identity(trace),
                pe_hash,
                1.0,
            )


if __name__ == "__main__":
    unittest.main()

