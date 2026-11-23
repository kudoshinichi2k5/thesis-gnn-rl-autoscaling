"""Fail-closed D3 prospective intervention collection harness.

The default command is an offline dry-run. Kubernetes mutation is reachable
only through ``--execute --approve-live`` and requires an explicit namespace,
capacity proof, service allowlist, replica bound, workload command, and output
directory. This module records missing observations as missing; it never
converts them to zero or manufactures Jaeger parity.
"""
from __future__ import annotations

import argparse
import base64
import csv
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote
from urllib.request import urlopen

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
except ImportError:  # pragma: no cover - live admission remains unavailable
    Ed25519PublicKey = None


ROOT = Path(__file__).resolve().parents[2]
LOAD_TESTING = ROOT / "load-testing"
DEFAULT_MANIFEST = Path(__file__).with_name("m73_b7_targeted_experiment_manifest.csv")
EXPECTED_NAMESPACE = "online-boutique"
SERVICES = (
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "frontend",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "shippingservice",
    "redis-cart",
)
SCALABLE_SERVICES = frozenset(SERVICES) - {"redis-cart"}
REQUIRED_FIELDS = {
    "phase",
    "pair_id",
    "variant",
    "target_services",
    "action_kind",
    "transition",
    "workload",
    "workload_seed",
    "run_duration_simulated_seconds",
    "nominal_action_time_seconds",
    "exogenous_arrival_trace_id",
    "initial_service_replica_vector",
    "purpose",
    "status",
    "requirements",
}


class D3ValidationError(ValueError):
    """Raised when a registered experiment cannot be safely admitted."""


class D3ExecutionError(RuntimeError):
    """Raised when collection cannot establish authoritative evidence."""


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _parse_quantity(value: Any, resource: str) -> float | None:
    """Parse Kubernetes decimal/binary quantities without treating absent as zero."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    suffixes = (
        ("Ki", 1024.0), ("Mi", 1024.0**2), ("Gi", 1024.0**3),
        ("Ti", 1024.0**4), ("Pi", 1024.0**5), ("Ei", 1024.0**6),
        ("n", 1e-9), ("u", 1e-6), ("m", 1e-3),
        ("k", 1e3), ("K", 1e3), ("M", 1e6), ("G", 1e9),
        ("T", 1e12), ("P", 1e15), ("E", 1e18),
    )
    for suffix, multiplier in suffixes:
        if text.endswith(suffix):
            number = text[: -len(suffix)]
            try:
                return float(number) * multiplier
            except ValueError as exc:
                raise D3ValidationError(f"invalid Kubernetes quantity: {value}") from exc
    try:
        return float(text) * (1.0 if resource != "cpu" else 1.0)
    except ValueError as exc:
        raise D3ValidationError(f"invalid Kubernetes quantity: {value}") from exc


def _quantity_sum(values: Sequence[Any], resource: str) -> float | None:
    parsed = [_parse_quantity(value, resource) for value in values]
    return None if any(value is None for value in parsed) else sum(parsed)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clock_sample() -> dict[str, int | str]:
    """Return wall/monotonic timestamps and a measured wall-clock bound."""
    wall_before = time.time_ns()
    monotonic = time.monotonic_ns()
    wall_after = time.time_ns()
    return {
        "utc": datetime.fromtimestamp(
            ((wall_before + wall_after) / 2) / 1_000_000_000, timezone.utc
        ).isoformat(),
        "wall_time_ns": (wall_before + wall_after) // 2,
        "monotonic_ns": monotonic,
        "clock_uncertainty_ns": max(0, wall_after - wall_before) // 2,
    }


def _parse_targets(value: str) -> tuple[str, ...]:
    targets = tuple(item.strip() for item in value.split("+") if item.strip())
    if not targets or len(set(targets)) != len(targets):
        raise D3ValidationError("target_services must contain unique services")
    if any(item not in SCALABLE_SERVICES for item in targets):
        raise D3ValidationError("target service is not in the 10-service allowlist")
    return targets


def _parse_replica_transition(value: str, targets: Sequence[str]) -> dict[str, tuple[int, int]]:
    if value == "NO_CHANGE":
        return {service: (0, 0) for service in targets}
    if "EACH" in value:
        value = value.replace(" EACH", "")
    if "->" not in value:
        raise D3ValidationError("invalid transition")
    left, right = value.split("->", 1)
    try:
        before, after = int(left), int(right)
    except ValueError as exc:
        raise D3ValidationError("transition replica values must be integers") from exc
    if not 1 <= before <= 10 or not 1 <= after <= 10:
        raise D3ValidationError("replica transition is outside safe bounds")
    return {service: (before, after) for service in targets}


def _load_arrival_trace(scenario: str, duration: int, seed: int, multiplier: float) -> dict[str, Any]:
    """Rebuild only the open-loop trace identity; no client operations are inferred."""
    sys.path.insert(0, str(LOAD_TESTING))
    import arrival_models

    scenario_module = __import__(f"scenarios.{scenario}", fromlist=["CONFIG"])
    config = arrival_models.scaled_config(scenario_module.CONFIG, multiplier)
    trace = arrival_models.build_trace(config, duration, seed)
    return {
        "event_count": len(trace["events"]),
        "event_hash": sha256_bytes(canonical(trace["events"]).encode("utf-8")),
        "designed_mean_rps": trace["designed_mean_rps"],
        "trace_identity": arrival_models.trace_identity(trace),
        "source": "arrival_models.open_loop_exogenous_trace",
        "response_dependent_operations_not_substituted": True,
    }


def load_manifest(path: Path = DEFAULT_MANIFEST) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if set(reader.fieldnames or ()) != REQUIRED_FIELDS:
            raise D3ValidationError("D3 manifest schema does not match the registered fields")
        for row in reader:
            targets = _parse_targets(row["target_services"])
            if row["phase"] not in {"P0", "P1"}:
                raise D3ValidationError("D3 admits only registered P0/P1 rows")
            if row["variant"] not in {"INTERVENTION", "MATCHED_HOLD"}:
                raise D3ValidationError("manifest contains an unknown variant")
            if row["status"] != "PLANNED_NOT_EXECUTED":
                raise D3ValidationError("only PLANNED_NOT_EXECUTED rows may be admitted")
            try:
                seed = int(row["workload_seed"])
                duration = int(row["run_duration_simulated_seconds"])
                action_time = float(row["nominal_action_time_seconds"])
            except ValueError as exc:
                raise D3ValidationError("manifest numeric field is invalid") from exc
            if seed < 0 or duration <= 0 or not 0 <= action_time < duration:
                raise D3ValidationError("manifest timing is invalid")
            transition = _parse_replica_transition(row["transition"], targets)
            if row["variant"] == "MATCHED_HOLD" and row["action_kind"] != "HOLD":
                raise D3ValidationError("MATCHED_HOLD must have HOLD action_kind")
            if row["variant"] == "INTERVENTION" and row["action_kind"] == "HOLD":
                raise D3ValidationError("INTERVENTION cannot have HOLD action_kind")
            rows.append(
                {
                    **row,
                    "targets": targets,
                    "seed": seed,
                    "duration_sec": duration,
                    "action_time_sec": action_time,
                    "transition_map": transition,
                }
            )
    if not rows:
        raise D3ValidationError("D3 manifest is empty")
    pairs: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        pairs.setdefault(row["pair_id"], []).append(row)
    for pair_id, pair_rows in pairs.items():
        variants = {row["variant"] for row in pair_rows}
        if variants != {"INTERVENTION", "MATCHED_HOLD"} or len(pair_rows) != 2:
            raise D3ValidationError(f"pair {pair_id} must have exactly intervention and hold")
        if len({row["workload_seed"] for row in pair_rows}) != 1:
            raise D3ValidationError(f"pair {pair_id} does not share a registered workload seed")
        if len({row["exogenous_arrival_trace_id"] for row in pair_rows}) != 1:
            raise D3ValidationError(f"pair {pair_id} does not share an arrival trace identity")
        if len({row["initial_service_replica_vector"] for row in pair_rows}) != 1:
            raise D3ValidationError(f"pair {pair_id} does not share initial-state registration")
    return rows


def build_dry_run(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    rows = load_manifest(manifest_path)
    manifest_hash = sha256_file(manifest_path)
    planned: list[dict[str, Any]] = []
    for row in rows:
        trace = _load_arrival_trace(
            row["workload"], row["duration_sec"], row["seed"], 1.0
        )
        planned.append(
            {
                "pair_id": row["pair_id"],
                "variant": row["variant"],
                "target_services": list(row["targets"]),
                "action_kind": row["action_kind"],
                "transition": row["transition"],
                "workload": row["workload"],
                "workload_seed": row["seed"],
                "duration_sec": row["duration_sec"],
                "nominal_action_time_sec": row["action_time_sec"],
                "registered_trace_id": row["exogenous_arrival_trace_id"],
                "rebuilt_trace": trace,
                "actual_client_operations_must_be_measured": True,
                "mutation": False,
            }
        )
    return {
        "schema": "d3_prospective_dry_run_v1",
        "created_utc": utc_now(),
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_hash,
        "namespace_required_for_live_execution": EXPECTED_NAMESPACE,
        "known_deployments_from_repository_chart": list(SERVICES),
        "scalable_services": sorted(SCALABLE_SERVICES),
        "ppo_105d_training_authorized": False,
        "d1_test_accessed": False,
        "mutation": False,
        "planned_rows": planned,
        "scientific_notes": [
            "The same seed identifies the same open-loop arrival trace, not identical HTTP operations.",
            "Client operation timestamps remain response-dependent and must be captured per run.",
            "Redis is in the graph but is not a scalable target and may lack Jaeger server spans.",
        ],
    }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise D3ValidationError(f"cannot read JSON: {path}") from exc
    if not isinstance(value, dict):
        raise D3ValidationError(f"JSON object required: {path}")
    return value


def _signed_proof_payload(proof: Mapping[str, Any]) -> bytes:
    payload = {key: value for key, value in proof.items() if key != "operator_signature"}
    return canonical(payload).encode("utf-8")


def verify_capacity_signature(proof: Mapping[str, Any], public_key_path: Path) -> None:
    if Ed25519PublicKey is None:
        raise D3ValidationError("cryptography Ed25519 support is unavailable")
    try:
        raw_key = public_key_path.read_bytes()
        if len(raw_key) != 32:
            raw_key = base64.b64decode(raw_key, validate=True)
        signature = base64.b64decode(str(proof["operator_signature"]), validate=True)
        Ed25519PublicKey.from_public_bytes(raw_key).verify(
            signature, _signed_proof_payload(proof)
        )
    except (OSError, ValueError, KeyError) as exc:
        raise D3ValidationError("operator Ed25519 signature is invalid") from exc
    if sha256_bytes(raw_key) != proof.get("trusted_public_key_sha256"):
        raise D3ValidationError("operator public key hash is not the pinned trusted key")


def validate_capacity_proof(
    path: Path,
    namespace: str,
    max_replicas: int,
    public_key_path: Path | None = None,
) -> dict[str, Any]:
    proof = _read_json(path)
    required = {
        "schema",
        "proof_id",
        "namespace",
        "expires_epoch",
        "capacity_ok",
        "max_total_app_pods",
        "max_cpu_cores",
        "max_memory_bytes",
        "preflight_sha256",
        "cluster_context",
        "capacity_evidence",
        "operator_signature",
        "signature_scheme",
        "operator_identity",
        "trusted_public_key_sha256",
        "allowed_pair_id",
        "deployment_uids",
        "replica_vector",
    }
    if required - set(proof):
        raise D3ValidationError("capacity proof is incomplete")
    if proof["namespace"] != namespace or namespace != EXPECTED_NAMESPACE:
        raise D3ValidationError("capacity proof namespace mismatch")
    if not proof["capacity_ok"] or float(proof["expires_epoch"]) <= time.time():
        raise D3ValidationError("capacity proof is absent, invalid, or expired")
    evidence = proof["capacity_evidence"]
    if (
        not isinstance(evidence, dict)
        or not evidence.get("observed_from_cluster")
        or not evidence.get("capacity_ok")
    ):
        raise D3ValidationError("capacity proof is not bound to observed cluster evidence")
    if proof["signature_scheme"] != "Ed25519":
        raise D3ValidationError("capacity proof must use Ed25519")
    if not str(proof["operator_signature"]).strip() or not str(proof["operator_identity"]).strip():
        raise D3ValidationError("capacity proof requires a verified operator signature")
    if public_key_path is None:
        raise D3ValidationError("trusted operator public key is required")
    verify_capacity_signature(proof, public_key_path)
    if int(proof["max_total_app_pods"]) < 11 + max_replicas - 1:
        raise D3ValidationError("capacity proof cannot cover requested replica bound")
    if float(proof["max_cpu_cores"]) <= 0 or int(proof["max_memory_bytes"]) <= 0:
        raise D3ValidationError("capacity proof has invalid resource limits")
    return proof


def validate_proof_binding(
    proof: Mapping[str, Any],
    preflight: Mapping[str, Any],
    namespace: str,
    context: str,
    pair_id: str,
) -> None:
    if proof.get("preflight_sha256") != preflight.get("artifact_sha256"):
        raise D3ValidationError("capacity proof does not bind to preflight SHA256")
    if proof.get("cluster_context") != context or proof.get("namespace") != namespace:
        raise D3ValidationError("capacity proof context/namespace binding mismatch")
    if proof.get("allowed_pair_id") != pair_id:
        raise D3ValidationError("capacity proof is not scoped to the selected pair")
    deployment_ids = {
        name: value.get("uid") for name, value in preflight.get("deployments", {}).items()
    }
    if proof.get("deployment_uids") != deployment_ids:
        raise D3ValidationError("capacity proof Deployment UID binding mismatch")
    if proof.get("replica_vector") != preflight.get("replica_vector"):
        raise D3ValidationError("capacity proof replica-vector binding mismatch")


def validate_allowed_services(path: Path) -> set[str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise D3ValidationError("allowed service list must be JSON") from exc
    services = set(value.get("services", value) if isinstance(value, (dict, list)) else ())
    if not services or not services.issubset(SCALABLE_SERVICES):
        raise D3ValidationError("allowed service list contains an unknown or empty service")
    return services


class KubectlClient:
    """Small injectable kubectl wrapper. Tests replace it with a fake client."""

    def __init__(
        self,
        namespace: str,
        context: str | None = None,
        executable: str = "kubectl",
        runner: Callable[..., Any] | None = None,
    ):
        if namespace != EXPECTED_NAMESPACE:
            raise D3ValidationError("unexpected Kubernetes namespace")
        if not context:
            raise D3ValidationError("explicit kube-context is required")
        self.namespace = namespace
        self.context = context
        self.executable = executable
        self.runner = runner

    def _base(self) -> list[str]:
        command = [self.executable]
        if self.context:
            command += ["--context", self.context]
        return command + ["-n", self.namespace]

    def json(self, *args: str) -> dict[str, Any]:
        command = self._base() + list(args) + ["-o", "json"]
        if self.runner is not None:
            return self.runner(command, json_output=True)
        return json.loads(subprocess.check_output(command, text=True, timeout=30))

    def cluster_json(self, *args: str) -> dict[str, Any]:
        command = [self.executable, "--context", self.context, *args, "-o", "json"]
        if self.runner is not None:
            return self.runner(command, json_output=True)
        return json.loads(subprocess.check_output(command, text=True, timeout=30))

    def mutate(self, *args: str) -> None:
        command = self._base() + list(args)
        if self.runner is not None:
            self.runner(command, json_output=False)
            return
        subprocess.run(command, check=True, timeout=30)


def inventory(
    client: KubectlClient,
    clock: callable = clock_sample,
    all_namespaces: bool = False,
) -> dict[str, Any]:
    deployments = client.json("get", "deployments")
    pods = client.cluster_json("get", "pods", "--all-namespaces") if all_namespaces else client.json("get", "pods")
    events = client.json("get", "events")
    hpas = client.json("get", "hpa")
    dep_rows: dict[str, Any] = {}
    for item in deployments.get("items", []):
        metadata = item.get("metadata", {})
        status = item.get("status", {})
        spec = item.get("spec", {})
        name = metadata.get("name")
        if name not in SERVICES:
            continue
        dep_rows[name] = {
            "uid": metadata.get("uid"),
            "resource_version": metadata.get("resourceVersion"),
            "generation": metadata.get("generation"),
            "spec_replicas": spec.get("replicas"),
            "ready_replicas": status.get("readyReplicas"),
            "available_replicas": status.get("availableReplicas"),
            "min_ready_seconds": spec.get("minReadySeconds", 0),
            "observed_generation": status.get("observedGeneration"),
            "template_resources": [
                container.get("resources", {})
                for container in spec.get("template", {}).get("spec", {}).get("containers", [])
            ],
            "template_init_resources": [
                container.get("resources", {})
                for container in spec.get("template", {}).get("spec", {}).get("initContainers", [])
            ],
            "template_node_selector": spec.get("template", {}).get("spec", {}).get("nodeSelector", {}),
            "template_tolerations": spec.get("template", {}).get("spec", {}).get("tolerations", []),
            "template_affinity": spec.get("template", {}).get("spec", {}).get("affinity"),
        }
    pod_rows = []
    for item in pods.get("items", []):
        meta = item.get("metadata", {})
        status = item.get("status", {})
        pod_rows.append(
            {
                "name": meta.get("name"),
                "uid": meta.get("uid"),
                "namespace": meta.get("namespace"),
                "node_name": item.get("spec", {}).get("nodeName"),
                "creation_timestamp": meta.get("creationTimestamp"),
                "deletion_timestamp": meta.get("deletionTimestamp"),
                "phase": status.get("phase"),
                "conditions": status.get("conditions", []),
                "container_statuses": status.get("containerStatuses", []),
                "container_state": status.get("containerStatuses", []),
                "resource_requests": [
                    container.get("resources", {}).get("requests", {})
                    for container in item.get("spec", {}).get("containers", [])
                ],
                "init_resource_requests": [
                    container.get("resources", {}).get("requests", {})
                    for container in item.get("spec", {}).get("initContainers", [])
                ],
                "restartable_init_containers": [
                    container.get("name")
                    for container in item.get("spec", {}).get("initContainers", [])
                    if container.get("restartPolicy") == "Always"
                ],
                "init_containers": [
                    {
                        "name": container.get("name"),
                        "restart_policy": container.get("restartPolicy"),
                        "requests": container.get("resources", {}).get("requests", {}),
                    }
                    for container in item.get("spec", {}).get("initContainers", [])
                ],
                "pod_overhead": item.get("spec", {}).get("overhead"),
                "pod_level_resources": item.get("spec", {}).get("resources"),
                "tolerations": item.get("spec", {}).get("tolerations", []),
            }
        )
    return {
        "clock": clock(),
        "namespace": client.namespace,
        "deployments": dep_rows,
        "pods": pod_rows,
        "events": events.get("items", []),
        "hpas": hpas.get("items", []),
        "missingness_policy": "missing_is_not_zero",
    }


def _resource_sum(items: Sequence[Mapping[str, Any]], resource: str) -> float:
    total = 0.0
    for item in items:
        quantity = item.get("status", {}).get("allocatable", {}).get(resource)
        parsed = _parse_quantity(quantity, resource)
        if parsed is not None:
            total += parsed
    return total


def _pod_requested_sum(pods: Sequence[Mapping[str, Any]], resource: str) -> float:
    total = 0.0
    for pod in pods:
        for request in pod.get("resource_requests", []):
            quantity = request.get(resource)
            parsed = _parse_quantity(quantity, resource)
            if parsed is not None:
                total += parsed
    return total


def _effective_pod_request(pod: Mapping[str, Any], resource: str) -> float | None:
    """Effective CPU/memory request for one pod.

    Regular containers are summed. One-shot init containers are summed (they run
    to completion and must be schedulable alongside the app). Restartable native
    sidecar init containers (restartPolicy=Always) share the app lifecycle and are
    compared with regular containers using max(), not summed. Pod overhead is
    added. Missing requests are fail-closed (None), never treated as zero headroom.

    Effective = one_shot_init_sum + max(regular_sum, sidecar_max) + overhead
    """
    regular_values = [
        request.get(resource) for request in pod.get("resource_requests", [])
    ]
    regular_sum = _quantity_sum(regular_values, resource)

    one_shot_sum = 0.0
    sidecar_values: list[float] = []
    for ic in pod.get("init_containers", []):
        requests = ic.get("requests") or {}
        qty = _parse_quantity(requests.get(resource), resource)
        if qty is None:
            return None
        if ic.get("restart_policy") == "Always":
            sidecar_values.append(qty)
        else:
            one_shot_sum += qty

    sidecar_max = max(sidecar_values) if sidecar_values else 0.0

    if regular_sum is None:
        return None

    overhead = _parse_quantity(
        (pod.get("pod_overhead") or {}).get(resource), resource
    )
    if pod.get("pod_level_resources"):
        return None

    return one_shot_sum + max(regular_sum, sidecar_max) + (overhead or 0.0)


def _cluster_capacity_evidence(
    nodes: Sequence[Mapping[str, Any]],
    pods: Sequence[Mapping[str, Any]],
    deployments: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    blockers: list[str] = []
    per_node: dict[str, Any] = {}
    for node in nodes:
        name = node.get("metadata", {}).get("name", "<unknown>")
        alloc = node.get("status", {}).get("allocatable", {})
        cpu = _parse_quantity(alloc.get("cpu"), "cpu")
        memory = _parse_quantity(alloc.get("memory"), "memory")
        pod_capacity = _parse_quantity(alloc.get("pods"), "pods")
        node_pods = [pod for pod in pods if pod.get("node_name") == name and pod.get("phase") not in {"Succeeded", "Failed"}]
        cpu_requests = [_effective_pod_request(pod, "cpu") for pod in node_pods]
        memory_requests = [_effective_pod_request(pod, "memory") for pod in node_pods]
        reasons: list[str] = []
        if cpu is None or memory is None or pod_capacity is None:
            reasons.append("missing_node_allocatable")
        if any(value is None for value in cpu_requests + memory_requests):
            reasons.append("missing_or_unsupported_pod_request")
        if any(pod.get("node_name") is None for pod in pods if pod.get("phase") not in {"Succeeded", "Failed"}):
            reasons.append("pending_pod_without_node")
        if node.get("spec", {}).get("taints"):
            reasons.append("taints_or_tolerations_require_scheduler_verification")
        per_node[name] = {
            "allocatable_cpu_cores": cpu,
            "allocatable_memory_bytes": memory,
            "allocatable_pods": pod_capacity,
            "scheduled_pod_count": len(node_pods),
            "requested_cpu_cores": None if any(value is None for value in cpu_requests) else sum(cpu_requests),
            "requested_memory_bytes": None if any(value is None for value in memory_requests) else sum(memory_requests),
            "reasons": reasons,
            "headroom_verified": not reasons,
        }
        blockers.extend(f"{name}:{reason}" for reason in reasons)
    target_checks = {}
    for service in ("recommendationservice", "frontend"):
        deployment = deployments.get(service)
        if not deployment:
            target_checks[service] = {"status": "MISSING_DEPLOYMENT"}
            blockers.append(f"{service}:missing_deployment")
            continue
        resources = deployment.get("template_resources", [])
        target_checks[service] = {
            "status": "OBSERVABLE_ONLY",
            "replica_increment": 1,
            "template_resources": resources,
            "scheduler_placement_not_certified": True,
        }
    return {
        "observed_from_cluster": True,
        "per_node": per_node,
        "target_checks": target_checks,
        "blockers": blockers,
        "capacity_ok": not blockers,
        "no_missing_request_treated_as_headroom": True,
    }


def _preflight_snapshot(client: KubectlClient, output_root: Path) -> dict[str, Any]:
    """Create reviewable read-only evidence; it never authorizes mutation."""
    nodes = client.cluster_json("get", "nodes")
    current = inventory(client)
    cluster = inventory(client, all_namespaces=True)
    deployment_identity = {
        name: {
            "uid": row.get("uid"),
            "resource_version": row.get("resource_version"),
            "generation": row.get("generation"),
            "spec_replicas": row.get("spec_replicas"),
        }
        for name, row in current["deployments"].items()
    }
    snapshot = {
        "schema": "d3_preflight_snapshot_v1",
        "created_utc": utc_now(),
        "namespace": client.namespace,
        "kube_context": client.context,
        "nodes": nodes.get("items", []),
        "deployments": deployment_identity,
        "replica_vector": {
            name: row.get("spec_replicas") for name, row in current["deployments"].items()
        },
        "pods": current["pods"],
        "cluster_pods": cluster["pods"],
        "events": current["events"],
        "active_hpas": current["hpas"],
        "capacity_evidence": _cluster_capacity_evidence(
            nodes.get("items", []), cluster["pods"], current["deployments"]
        ),
        "mutation_authorized": False,
        "expiry_required_for_operator_proof": True,
    }
    if len(nodes.get("items", [])) != 3:
        snapshot["capacity_evidence"]["three_node_requirement"] = "NOT_MET"
        snapshot["capacity_evidence"]["capacity_ok"] = False
    output_root.mkdir(parents=True, exist_ok=True)
    path = output_root / f"preflight_{int(time.time())}.json"
    path.write_text(json.dumps(snapshot, indent=2, sort_keys=True), encoding="utf-8")
    snapshot["artifact_path"] = str(path)
    snapshot["artifact_sha256"] = sha256_file(path)
    return snapshot


def validate_inventory_snapshot(value: Mapping[str, Any]) -> dict[str, int]:
    deployments = value.get("deployments", {})
    if set(deployments) != set(SERVICES):
        raise D3ValidationError("live inventory does not contain the exact 11-service graph")
    vector: dict[str, int] = {}
    for service, row in deployments.items():
        replica = row.get("spec_replicas")
        if not isinstance(replica, int) or not 1 <= replica <= 10:
            raise D3ValidationError(f"invalid live replica vector for {service}")
        vector[service] = replica
    if vector["redis-cart"] != 1:
        raise D3ValidationError("redis-cart must remain at one replica")
    return vector


def interval_censored_transition(
    samples: Sequence[Mapping[str, Any]],
    action_start_monotonic_ns: int,
    target: int,
    field: str,
    direction: str,
) -> dict[str, Any]:
    """Find ``(lower, upper]`` for first observed target, or right-censor it."""
    previous: Mapping[str, Any] | None = None
    for sample in sorted(samples, key=lambda x: x["clock"]["monotonic_ns"]):
        sample_clock = sample.get("clock", {}).get("monotonic_ns")
        if not isinstance(sample_clock, int) or sample_clock < action_start_monotonic_ns:
            continue
        value = sample.get(field)
        if not isinstance(value, int):
            continue
        reached = value >= target if direction == "up" else value <= target
        if reached:
            upper = (sample["clock"]["monotonic_ns"] - action_start_monotonic_ns) / 1e9
            lower = (
                0.0
                if previous is None
                else (previous["clock"]["monotonic_ns"] - action_start_monotonic_ns) / 1e9
            )
            return {
                "status": "OBSERVED",
                "lower_exclusive_s": max(0.0, lower),
                "upper_inclusive_s": max(0.0, upper),
                "field": field,
                "missing_is_not_zero": True,
            }
        previous = sample
    return {
        "status": "RIGHT_CENSORED",
        "field": field,
        "lower_exclusive_s": None,
        "upper_inclusive_s": None,
        "missing_is_not_zero": True,
    }


def validate_run_receipt(
    path: Path,
    row: Mapping[str, Any],
    run_id: str,
    planned_trace_hash: str | None = None,
    planned_event_count: int | None = None,
    planned_event_hash: str | None = None,
    registered_multiplier: float = 1.0,
    workload_started_wall_ns: int | None = None,
    receipt_check_wall_ns: int | None = None,
) -> dict[str, Any]:
    receipt = _read_json(path)
    required = {
        "d3_run_id",
        "pair_id",
        "scenario",
        "seed",
        "arrival_trace_hash",
        "workload_multiplier",
        "verified_start_utc",
        "planned_event_count",
        "planned_event_hash",
        "producer",
        "actual_client_operation_count",
        "actual_client_operation_hash",
    }
    if required - set(receipt):
        raise D3ValidationError("workload receipt is incomplete")
    if receipt["d3_run_id"] != run_id or receipt["pair_id"] != row["pair_id"]:
        raise D3ValidationError("workload receipt identity mismatch")
    if receipt["scenario"] != row["workload"] or int(receipt["seed"]) != int(row["seed"]):
        raise D3ValidationError("workload receipt scenario/seed mismatch")
    if planned_trace_hash and receipt["arrival_trace_hash"] != planned_trace_hash:
        raise D3ValidationError("workload receipt arrival trace hash mismatch")
    if float(receipt["workload_multiplier"]) != float(registered_multiplier):
        raise D3ValidationError("workload multiplier does not match registered value")
    if planned_event_count is not None and int(receipt["planned_event_count"]) != planned_event_count:
        raise D3ValidationError("planned event count does not match rebuilt trace")
    if planned_event_hash and receipt["planned_event_hash"] != planned_event_hash:
        raise D3ValidationError("planned event hash does not match rebuilt trace")
    try:
        datetime.fromisoformat(str(receipt["verified_start_utc"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise D3ValidationError("receipt verified_start_utc is not ISO-8601") from exc
    for field in ("arrival_trace_hash", "planned_event_hash"):
        if not str(receipt[field]).strip():
            raise D3ValidationError(f"receipt {field} is empty")
    if receipt.get("producer") in {None, "", "d3_harness"}:
        raise D3ValidationError("receipt must identify an external workload producer")
    if workload_started_wall_ns is not None and receipt_check_wall_ns is not None:
        try:
            receipt_start = datetime.fromisoformat(
                str(receipt["verified_start_utc"]).replace("Z", "+00:00")
            ).timestamp() * 1_000_000_000
        except ValueError as exc:
            raise D3ValidationError("receipt start timestamp is invalid") from exc
        if not workload_started_wall_ns - 5_000_000_000 <= receipt_start <= receipt_check_wall_ns + 5_000_000_000:
            raise D3ValidationError("receipt start is outside workload clock bounds")
    return receipt


def _append_jsonl(path: Path, value: Mapping[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


class PrometheusTelemetryCollector:
    """Best-effort provenance-preserving collector; absent series remain missing."""

    def __init__(self, base_url: str, namespace: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.namespace = namespace
        self.timeout = timeout

    def _query(self, query: str) -> dict[str, Any]:
        url = f"{self.base_url}/api/v1/query?query={quote(query)}"
        with urlopen(url, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("status") != "success":
            raise D3ExecutionError("Prometheus query did not return success")
        return payload

    def __call__(self, clock: Mapping[str, Any]) -> dict[str, Any]:
        services = SERVICES
        queries = {
            service: {
                "cpu_cores": (
                    f'sum(rate(container_cpu_usage_seconds_total{{namespace="{self.namespace}",'
                    f'pod=~"{service}-.*",container!="",container!="POD"}}[1m])) by (pod)'
                ),
                "mem_bytes": (
                    f'sum(container_memory_working_set_bytes{{namespace="{self.namespace}",'
                    f'pod=~"{service}-.*",container!="",container!="POD"}}) by (pod)'
                ),
                "net_rx_bps": (
                    f'sum(rate(container_network_receive_bytes_total{{namespace="{self.namespace}",'
                    f'pod=~"{service}-.*",interface!="lo"}}[1m])) by (pod)'
                ),
                "net_tx_bps": (
                    f'sum(rate(container_network_transmit_bytes_total{{namespace="{self.namespace}",'
                    f'pod=~"{service}-.*",interface!="lo"}}[1m])) by (pod)'
                ),
            }
            for service in services
        }
        metrics: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for service, service_queries in queries.items():
            metrics[service] = {}
            for name, query in service_queries.items():
                try:
                    data = self._query(query).get("data", {}).get("result", [])
                    metrics[service][name] = data
                except Exception as exc:
                    metrics[service][name] = None
                    errors[f"{service}.{name}"] = f"{type(exc).__name__}: {exc}"
        return {
            "source": "prometheus",
            "base_url": self.base_url,
            "query_semantics": "per-service deployment-pod aggregates",
            "services": list(services),
            "units": {
                "cpu_cores": "cores_per_second_rate",
                "mem_bytes": "bytes",
                "net_rx_bps": "bytes_per_second",
                "net_tx_bps": "bytes_per_second",
            },
            "window": "1m",
            "captured_at": dict(clock),
            "metrics": metrics,
            "missingness": {
                service: {key: value is None for key, value in values.items()}
                for service, values in metrics.items()
            },
            "errors": errors,
            "forecast_parity_claim": False,
        }


class IstioTelemetryCollector(PrometheusTelemetryCollector):
    """Keep Istio source and destination reporter populations separate."""

    def __call__(self, clock: Mapping[str, Any]) -> dict[str, Any]:
        populations: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for reporter in ("source", "destination"):
            query = (
                "sum(rate(istio_requests_total"
                f'{{reporter="{reporter}",destination_workload_namespace="{self.namespace}"'
                "}[1m])) by (source_workload, destination_workload, response_code)"
            )
            try:
                populations[reporter] = self._query(query).get("data", {}).get("result", [])
            except Exception as exc:
                populations[reporter] = None
                errors[reporter] = f"{type(exc).__name__}: {exc}"
        return {
            "source": "prometheus.istio_requests_total",
            "base_url": self.base_url,
            "reporter_populations": populations,
            "missingness": {key: value is None for key, value in populations.items()},
            "errors": errors,
            "sampling_factor_applied": False,
            "captured_at": dict(clock),
        }


class JaegerTelemetryCollector:
    """Record raw trace identity/timestamps without creating RPC observations."""

    def __init__(self, base_url: str, service: str = "frontend", timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.service = service
        self.timeout = timeout

    def __call__(self, clock: Mapping[str, Any]) -> dict[str, Any]:
        try:
            with urlopen(
                f"{self.base_url}/api/traces?service={quote(self.service)}&limit=20",
                timeout=self.timeout,
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
            traces = payload.get("data", [])
            return {
                "source": "jaeger.api",
                "service": self.service,
                "trace_count": len(traces),
                "traces": traces,
                "raw_trace_ids": [
                    trace.get("traceID") for trace in traces if trace.get("traceID")
                ],
                "raw_timestamps_preserved": any(
                    span.get("startTime") is not None
                    for trace in traces
                    for span in trace.get("spans", [])
                ),
                "sampling_config": "not_available_from_query",
                "missingness": {"traces": not bool(traces)},
                "captured_at": dict(clock),
            }
        except Exception as exc:
            return {
                "source": "jaeger.api",
                "service": self.service,
                "trace_count": None,
                "raw_timestamps_preserved": False,
                "sampling_config": "not_available",
                "missingness": {"traces": True},
                "error": f"{type(exc).__name__}: {exc}",
                "captured_at": dict(clock),
            }


class ProvenanceTelemetryCollector:
    """Compose optional Prometheus, client, Istio and Jaeger collectors."""

    def __init__(
        self,
        prometheus: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
        client_metrics: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
        istio_metrics: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
        jaeger_metrics: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    ):
        self.collectors = {
            "prometheus": prometheus,
            "client": client_metrics,
            "istio": istio_metrics,
            "jaeger": jaeger_metrics,
        }

    def __call__(self, clock: Mapping[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {"schema": "d3_telemetry_snapshot_v1"}
        for name, collector in self.collectors.items():
            if collector is None:
                result[name] = {
                    "status": "UNCONFIGURED",
                    "missingness": "all_fields_missing",
                    "source": name,
                }
                continue
            try:
                value = dict(collector(clock))
                value.setdefault("source", name)
                result[name] = value
            except Exception as exc:
                result[name] = {
                    "status": "ERROR",
                    "source": name,
                    "missingness": "all_fields_missing",
                    "error": f"{type(exc).__name__}: {exc}",
                }
        return result


def matched_hold_effect(intervention: Mapping[str, Any], hold: Mapping[str, Any]) -> dict[str, Any]:
    """Compare only paired finite observations; missing values stay missing."""
    metrics = {}
    for key in ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps", "p95_ms"):
        left, right = intervention.get(key), hold.get(key)
        metrics[key] = (
            {"status": "OBSERVED", "difference": float(left) - float(right)}
            if isinstance(left, (int, float)) and isinstance(right, (int, float))
            else {"status": "MISSING", "difference": None}
        )
    return {
        "schema": "d3_matched_hold_effect_v1",
        "matched_trace_identity": intervention.get("trace_identity") == hold.get("trace_identity"),
        "metrics": metrics,
        "actual_client_operations_are_not_assumed_identical": True,
    }


def analyze_run_artifact(path: Path) -> dict[str, Any]:
    """Analyze desired/ready/available transitions without imputing missing data."""
    record = _read_json(path)
    action_clock = record.get("action_clock", {})
    action_start = action_clock.get("monotonic_ns")
    if not isinstance(action_start, int):
        raise D3ValidationError(f"run has no action monotonic timestamp: {path}")
    rows = record.get("manifest_row", {})
    transitions = rows.get("transition_map", {})
    if not isinstance(transitions, dict):
        raise D3ValidationError(f"run has no registered transition map: {path}")
    samples = record.get("telemetry", [])
    result: dict[str, Any] = {
        "schema": "d3_interval_censored_analysis_v1",
        "run_id": record.get("run_id"),
        "pair_id": record.get("pair_id"),
        "variant": record.get("variant"),
        "source_run_sha256": sha256_file(path),
        "services": {},
        "missingness_policy": "missing_is_not_zero",
    }
    for service, transition in transitions.items():
        if not isinstance(transition, (list, tuple)) or len(transition) != 2:
            continue
        before, target = int(transition[0]), int(transition[1])
        if before == target:
            continue
        direction = "up" if target > before else "down"
        service_samples = []
        for sample in samples:
            deployment = sample.get("deployments", {}).get(service, {})
            service_samples.append(
                {
                    "clock": sample.get("clock", {}),
                    "spec_replicas": deployment.get("spec_replicas"),
                    "ready_replicas": deployment.get("ready_replicas"),
                    "available_replicas": deployment.get("available_replicas"),
                }
            )
        desired = interval_censored_transition(
            service_samples, action_start, target, "spec_replicas", direction
        )
        desired_start = action_start
        if desired["status"] == "OBSERVED":
            desired_start = action_start + int(
                desired["upper_inclusive_s"] * 1_000_000_000
            )
        result["services"][service] = {
            "from": before,
            "to": target,
            "direction": direction,
            "action_to_desired": desired,
            "desired_to_ready": interval_censored_transition(
                service_samples, desired_start, target, "ready_replicas", direction
            ),
            "desired_to_available": interval_censored_transition(
                service_samples, desired_start, target, "available_replicas", direction
            ),
        }
    return result


@dataclass
class D3Runner:
    client: Any
    output_root: Path
    allowed_services: set[str]
    max_replicas: int
    workload_command: Sequence[str]
    poll_sec: float = 1.5
    settle_sec: float = 10.0
    restore_timeout_sec: float = 180.0
    telemetry_collector: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None
    monotonic: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep
    telemetry_timeout_sec: float = 1.0
    lateness_tolerance_sec: float = 2.0
    admission: Mapping[str, Any] | None = None
    mutation_journal: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def _record_mutation(
        self,
        service: str,
        uid: str | None,
        generation: int | None,
        from_replicas: int,
        to_replicas: int,
        reason: str,
    ) -> None:
        entry = {
            "service": service,
            "uid": uid,
            "generation": generation,
            "from_replicas": from_replicas,
            "to_replicas": to_replicas,
            "reason": reason,
            "executed_utc": datetime.now(timezone.utc).isoformat(),
        }
        self.mutation_journal.setdefault(service, []).append(entry)

    def _journal_entries_for(self, service: str) -> list[dict[str, Any]]:
        return list(self.mutation_journal.get(service, []))

    def _admission_check(
        self,
        record: dict[str, Any],
        service: str,
        mode: str = "intervention",
    ) -> None:
        """Fail-closed admission before any mutation.

        Intervention mode: enforce signed proof, namespace/context, Deployment UIDs,
        expected current replica vector, controller ownership (no HPA), and bounds.
        Rollback mode: tolerate generation changes caused by D3 itself (recorded in
        the mutation journal) but never tolerate UID changes or unauthorized
        external replica changes. Rollback is NOT blocked by an expired experiment
        authorization so that safe recovery remains possible.

        When no admission context is configured (dry-run / tests), checks are
        skipped so the harness can run offline without a live cluster.
        """
        if self.admission is None:
            if mode == "intervention":
                return
            record.setdefault(
                "admission_checks",
                [],
            ).append(
                {
                    "service": service,
                    "mode": mode,
                    "clock": clock_sample(),
                    "status": "SKIPPED_NO_ADMISSION",
                }
            )
            return

        if mode == "intervention":
            proof = self.admission["proof"]
            if float(proof["expires_epoch"]) <= time.time():
                raise D3ExecutionError("capacity proof expired before mutation")
        current = inventory(self.client)
        expected = (self.admission or {}).get("preflight", {})
        if current["namespace"] != expected.get("namespace") or self.client.context != expected.get("kube_context"):
            raise D3ExecutionError("namespace/context drift before mutation")
        for name, identity in expected.get("deployments", {}).items():
            live = current["deployments"].get(name, {})
            if live.get("uid") != identity.get("uid"):
                raise D3ExecutionError(f"Deployment UID drift before mutation: {name}")
            if mode == "intervention":
                if live.get("generation") != identity.get("generation"):
                    raise D3ExecutionError(f"Deployment generation drift before mutation: {name}")
            else:
                # Rollback: accept generation drift only if this service was mutated by D3
                # (recorded in journal). UID must still match.
                journal = self._journal_entries_for(name)
                if not any(j.get("uid") == live.get("uid") for j in journal):
                    # No D3-owned mutation recorded for this service; reject unexpected
                    # generation change as a possible external intervention.
                    if live.get("generation") != identity.get("generation"):
                        raise D3ExecutionError(
                            f"unauthorized external generation drift before rollback: {name}"
                        )
        if current.get("hpas"):
            raise D3ExecutionError("active HPA/competing scaler detected before mutation")
        nodes = self.client.cluster_json("get", "nodes")
        not_ready = [
            node.get("metadata", {}).get("name")
            for node in nodes.get("items", [])
            if not any(
                condition.get("type") == "Ready" and condition.get("status") == "True"
                for condition in node.get("status", {}).get("conditions", [])
            )
        ]
        if not_ready:
            raise D3ExecutionError(f"node readiness drift before mutation: {not_ready}")
        record.setdefault("admission_checks", []).append(
            {"service": service, "mode": mode, "clock": clock_sample(), "status": "PASS"}
        )

    def _safe_target(self, row: Mapping[str, Any], original: Mapping[str, int]) -> dict[str, int]:
        if row["variant"] == "MATCHED_HOLD":
            return dict(original)
        target = dict(original)
        for service, transition in row["transition_map"].items():
            before, after = transition
            if service not in self.allowed_services or service == "redis-cart":
                raise D3ValidationError("requested service is outside live allowlist")
            if not 1 <= after <= self.max_replicas:
                raise D3ValidationError("requested replica target exceeds live bound")
            if original.get(service) != before:
                raise D3ExecutionError(
                    f"registered transition mismatch for {service}: "
                    f"expected {before}, observed {original.get(service)}"
                )
            if after != before + 1 and after != before - 1:
                raise D3ValidationError("D3 action must be exactly one replica up or down")
            target[service] = after
        if target["redis-cart"] != original["redis-cart"]:
            raise D3ValidationError("D3 cannot scale redis-cart")
        return target

    def _capture(self, record: dict[str, Any], jsonl_path: Path) -> dict[str, Any]:
        capture_started = self.monotonic()
        current = inventory(self.client)
        collector = self.telemetry_collector or ProvenanceTelemetryCollector()
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(collector, current["clock"])
        telemetry_timed_out = False
        try:
            telemetry = dict(future.result(timeout=self.telemetry_timeout_sec))
        except concurrent.futures.TimeoutError:
            telemetry_timed_out = True
            future.cancel()
            telemetry = {
                "schema": "d3_telemetry_snapshot_v1",
                "status": "TIMEOUT",
                "missingness": "all_fields_missing",
            }
        except Exception as exc:
            telemetry = {
                "schema": "d3_telemetry_snapshot_v1",
                "status": "ERROR",
                "missingness": "all_fields_missing",
                "error": f"{type(exc).__name__}: {exc}",
            }
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        current["telemetry"] = telemetry
        current["sampling"] = {
            "capture_started_monotonic": capture_started,
            "capture_finished_monotonic": self.monotonic(),
            "telemetry_timed_out": telemetry_timed_out,
            "timeout_sec": self.telemetry_timeout_sec,
        }
        record["telemetry"].append(current)
        _append_jsonl(jsonl_path, current)
        return current

    def _scale(
        self,
        record: dict[str, Any],
        service: str,
        target: int,
        expected_before: int,
        admission_mode: str = "intervention",
    ) -> None:
        self._admission_check(record, service, mode=admission_mode)
        before = inventory(self.client)
        expected_vector = record.get("_expected_vector")
        if expected_vector is not None:
            live_vector = validate_inventory_snapshot(before)
            if live_vector != expected_vector:
                raise D3ExecutionError("replica-vector drift before mutation")
        observed = before["deployments"].get(service, {}).get("spec_replicas")
        if observed != expected_before:
            raise D3ExecutionError(
                f"scale precondition failed for {service}: expected {expected_before}, observed {observed}"
            )
        request_clock = clock_sample()
        try:
            self.client.mutate(
                "scale",
                f"deployment/{service}",
                f"--current-replicas={expected_before}",
                f"--replicas={target}",
            )
        except Exception as exc:
            record.setdefault("scale_requests", []).append(
                {
                    "service": service,
                    "target": target,
                    "expected_before": expected_before,
                    "request_clock": request_clock,
                    "api_ack_clock": None,
                    "status": "FAILED",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            raise
        record.setdefault("scale_requests", []).append(
            {
                "service": service,
                "target": target,
                "expected_before": expected_before,
                "request_clock": request_clock,
                "api_ack_clock": clock_sample(),
                "status": "ACKNOWLEDGED",
                "atomic": False,
            }
        )
        live_dep = before["deployments"].get(service, {})
        self._record_mutation(
            service,
            live_dep.get("uid"),
            live_dep.get("generation"),
            expected_before,
            target,
            admission_mode,
        )
        if expected_vector is not None:
            expected_vector[service] = target

    def _verify_admission(self, record: dict[str, Any], service: str) -> None:
        if self.admission is None:
            return
        proof = self.admission["proof"]
        if float(proof["expires_epoch"]) <= time.time():
            raise D3ExecutionError("capacity proof expired before mutation")
        current = inventory(self.client)
        expected = self.admission["preflight"]
        if current["namespace"] != expected["namespace"] or self.client.context != expected["kube_context"]:
            raise D3ExecutionError("namespace/context drift before mutation")
        for name, identity in expected["deployments"].items():
            live = current["deployments"].get(name, {})
            if live.get("uid") != identity.get("uid") or live.get("generation") != identity.get("generation"):
                raise D3ExecutionError(f"Deployment identity drift before mutation: {name}")
        if current.get("hpas"):
            raise D3ExecutionError("active HPA/competing scaler detected before mutation")
        nodes = self.client.cluster_json("get", "nodes")
        not_ready = [
            node.get("metadata", {}).get("name")
            for node in nodes.get("items", [])
            if not any(
                condition.get("type") == "Ready" and condition.get("status") == "True"
                for condition in node.get("status", {}).get("conditions", [])
            )
        ]
        if not_ready:
            raise D3ExecutionError(f"node readiness drift before mutation: {not_ready}")
        record.setdefault("admission_checks", []).append(
            {"service": service, "clock": clock_sample(), "status": "PASS"}
        )

    def _stable_restore(self, original: Mapping[str, int]) -> dict[str, Any]:
        started = self.monotonic()
        stable_since: float | None = None
        last: dict[str, Any] | None = None
        while self.monotonic() - started <= self.restore_timeout_sec:
            last = inventory(self.client)
            vector = {
                name: row.get("spec_replicas")
                for name, row in last["deployments"].items()
            }
            pods_stable = all(
                pod.get("deletion_timestamp") is None
                and pod.get("phase") not in {"Failed", "Unknown", "Terminating"}
                for pod in last["pods"]
            )
            ready = all(
                row.get("ready_replicas") == original.get(name)
                and row.get("available_replicas") == original.get(name)
                for name, row in last["deployments"].items()
            )
            stable = vector == dict(original) and ready and pods_stable and not last.get("hpas")
            if stable:
                if stable_since is None:
                    stable_since = self.monotonic()
                if self.monotonic() - stable_since >= self.settle_sec:
                    return {"status": "STABLE", "post_inventory": last, "settled_sec": self.settle_sec}
            else:
                stable_since = None
            self.sleeper(self.poll_sec)
        return {"status": "UNCONFIRMED", "post_inventory": last}

    def _restore_original(self, record: dict[str, Any], original: Mapping[str, int]) -> dict[str, Any]:
        current = inventory(self.client)
        current_vector = validate_inventory_snapshot(current)
        for service, replicas in original.items():
            if current_vector.get(service) != replicas:
                self._scale(
                    record,
                    service,
                    replicas,
                    current_vector[service],
                    admission_mode="rollback",
                )
                current_vector[service] = replicas
        return self._stable_restore(original)

    def _receipt_path(self, out: Path, row: Mapping[str, Any]) -> Path:
        configured = row.get("receipt_path")
        return Path(configured) if configured else out / "workload_receipt.json"

    def run_row(
        self,
        row: Mapping[str, Any],
        original: Mapping[str, int],
        initial_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        run_id = f"D3-{row['pair_id']}-{row['variant']}-{uuid.uuid4().hex[:12]}"
        out = self.output_root / run_id
        if out.exists():
            raise D3ExecutionError("refusing to overwrite an existing D3 run directory")
        out.mkdir(parents=True)
        jsonl_path = out / "telemetry.jsonl"
        record: dict[str, Any] = {
            "schema": "d3_prospective_run_v1",
            "run_id": run_id,
            "pair_id": row["pair_id"],
            "variant": row["variant"],
            "manifest_row": dict(row),
            "original_replica_vector": dict(original),
            "target_replica_vector": dict(original),
            "telemetry": [],
            "restore": {"status": "NOT_ATTEMPTED"},
            "execution": {
                "poll_sec": self.poll_sec,
                "action_time_sec": row["action_time_sec"],
                "run_duration_sec": row["duration_sec"],
                "sequential_scale_writes": 0,
                "atomic_multi_service_scale": False,
            },
        }
        process: subprocess.Popen[str] | None = None
        run_started = self.monotonic()
        action_done = False
        workload_start_clock = clock_sample()
        try:
            target = self._safe_target(row, original)
            record["target_replica_vector"] = target
            record["_expected_vector"] = dict(original)
            record["execution"]["sequential_scale_writes"] = len(
                [service for service, replicas in target.items() if replicas != original[service]]
            )
            record["before"] = inventory(self.client)
            original_check = validate_inventory_snapshot(record["before"])
            if original_check != dict(original):
                raise D3ExecutionError("live baseline changed before D3 row")
            record["initial_fingerprint"] = initial_fingerprint or sha256_bytes(
                canonical(
                    {
                        "replica_vector": original_check,
                        "deployment_uids": {
                            name: value.get("uid")
                            for name, value in record["before"]["deployments"].items()
                        },
                    }
                ).encode()
            )
            process = subprocess.Popen(
                list(self.workload_command),
                env={
                    **os.environ,
                    "D3_RUN_ID": run_id,
                    "D3_PAIR_ID": row["pair_id"],
                    "D3_VARIANT": row["variant"],
                    "D3_SCENARIO": row["workload"],
                    "D3_SEED": str(row["seed"]),
                    "D3_TRACE_ID": row["exogenous_arrival_trace_id"],
                    "D3_RECEIPT_PATH": str(self._receipt_path(out, row)),
                    "D3_EXPECTED_DURATION_SEC": str(row["duration_sec"]),
                    "D3_EXPECTED_ACTION_TIME_SEC": str(row["action_time_sec"]),
                },
                text=True,
            )
            record["workload_start_clock"] = workload_start_clock
            end_deadline = run_started + float(row["duration_sec"])
            action_deadline = run_started + float(row["action_time_sec"])
            while self.monotonic() < end_deadline:
                if process.poll() is not None:
                    raise D3ExecutionError(
                        f"workload exited before registered horizon: returncode={process.returncode}"
                    )
                current = self._capture(record, jsonl_path)
                now = self.monotonic()
                if not action_done and now >= action_deadline:
                    actual_offset = now - run_started
                    lateness = max(0.0, actual_offset - float(row["action_time_sec"]))
                    record["action_schedule"] = {
                        "planned_offset_sec": float(row["action_time_sec"]),
                        "actual_offset_sec": actual_offset,
                        "lateness_sec": lateness,
                        "tolerance_sec": self.lateness_tolerance_sec,
                    }
                    if lateness > self.lateness_tolerance_sec:
                        raise D3ExecutionError("action deadline missed due to sampling lateness")
                    receipt = validate_run_receipt(
                        self._receipt_path(out, row),
                        row,
                        run_id,
                        row.get("planned_trace_hash"),
                        row.get("planned_event_count"),
                        row.get("planned_event_hash"),
                        row.get("registered_multiplier", 1.0),
                        workload_start_clock["wall_time_ns"],
                        clock_sample()["wall_time_ns"],
                    )
                    record["workload_receipt"] = receipt
                    record["action_clock"] = clock_sample()
                    if row["variant"] == "INTERVENTION":
                        for service, replicas in target.items():
                            if replicas != original[service]:
                                self._scale(
                                    record,
                                    service,
                                    replicas,
                                    original[service],
                                    admission_mode="intervention",
                                )
                    record["scale_requests"] = record.get("scale_requests", [])
                    action_done = True
                remaining = end_deadline - self.monotonic()
                if remaining > 0:
                    self.sleeper(min(self.poll_sec, remaining))
            if process.poll() is None:
                raise D3ExecutionError("workload did not report successful completion at horizon")
            if process.returncode != 0:
                raise D3ExecutionError(f"workload failed at horizon: returncode={process.returncode}")
            if not action_done:
                raise D3ExecutionError("run horizon ended before action/receipt handshake")
            record["workload_returncode"] = process.returncode
            record["status"] = "COMPLETED"
        except Exception as exc:
            record["status"] = "ABORTED"
            record["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
            restore_errors = []
            try:
                record["restore"] = self._restore_original(record, original)
            except Exception as exc:
                restore_errors.append(f"{type(exc).__name__}: {exc}")
                record["restore"] = {"status": "FAILED", "errors": restore_errors}
            record.pop("_expected_vector", None)
            out.joinpath("run.json").write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        return record

    def run_pair(self, pair_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        if len(pair_rows) != 2 or {row["variant"] for row in pair_rows} != {
            "INTERVENTION",
            "MATCHED_HOLD",
        }:
            raise D3ValidationError("exactly one intervention and one HOLD are required")
        baseline = validate_inventory_snapshot(inventory(self.client))
        fingerprint = sha256_bytes(
            canonical(
                {
                    "replica_vector": baseline,
                    "deployment_uids": {
                        name: value.get("uid")
                        for name, value in inventory(self.client)["deployments"].items()
                    },
                }
            ).encode()
        )
        outputs = []
        for run_order, row in enumerate(pair_rows, start=1):
            run_row = dict(row)
            run_row["run_order"] = run_order
            outputs.append(self.run_row(run_row, baseline, fingerprint))
            if outputs[-1].get("restore", {}).get("status") != "STABLE":
                raise D3ExecutionError("restore barrier was not stable after pair member")
        receipts = [output.get("workload_receipt", {}) for output in outputs]
        fingerprints = {output.get("initial_fingerprint") for output in outputs}
        trace_ids = {receipt.get("arrival_trace_hash") for receipt in receipts}
        if len(fingerprints) != 1 or len(trace_ids) != 1:
            raise D3ExecutionError("pair initial state or traffic identity differs")
        summary = {
            "schema": "d3_pair_evidence_summary_v1",
            "pair_id": pair_rows[0]["pair_id"],
            "run_order": [
                {"run_id": output["run_id"], "variant": output["variant"]}
                for output in outputs
            ],
            "initial_state_identical": True,
            "open_loop_trace_identity_identical": True,
            "actual_client_operations_identical": (
                receipts[0].get("actual_client_operation_hash")
                == receipts[1].get("actual_client_operation_hash")
            ),
            "actual_client_operation_counts": [
                receipt.get("actual_client_operation_count") for receipt in receipts
            ],
            "treatment_effect_allowed": all(
                output.get("status") == "COMPLETED"
                and output.get("restore", {}).get("status") == "STABLE"
                for output in outputs
            ),
            "coverage": [
                {
                    "run_id": output["run_id"],
                    "telemetry_samples": len(output.get("telemetry", [])),
                    "jsonl": str(
                        self.output_root / output["run_id"] / "telemetry.jsonl"
                    ),
                }
                for output in outputs
            ],
        }
        pair_path = self.output_root / f"pair_{pair_rows[0]['pair_id']}_summary.json"
        if pair_path.exists():
            raise D3ExecutionError("refusing to overwrite pair summary")
        pair_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
        return outputs


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "d3")
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--namespace")
    parser.add_argument("--capacity-proof", type=Path)
    parser.add_argument("--preflight-artifact", type=Path)
    parser.add_argument("--trusted-public-key", type=Path)
    parser.add_argument("--allowed-services", type=Path)
    parser.add_argument("--max-replicas", type=int, default=3)
    parser.add_argument("--kube-context")
    parser.add_argument("--workload-command", nargs="+")
    parser.add_argument("--analyze-run", type=Path)
    parser.add_argument("--pair-id")
    parser.add_argument("--prometheus")
    parser.add_argument("--istio-prometheus")
    parser.add_argument("--jaeger")
    args = parser.parse_args(argv)
    if args.analyze_run is not None:
        result = analyze_run_artifact(args.analyze_run)
        destination = args.analyze_run.with_name("interval_analysis.json")
        destination.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print(f"INTERVAL_ANALYSIS written to {destination}")
        return 0
    if args.preflight:
        if not args.namespace or not args.kube_context:
            raise D3ValidationError("--preflight requires --namespace and --kube-context")
        client = KubectlClient(args.namespace, args.kube_context)
        snapshot = _preflight_snapshot(client, args.out)
        print(f"PREFLIGHT written to {snapshot['artifact_path']}")
        print(f"mutation_authorized={snapshot['mutation_authorized']}")
        return 0
    if not args.execute:
        plan = build_dry_run(args.manifest)
        args.out.mkdir(parents=True, exist_ok=True)
        destination = args.out / "d3_dry_run.json"
        if destination.exists():
            raise D3ExecutionError("refusing to overwrite existing dry-run artifact")
        destination.write_text(json.dumps(plan, indent=2, sort_keys=True), encoding="utf-8")
        print(f"DRY_RUN written to {destination}")
        print(f"pairs={len({row['pair_id'] for row in plan['planned_rows']})} mutation=False")
        return 0
    if not args.approve_live:
        raise D3ValidationError("live execution requires --approve-live")
    if (
        args.namespace is None
        or args.capacity_proof is None
        or args.allowed_services is None
        or args.preflight_artifact is None
        or args.pair_id is None
        or args.kube_context is None
    ):
        raise D3ValidationError(
            "live execution requires namespace, kube-context, preflight artifact, "
            "capacity proof, allowlist, and exactly one --pair-id"
        )
    if not args.workload_command:
        raise D3ValidationError("live execution requires --workload-command")
    proof = validate_capacity_proof(
        args.capacity_proof,
        args.namespace,
        args.max_replicas,
        args.trusted_public_key,
    )
    preflight = _read_json(args.preflight_artifact)
    preflight["artifact_sha256"] = sha256_file(args.preflight_artifact)
    validate_proof_binding(
        proof, preflight, args.namespace, args.kube_context, args.pair_id
    )
    if preflight.get("mutation_authorized") is not False:
        raise D3ValidationError("preflight artifact is not a read-only evidence snapshot")
    allowed = validate_allowed_services(args.allowed_services)
    client = KubectlClient(args.namespace, args.kube_context)
    rows = load_manifest(args.manifest)
    selected = [row for row in rows if row["pair_id"] == args.pair_id]
    if len(selected) != 2:
        raise D3ValidationError(f"unknown or incomplete pair-id: {args.pair_id}")
    for row in selected:
        planned_trace = _load_arrival_trace(
            row["workload"], row["duration_sec"], row["seed"], 1.0
        )
        row["planned_trace_hash"] = planned_trace["trace_identity"]
        row["planned_event_count"] = planned_trace["event_count"]
        row["planned_event_hash"] = planned_trace["event_hash"]
        row["registered_multiplier"] = 1.0
    baseline = validate_inventory_snapshot(inventory(client))
    for row in selected:
        if any(service not in allowed for service in row["targets"]):
            raise D3ValidationError("manifest target is absent from the live allowlist")
    # Live execution is deliberately not implicit and requires a second, explicit
    # approval flag in the CLI; this function is never called by dry-run.
    runner = D3Runner(
        client,
        args.out,
        allowed,
        args.max_replicas,
        args.workload_command,
        admission={"preflight": preflight, "proof": proof},
    )
    if args.prometheus or args.istio_prometheus or args.jaeger:
        runner.telemetry_collector = ProvenanceTelemetryCollector(
            prometheus=(
                PrometheusTelemetryCollector(args.prometheus, args.namespace)
                if args.prometheus
                else None
            ),
            istio_metrics=(
                IstioTelemetryCollector(args.istio_prometheus, args.namespace)
                if args.istio_prometheus
                else None
            ),
            jaeger_metrics=JaegerTelemetryCollector(args.jaeger) if args.jaeger else None,
        )
    runner.run_pair(selected)
    print(f"D3 pilot completed for {args.pair_id} with baseline {baseline}; inspect {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
