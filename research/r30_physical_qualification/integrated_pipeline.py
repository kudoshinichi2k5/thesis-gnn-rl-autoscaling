"""R30 adapter over E24 workload/backend and E45 operation-start accounting.

No import-time network, workload, or Kubernetes action. Execution requires a
registered manifest, fresh E24 admission, and a separate bounded owner token.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import importlib.util
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E24_PACKAGE = ROOT / "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS"
if not E24_PACKAGE.is_dir() and (ROOT / "E24_PHYSICAL_PREFLIGHT_RESULTS").is_dir():
    E24_PACKAGE = ROOT / "E24_PHYSICAL_PREFLIGHT_RESULTS"
E24 = E24_PACKAGE / "SOURCE"

def controller_source_path(relative):
    """Resolve the historical E24 path key without changing any pinned digest."""
    path = Path(relative)
    if path.parts and path.parts[0] == "E24_PHYSICAL_PREFLIGHT_RESULTS":
        return E24_PACKAGE.joinpath(*path.parts[1:])
    return ROOT / path

E46 = ROOT / "research" / "e46_r1_final_package"
sys.path.insert(0, str(E24))
sys.path.insert(0, str(E24 / "native"))
sys.path.insert(0, str(E46))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e24 = load_module("r30_e24", E24 / "campaign_executor.py")
accounting = load_module("r30_e45", E46 / "slo_accounting.py")


class GateError(RuntimeError):
    pass


def effective_request(spec, missing_zero=False):
    """Kubernetes init/Always-sidecar effective request, rejecting unknown requests."""
    result = {}
    for resource in ("cpu", "memory"):
        regular = 0.0
        for container in spec.get("containers", []):
            value = container.get("resources", {}).get("requests", {}).get(resource)
            if value is None:
                if not missing_zero: raise GateError("missing_request_" + resource)
                value = 0
            regular += e24.quantity(value)
        running_sidecars = 0.0
        peak_init = 0.0
        for container in spec.get("initContainers", []):
            value = container.get("resources", {}).get("requests", {}).get(resource)
            if value is None:
                if not missing_zero: raise GateError("missing_init_request_" + resource)
                value = 0
            amount = e24.quantity(value)
            if container.get("restartPolicy") == "Always":
                running_sidecars += amount
                peak_init = max(peak_init, running_sidecars)
            else:
                peak_init = max(peak_init, running_sidecars + amount)
        result[resource] = max(regular + running_sidecars, peak_init) + e24.quantity(spec.get("overhead", {}).get(resource, 0))
    return result


# Reuse E24 admission/placement with the Kubernetes native-sidecar calculation.
e24.request = effective_request


def validate_admission(snapshot, manifest, targets):
    """E24 admission with an exact, owner-reviewed missing-request UID scope."""
    campaign = manifest.get("r31_campaign")
    if not campaign:
        return e24.validate_snapshot(snapshot, manifest, targets)
    if campaign.get("admission_mode") != "EXACT_UID_SCHEDULER_ZERO_PROPOSED":
        raise GateError("r31_admission_not_approved")
    protocol = ROOT / "research" / "r31_env_metrics_campaign" / "ADMISSION_PROTOCOL_PROPOSED.md"
    if e24.filehash(protocol) != campaign.get("admission_protocol_sha256"):
        raise GateError("r31_admission_protocol_drift")
    allowed = set(campaign.get("missing_request_pod_uids", []))
    if len(allowed) != 3: raise GateError("r31_missing_request_uid_scope")
    by_spec = {}
    found = set()
    for pod in snapshot["all_pods"]:
        uid = pod["metadata"].get("uid")
        if uid not in allowed: continue
        found.add(uid)
        if pod["metadata"].get("namespace") != "kube-system" or pod["status"].get("phase") != "Running":
            raise GateError("r31_allowlisted_pod_identity_or_phase_drift")
        spec = pod["spec"]
        containers = spec.get("containers", []) + spec.get("initContainers", [])
        if not containers or any(c.get("resources", {}).get(k) for c in containers for k in ("requests", "limits")):
            raise GateError("r31_allowlisted_pod_resource_drift")
        by_spec[id(spec)] = uid
    if found != allowed: raise GateError("r31_allowlisted_pod_uid_drift")
    return e24.validate_snapshot(snapshot, manifest, targets,
                                 request_fn=lambda spec: effective_request(spec, id(spec) in by_spec))


def validate_restore_ownership(snapshot, manifest, service, expected_uid, target):
    """Permit a reducing rollback during Pending/Terminating Pod lifecycle."""
    for key in ("context", "server", "namespace", "namespace_uid"):
        if snapshot.get(key) != manifest.get(key): raise GateError("restore_identity_" + key)
    if snapshot.get("hpas") or snapshot.get("controllers_unknown", True):
        raise GateError("restore_competing_controller")
    if e24.fingerprint(snapshot, list(SERVICES) + ["redis-cart"]) != manifest["template_fingerprint"]:
        raise GateError("restore_template_drift")
    for name, uid in manifest["deployment_uids"].items():
        if snapshot["deployments"].get(name, {}).get("metadata", {}).get("uid") != uid:
            raise GateError("restore_deployment_uid_" + name)
    if snapshot["deployments"][service]["metadata"]["uid"] != expected_uid:
        raise GateError("restore_deployment_uid_conflict")
    for name, replicas in {**manifest["baseline"], **manifest["fixed_replicas"]}.items():
        expected = target if name == service else replicas
        if snapshot["deployments"][name]["spec"].get("replicas") != expected:
            raise GateError("restore_replica_vector_drift_" + name)


SERVICES = ("frontend", "adservice", "cartservice", "checkoutservice",
            "currencyservice", "emailservice", "paymentservice",
            "productcatalogservice", "recommendationservice", "shippingservice")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def finite_number(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
        raise GateError("invalid_" + name)
    return value


def trace_check(arm):
    path = Path(arm["trace_path"])
    if not path.is_file() or e24.filehash(path) != arm.get("trace_hash"):
        raise GateError("trace_bytes_mismatch")
    trace = json.loads(path.read_text(encoding="utf-8"))
    events = trace.get("events")
    if not isinstance(events, list) or not events:
        raise GateError("trace_events_missing")
    event_hash = hashlib.sha256(json.dumps(events, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
    if event_hash != arm.get("event_hash"):
        raise GateError("trace_event_hash_mismatch")
    arrival_models = load_module("r30_arrival_models", E24 / "native" / "arrival_models.py")
    if arrival_models.trace_identity(trace) != arm.get("frozen_trace_identity", arm.get("trace_identity")):
        raise GateError("trace_identity_mismatch")
    return {"event_count": len(events), "event_hash": event_hash}


def validate(m, arm):
    if m.get("schema") != "r30-integrated-v1" or m.get("status") != "REGISTERED":
        raise GateError("unregistered_manifest")
    if set(m.get("services", [])) != set(SERVICES) or len(m["services"]) != 10:
        raise GateError("ten_service_scope")
    if set(m.get("baseline", {})) != set(SERVICES) or m.get("fixed_replicas") != {"redis-cart": 1}:
        raise GateError("full_allocation_required")
    for service, n in m["baseline"].items():
        if type(n) is not int or n < 1: raise GateError("baseline_replicas_" + service)
    for key in ("context", "server", "namespace", "namespace_uid", "template_fingerprint"):
        if not isinstance(m.get(key), str) or not m[key]: raise GateError("identity_" + key)
    if not isinstance(m.get("arms"), list) or not m["arms"]:
        raise GateError("arms_missing")
    ids = [x.get("arm_id") for x in m["arms"]]
    if any(not isinstance(x, str) or not x for x in ids) or len(ids) != len(set(ids)):
        raise GateError("duplicate_or_missing_arm_id")
    if arm not in m["arms"]: raise GateError("arm_not_registered")
    stage, action, service = arm.get("stage"), arm.get("action"), arm.get("service")
    if stage not in {"Q", "I", "V"} or action not in {"HOLD", "UP", "DOWN"}:
        raise GateError("stage_action")
    if stage == "Q" and action != "HOLD": raise GateError("Q_hold_only")
    if service not in SERVICES: raise GateError("service")
    target = arm.get("target_replicas")
    if type(target) is not int or target < 1: raise GateError("target_replicas")
    initial = m["baseline"][service]
    if ((action == "HOLD" and target != initial) or
        (action == "UP" and target != initial + 1) or
        (action == "DOWN" and target != initial - 1)):
        raise GateError("action_direction_or_magnitude")
    for key in ("anchor_seconds", "duration_seconds", "drain_seconds", "action_tolerance_seconds"):
        finite_number(arm.get(key), key)
    finite_number(arm.get("steady_start_seconds"), "steady_start_seconds")
    if not isinstance(arm.get("family"), str) or not arm["family"] or type(arm.get("seed")) is not int:
        raise GateError("native_workload_identity")
    finite_number(arm.get("load_level"), "load_level", 0.001)
    if not 0 < arm["anchor_seconds"] < arm["duration_seconds"]:
        raise GateError("anchor_window")
    finite_number(m.get("readiness_timeout_seconds"), "readiness_timeout_seconds", 0.001)
    finite_number(m.get("completion_grace_seconds"), "completion_grace_seconds")
    finite_number(m.get("origin_receipt_timeout_seconds"), "origin_receipt_timeout_seconds", 0.001)
    finite_number(m.get("clock_error_bound_seconds"), "clock_error_bound_seconds")
    if m["clock_error_bound_seconds"] >= arm["action_tolerance_seconds"]:
        raise GateError("clock_bound_exceeds_action_tolerance")
    if not isinstance(m.get("safety"), dict): raise GateError("safety_missing")
    for key in ("max_error_fraction", "max_p95_ms", "max_scheduler_lag_ms",
                "max_concurrency", "max_progress_age_seconds", "max_metric_age_seconds",
                "progress_start_grace_seconds"):
        finite_number(m["safety"].get(key), key, 0.001)
    if not isinstance(m.get("required_metrics"), list) or not m["required_metrics"]:
        raise GateError("required_metrics_missing")
    if not isinstance(m.get("deferred_traffic_metrics"), list) or not set(m["deferred_traffic_metrics"]).issubset(m["required_metrics"]):
        raise GateError("deferred_metric_registration")
    finite_number(m.get("metric_warmup_seconds"), "metric_warmup_seconds")
    for key in ("workload_argv", "workload_host", "workload_source_sha256", "native_abort_rules", "lock_path"):
        if not m.get(key): raise GateError("runtime_field_" + key)
    if not m.get("prometheus"): raise GateError("prometheus_missing")
    finite_number(m.get("freshness_poll_seconds"), "freshness_poll_seconds", 0.001)
    if m["freshness_poll_seconds"] > m["safety"]["max_metric_age_seconds"]:
        raise GateError("freshness_poll_too_slow")
    if arm["stage"] == "Q":
        if arm.get("order") not in (0, 1): raise GateError("Q_order")
        if arm["order"] == 1:
            prior = arm.get("previous_q1_result_path")
            expected = arm.get("previous_q1_result_sha256")
            if not prior or not expected or not Path(prior).is_file() or e24.filehash(prior) != expected:
                raise GateError("Q2_requires_exact_Q1_result")
            q1 = json.loads(Path(prior).read_text(encoding="utf-8"))
            if q1.get("status") != "MEASURED" or q1.get("quality_pass") is not True or q1.get("cleanup_errors"):
                raise GateError("Q1_not_clean")
        if not isinstance(m.get("campaign_id"), str) or not m["campaign_id"]:
            raise GateError("Q_campaign_id")
        if type(m.get("max_budget_runs")) is not int or m["max_budget_runs"] not in (1, 2):
            raise GateError("Q_budget")
        for key in ("node_app_ip", "loadgen_ip", "remote_bundle_dir", "remote_out_base",
                    "remote_source_manifest_sha256"):
            if not m.get(key): raise GateError("Q_remote_field_" + key)
        for relative, expected in m.get("controller_source_sha256", {}).items():
            path = controller_source_path(relative).resolve()
            if ROOT.resolve() not in path.parents or not path.is_file() or e24.filehash(path) != expected:
                raise GateError("Q_controller_source_drift_" + relative)
        bounds = m.get("q_node_safety")
        if not isinstance(bounds, dict): raise GateError("Q_node_safety_missing")
        for key in ("max_cpu_usage_fraction", "max_memory_usage_fraction"):
            value = finite_number(bounds.get(key), key, .001)
            if value >= 1: raise GateError("Q_node_fraction_range")
        finite_number(bounds.get("max_node_metric_age_seconds"), "max_node_metric_age_seconds", .001)
    if m.get("r31_campaign"):
        campaign = m["r31_campaign"]
        if campaign.get("schema") != "r31-metrics-v1" or arm["stage"] not in {"I", "V"}:
            raise GateError("r31_campaign_identity")
        if arm.get("block_role") not in {"MATCHED_HOLD", "ACTION"} or not arm.get("block_id"):
            raise GateError("r31_matched_block_required")
        if arm["duration_seconds"] != 900 or arm["drain_seconds"] != 120:
            raise GateError("r31_native_window_drift")
        if m["safety"] != {"max_error_fraction": .05, "max_p95_ms": 5000,
                           "max_scheduler_lag_ms": 100, "max_concurrency": 400,
                           "max_progress_age_seconds": 15, "max_metric_age_seconds": 30,
                           "progress_start_grace_seconds": 60}:
            raise GateError("r31_safety_ceiling_drift")
        if m["native_abort_rules"] != {"window_sec": 30, "min_requests": 100,
                                        "max_http_error_fraction": .05,
                                        "max_client_p95_ms": 5000,
                                        "min_lag_samples": 20,
                                        "max_scheduling_p99_ms": 100,
                                        "max_dropped": 0,
                                        "min_loadgen_available_mib": 512,
                                        "max_sampler_gap_sec": 15}:
            raise GateError("r31_native_abort_rule_drift")
        if m.get("q_node_safety") != {"max_cpu_usage_fraction": .7, "max_memory_usage_fraction": .8,
                                      "max_node_metric_age_seconds": 30}:
            raise GateError("r31_node_safety_ceiling_drift")
        collector = ROOT / "load-testing" / "collect_metrics.py"
        if e24.filehash(collector) != campaign.get("collector_sha256"):
            raise GateError("r31_collector_source_drift")
        pinned = m.get("controller_source_sha256", {})
        required_source = {
            "research/r30_physical_qualification/integrated_pipeline.py",
            "research/r30_physical_qualification/r30_remote_backend.py",
            "research/r30_physical_qualification/aligned_export.py",
            "research/r30_physical_qualification/full_pod_accounting.py",
            "research/r30_physical_qualification/telemetry_native.py",
            "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py",
            "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py",
            "load-testing/collect_metrics.py",
        }
        if not required_source.issubset(pinned): raise GateError("r31_controller_source_scope")
        for relative, expected in pinned.items():
            path = controller_source_path(relative).resolve()
            if ROOT.resolve() not in path.parents or not path.is_file() or e24.filehash(path) != expected:
                raise GateError("r31_controller_source_drift_" + relative)
        if type(m.get("max_budget_runs")) is not int or not 1 <= m["max_budget_runs"] <= 96:
            raise GateError("r31_budget_invalid")
        if arm["block_role"] == "ACTION":
            ref = arm.get("matched_reference")
            if not isinstance(ref, dict) or ref.get("role") != "POSTHOC_DESCRIPTIVE_ONLY":
                raise GateError("r31_action_reference_registration")
            protocol = ROOT / "research" / "r31_env_metrics_campaign" / "POSTHOC_MATCHED_REFERENCE_PROTOCOL.md"
            if e24.filehash(protocol) != ref.get("protocol_sha256"):
                raise GateError("r31_action_reference_protocol_drift")
            path = (ROOT / ref.get("review_path", "")).resolve()
            if ROOT.resolve() not in path.parents or not path.is_file() or e24.filehash(path) != ref.get("review_sha256"):
                raise GateError("r31_action_reference_hash")
            review = json.loads(path.read_text(encoding="utf-8"))
            contract = review.get("matched_contract", {})
            if (review.get("disposition") != "ELIGIBLE_DESCRIPTIVE_MATCHED_REFERENCE_ONLY" or
                review.get("original_attempt_status") != "FAILED_NO_GO" or
                review.get("primary_causal_estimator_eligible") is not False or
                not all(review.get("checks", {}).values()) or
                contract.get("initial_replicas") != m["baseline"] or
                any(contract.get(k) != arm.get(k) for k in
                    ("trace_identity", "event_hash", "seed", "family", "load_level",
                     "duration_seconds", "steady_start_seconds", "drain_seconds", "anchor_seconds"))):
                raise GateError("r31_action_reference_contract")
    return trace_check(arm)


def authorize(m, arm, auth, now=None):
    now = dt.datetime.now(dt.timezone.utc) if now is None else now
    try: expiry = dt.datetime.fromisoformat(auth["expires_utc"])
    except (KeyError, ValueError, TypeError): raise GateError("authorization_expiry")
    if expiry.tzinfo is None or expiry <= now: raise GateError("authorization_expired")
    if (auth.get("approved") is not True or not auth.get("approved_by") or
        not auth.get("nonce") or auth.get("manifest_sha256") != digest(m) or
        auth.get("permitted_arm_ids") != [arm["arm_id"]] or
        auth.get("allow_workload") is not True):
        raise GateError("authorization_scope")
    for key in ("context", "server", "namespace", "namespace_uid"):
        if auth.get(key) != m[key]: raise GateError("authorization_identity_" + key)
    permitted = [] if arm["action"] == "HOLD" else [{"service": arm["service"], "from": m["baseline"][arm["service"]], "to": arm["target_replicas"]}]
    if auth.get("permitted_mutations") != permitted:
        raise GateError("authorization_mutations")
    if permitted and auth.get("allow_rollback") is not True:
        raise GateError("authorization_rollback")
    if m.get("r31_campaign") and auth.get("approved_admission_protocol_sha256") != m["r31_campaign"].get("admission_protocol_sha256"):
        raise GateError("r31_admission_protocol_authorization")
    if m.get("r31_campaign") and arm.get("block_role") == "ACTION" and \
            auth.get("approved_reference_sha256") != arm["matched_reference"]["review_sha256"]:
        raise GateError("r31_matched_reference_authorization")
    if m.get("r31_campaign") and arm.get("block_role") == "ACTION" and \
            auth.get("approved_reference_protocol_sha256") != arm["matched_reference"]["protocol_sha256"]:
        raise GateError("r31_reference_protocol_authorization")


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event, **data):
        row = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "event": event, **data}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, allow_nan=False) + "\n")
            f.flush()
            os.fsync(f.fileno())


class ExecutionLock:
    def __init__(self, manifest, arm, authorization, out):
        self.path = Path(manifest["lock_path"])
        self.nonce = self.path.parent / ("nonce-" + digest(authorization["nonce"]) + ".used")
        self.ledger = self.path.parent / ("campaign-" + digest(manifest["campaign_id"]) + ".jsonl")
        self.manifest = manifest
        self.arm = arm
        self.out = Path(out)

    def __enter__(self):
        if (self.out / "result.json").exists() or (self.out / "journal.jsonl").exists():
            raise GateError("attempt_output_exists_reconcile")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise GateError("execution_lock_exists_reconcile")
        with os.fdopen(fd, "w") as f:
            f.write(dt.datetime.now(dt.timezone.utc).isoformat())
            f.flush(); os.fsync(f.fileno())
        try:
            fd = os.open(self.nonce, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            self.path.unlink()
            raise GateError("authorization_nonce_reused")
        with os.fdopen(fd, "w") as f:
            f.write(str(self.out.resolve()))
            f.flush(); os.fsync(f.fileno())
        prior = []
        if self.ledger.exists():
            prior = [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines() if line]
        if len(prior) >= self.manifest["max_budget_runs"] or any(x["arm_id"] == self.arm["arm_id"] for x in prior):
            self.path.unlink()
            raise GateError("campaign_budget_or_duplicate_arm")
        with self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"arm_id": self.arm["arm_id"], "manifest_sha256": digest(self.manifest),
                                "nonce_sha256": digest(self.nonce.name), "out": str(self.out.resolve()),
                                "time_utc": dt.datetime.now(dt.timezone.utc).isoformat()}) + "\n")
            f.flush(); os.fsync(f.fileno())
        return self

    def __exit__(self, *_):
        result = self.out / "result.json"
        if result.exists() and json.loads(result.read_text(encoding="utf-8")).get("status") != "RECONCILIATION_REQUIRED":
            self.path.unlink(missing_ok=True)


def state_sample(snapshot, services):
    deployments = snapshot.get("deployments", {})
    rows = []
    for pod in snapshot.get("pods", []):
        metadata = pod.get("metadata", {})
        spec = pod.get("spec", {})
        service = metadata.get("labels", {}).get("app")
        if service not in services and service != "redis-cart": continue
        try: request = effective_request(spec)
        except Exception: request = None
        try:
            app_request = {resource: sum(e24.quantity(c["resources"]["requests"][resource])
                                         for c in spec.get("containers", []))
                           for resource in ("cpu", "memory")}
        except Exception:
            app_request = None
        container_ids = {c.get("name"): c.get("containerID")
                         for c in (pod.get("status", {}).get("containerStatuses", []) +
                                   pod.get("status", {}).get("initContainerStatuses", []))}
        rows.append({"service": service, "pod_uid": metadata.get("uid"),
                     "pod_name": metadata.get("name"), "node": spec.get("nodeName"),
                     "phase": pod.get("status", {}).get("phase"),
                     "deletion_timestamp": metadata.get("deletionTimestamp"),
                     "ready": any(c.get("type") == "Ready" and c.get("status") == "True"
                                  for c in pod.get("status", {}).get("conditions", [])),
                     "effective_request": request, "app_only_request": app_request,
                     "container_ids": container_ids})
    return {"deployments": {s: {"desired": deployments.get(s, {}).get("spec", {}).get("replicas"),
                                "ready": deployments.get(s, {}).get("status", {}).get("readyReplicas"),
                                "available": deployments.get(s, {}).get("status", {}).get("availableReplicas")}
                            for s in services}, "pods": rows}


def check_freshness(manifest, now_epoch, snapshot=None, keys=None):
    measurement = load_module("r30_fresh_measurement", E24 / "measurement.py")
    queries = measurement.queries(manifest["namespace"])
    for key in manifest["required_metrics"] if keys is None else keys:
        if key not in queries: raise GateError("unknown_required_metric_" + key)
        expression = queries[key]
        if expression.startswith("rate("):
            expression = expression[5:expression.index("[")]
        url = manifest["prometheus"].rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode(
            {"query": "timestamp(" + expression + ")"})
        with urllib.request.urlopen(url, timeout=5) as response:
            payload = json.load(response)
        if payload.get("status") != "success": raise GateError("metric_query_failed_" + key)
        values = [float(s["value"][1]) for s in payload.get("data", {}).get("result", [])]
        if not values or any(not math.isfinite(v) or v > now_epoch + manifest["clock_error_bound_seconds"] or
                             now_epoch - v > manifest["safety"]["max_metric_age_seconds"] for v in values):
            raise GateError("metric_stale_or_missing_" + key)
    if snapshot is not None:
        expected = set()
        for pod in snapshot.get("pods", []):
            name = pod["metadata"]["name"]
            for container in pod["spec"].get("containers", []):
                expected.add((name, container["name"]))
            for container in pod["spec"].get("initContainers", []):
                if container.get("restartPolicy") == "Always":
                    expected.add((name, container["name"]))
        expression = "timestamp(container_cpu_usage_seconds_total{namespace=\"" + manifest["namespace"] + "\",container!=\"\",container!=\"POD\"})"
        url = manifest["prometheus"].rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode({"query": expression})
        with urllib.request.urlopen(url, timeout=5) as response:
            payload = json.load(response)
        actual = {}
        for series in payload.get("data", {}).get("result", []):
            key = (series["metric"].get("pod"), series["metric"].get("container"))
            actual.setdefault(key, []).append(float(series["value"][1]))
        if set(actual) != expected or any(len(v) != 1 or now_epoch - v[0] > manifest["safety"]["max_metric_age_seconds"]
                                           or v[0] > now_epoch + manifest["clock_error_bound_seconds"] for v in actual.values()):
            raise GateError("expected_container_cpu_coverage_or_freshness")


def parse_cpu_cores(value):
    if isinstance(value, str):
        for suffix, scale in (("n", 1e-9), ("u", 1e-6), ("m", 1e-3)):
            if value.endswith(suffix): return float(value[:-len(suffix)]) * scale
    return e24.quantity(value)


def q_validate_snapshot(snapshot, manifest, backend, now_epoch, sample_sink=None, targets=None,
                        require_stable=True):
    targets = manifest["baseline"] if targets is None else targets
    for key in ("context", "server", "namespace", "namespace_uid"):
        if snapshot.get(key) != manifest.get(key): raise GateError("Q_identity_" + key)
    if snapshot.get("hpas"): raise GateError("Q_hpa_present")
    if snapshot.get("controllers_unknown", True): raise GateError("Q_controller_ownership_unknown")
    if (require_stable and not e24.stable(snapshot, targets)) or not e24.stable(snapshot, manifest["fixed_replicas"]):
        raise GateError("Q_baseline_not_ready")
    if set(snapshot.get("deployments", {})) != set((*SERVICES, "redis-cart")):
        raise GateError("Q_deployment_scope")
    if e24.fingerprint(snapshot, list(SERVICES) + ["redis-cart"]) != manifest["template_fingerprint"]:
        raise GateError("Q_template_drift")
    for name, uid in manifest["deployment_uids"].items():
        if snapshot["deployments"][name]["metadata"]["uid"] != uid:
            raise GateError("Q_deployment_uid_drift")
    for pod in snapshot["pods"]:
        if require_stable and (pod.get("metadata", {}).get("deletionTimestamp") or pod.get("status", {}).get("phase") != "Running"):
            raise GateError("Q_pod_lifecycle_unstable")
        if pod.get("metadata", {}).get("labels", {}).get("app") in set((*SERVICES, "redis-cart")):
            effective_request(pod["spec"])
    nodes = {n["metadata"]["name"]: n for n in snapshot["nodes"]}
    metrics = backend.node_metrics()
    if sample_sink is not None:
        # Persist the exact metrics-server payload before coverage, freshness,
        # pressure or ceiling checks can abort the run.
        sample_sink("NODE_METRICS_RAW_PRECHECK", metrics=metrics,
                    observed_epoch=now_epoch,
                    limits=manifest["q_node_safety"])
    if {x["metadata"]["name"] for x in metrics.get("items", [])} != set(nodes):
        raise GateError("Q_node_metric_coverage")
    limits = manifest["q_node_safety"]
    for name, node in nodes.items():
        conditions = {c["type"]: c["status"] for c in node["status"].get("conditions", [])}
        if conditions.get("Ready") != "True" or any(conditions.get(k) != "False" for k in ("MemoryPressure", "DiskPressure", "PIDPressure")):
            raise GateError("Q_node_pressure_" + name)
        item = next(x for x in metrics["items"] if x["metadata"]["name"] == name)
        stamp = dt.datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00")).timestamp()
        if stamp > now_epoch + manifest["clock_error_bound_seconds"] or now_epoch - stamp > limits["max_node_metric_age_seconds"]:
            raise GateError("Q_node_metric_stale_" + name)
        cpu_cores = parse_cpu_cores(item["usage"]["cpu"])
        mem_bytes = e24.quantity(item["usage"]["memory"])
        cpu_alloc = e24.quantity(node["status"]["allocatable"]["cpu"])
        mem_alloc = e24.quantity(node["status"]["allocatable"]["memory"])
        cpu_fraction, mem_fraction = cpu_cores / cpu_alloc, mem_bytes / mem_alloc
        if (cpu_fraction > limits["max_cpu_usage_fraction"] or
            mem_fraction > limits["max_memory_usage_fraction"]):
            dimensions = [d for d, over in (("cpu", cpu_fraction > limits["max_cpu_usage_fraction"]),
                                           ("memory", mem_fraction > limits["max_memory_usage_fraction"])) if over]
            if sample_sink is not None:
                sample_sink("NODE_USAGE_CEILING_ABORT", node=name, dimensions=dimensions,
                            node_metric_timestamp=item["timestamp"], node_metric_window=item.get("window"),
                            raw_usage=item["usage"], raw_allocatable=node["status"]["allocatable"],
                            cpu_cores=cpu_cores, cpu_fraction=cpu_fraction,
                            memory_bytes=mem_bytes, memory_fraction=mem_fraction,
                            thresholds=limits, observed_epoch=now_epoch)
            raise GateError("Q_node_usage_ceiling_" + name +
                            f":cpu={cpu_cores:.6f}/{cpu_alloc:.6f}({cpu_fraction:.4f})" +
                            f",memory={mem_bytes:.0f}/{mem_alloc:.0f}({mem_fraction:.4f})")
    return metrics


def validate_operational_headroom(snapshot, metrics, placements, manifest, sample_sink=None):
    """Reserve full-Pod requests against the unchanged live node ceilings."""
    if not placements: return []
    nodes = {n["metadata"]["name"]: n for n in snapshot["nodes"]}
    usage = {n["metadata"]["name"]: n for n in metrics["items"]}
    reserved = {}
    for placement in placements:
        node = placement["node"]
        if node not in nodes or node not in usage: raise GateError("r31_headroom_node_missing")
        slot = reserved.setdefault(node, {"cpu": 0.0, "memory": 0.0})
        for resource in slot: slot[resource] += placement["reservation"][resource]
    evidence = []
    bounds = manifest["q_node_safety"]
    for node, request in reserved.items():
        raw_usage = usage[node]["usage"]
        alloc = nodes[node]["status"]["allocatable"]
        actual = {"cpu": parse_cpu_cores(raw_usage["cpu"]), "memory": e24.quantity(raw_usage["memory"])}
        available = {resource: e24.quantity(alloc[resource]) for resource in ("cpu", "memory")}
        fraction = {resource: (actual[resource] + request[resource]) / available[resource]
                    for resource in ("cpu", "memory")}
        row = {"node": node, "node_metric_timestamp": usage[node]["timestamp"],
               "actual": actual, "full_pod_request_reservation": request,
               "allocatable": available, "projected_fraction": fraction,
               "unchanged_limits": bounds}
        evidence.append(row)
        if sample_sink: sample_sink("R31_OPERATIONAL_HEADROOM", **row)
        if (fraction["cpu"] > bounds["max_cpu_usage_fraction"] or
            fraction["memory"] > bounds["max_memory_usage_fraction"]):
            raise GateError("r31_operational_headroom_ceiling_" + node)
    return evidence


def run_arm(m, arm, auth, backend, out, clock=time.monotonic, wall=time.time, sleep=time.sleep):
    validate(m, arm)
    authorize(m, arm, auth)
    with ExecutionLock(m, arm, auth, out):
        return _run_arm(m, arm, auth, backend, out, clock, wall, sleep)


def _run_arm(m, arm, auth, backend, out, clock=time.monotonic, wall=time.time, sleep=time.sleep):
    trace_check(arm)
    validate(m, arm)
    authorize(m, arm, auth)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    journal = Journal(out / "journal.jsonl")
    attempt = str(uuid.uuid4())
    baseline = m["baseline"]
    initial = backend.snapshot()
    if arm["stage"] == "Q" or m.get("r31_campaign"):
        initial_node_metrics = q_validate_snapshot(initial, m, backend, wall(), journal.write)
        journal.write("NODE_METRICS_SAMPLE", attempt_id=attempt, metrics=initial_node_metrics)
        if m.get("r31_campaign"): validate_admission(initial, m, baseline)
    else: validate_admission(initial, m, baseline)
    if not e24.stable(initial, baseline): raise GateError("baseline_not_ready")
    e24.validate_registered_resource_versions(initial, m)
    if arm["stage"] == "Q" or m.get("r31_campaign"):
        prelaunch_keys = [k for k in m["required_metrics"] if k not in m["deferred_traffic_metrics"]]
        check_freshness(m, wall(), initial, prelaunch_keys)
        journal.write("PRELAUNCH_METRICS_FRESH", keys=prelaunch_keys, checked_epoch=wall())
    original_uid = initial["deployments"][arm["service"]]["metadata"]["uid"]
    owned_rv = None
    scale_intent = False
    launch_attempted = False
    primary = None
    cleanup_errors = []
    result = {"attempt_id": attempt, "arm_id": arm["arm_id"], "status": "PREPARED"}
    journal.write("PREPARED", attempt_id=attempt, manifest_sha256=digest(m), arm_id=arm["arm_id"])
    try:
        launch_attempted = True
        journal.write("START_UNCERTAIN", attempt_id=attempt)
        owner = backend.launch(arm, attempt)
        journal.write("PROCESS_STARTED", attempt_id=attempt, owner=owner)
        launch_mono = clock()
        deadline = clock() + arm["duration_seconds"] + arm["drain_seconds"] + m["completion_grace_seconds"]
        action_done = False
        ready_observed = arm["action"] == "HOLD"
        origin_epoch = None
        origin_mono = None
        last_freshness = None
        while backend.poll() is None:
            if clock() > deadline: raise GateError("workload_deadline")
            backend.health(attempt)
            snap = backend.snapshot()
            if last_freshness is None or clock() - last_freshness >= m["freshness_poll_seconds"]:
                defer = origin_mono is None or clock() - origin_mono < m["metric_warmup_seconds"]
                metric_keys = [k for k in m["required_metrics"] if not defer or k not in m["deferred_traffic_metrics"]]
                if hasattr(backend, "freshness"):
                    backend.freshness(m, wall(), metric_keys)
                else:
                    check_freshness(m, wall(), snap, metric_keys)
                last_freshness = clock()
                journal.write("METRICS_FRESH", attempt_id=attempt, checked_epoch=wall())
            journal.write("STATE_SAMPLE", attempt_id=attempt, sample_epoch=wall(),
                          state=state_sample(snap, m["services"]))
            targets = dict(baseline)
            if action_done and arm["action"] != "HOLD": targets[arm["service"]] = arm["target_replicas"]
            if arm["stage"] == "Q" or m.get("r31_campaign"):
                observed_node_metrics = q_validate_snapshot(snap, m, backend, wall(), journal.write,
                                                            targets, require_stable=not action_done)
                journal.write("NODE_METRICS_SAMPLE", attempt_id=attempt, metrics=observed_node_metrics)
            elif not action_done: validate_admission(snap, m, targets)
            if origin_epoch is None:
                marker = backend.root / attempt / "driver_started.json"
                if marker.exists():
                    started = json.loads(marker.read_text(encoding="utf-8"))
                    if started.get("trace_sha256") != arm.get("trace_identity"):
                        raise GateError("driver_trace_identity")
                    origin_epoch = finite_number(started.get("trace_start_epoch"), "driver_origin", 1)
                    origin_mono = clock() - (wall() - origin_epoch)
                    journal.write("DRIVER_ORIGIN", attempt_id=attempt, epoch=origin_epoch, monotonic=origin_mono)
                elif clock() - launch_mono >= m["origin_receipt_timeout_seconds"]:
                    raise GateError("driver_origin_timeout")
            if origin_mono is not None and not action_done:
                elapsed = clock() - origin_mono
                if elapsed > arm["anchor_seconds"] + arm["action_tolerance_seconds"]:
                    raise GateError("action_late")
                if elapsed >= arm["anchor_seconds"]:
                    if arm["action"] == "HOLD":
                        action_done = True
                        journal.write("HOLD_ANCHOR", attempt_id=attempt, elapsed=elapsed)
                    else:
                        # E24 checks identity, ownership, HPA and admission immediately before write.
                        action_targets = dict(baseline)
                        action_targets[arm["service"]] = arm["target_replicas"]
                        placements = validate_admission(snap, m, action_targets)
                        if m.get("r31_campaign"):
                            validate_operational_headroom(snap, observed_node_metrics, placements, m,
                                                          journal.write)
                        if not e24.stable(snap, baseline): raise GateError("pre_action_not_stable")
                        requested_epoch = wall()
                        scale_intent = True
                        journal.write("ACTION_INTENT", attempt_id=attempt, request_epoch=requested_epoch,
                                      service=arm["service"], from_replicas=baseline[arm["service"]],
                                      target=arm["target_replicas"],
                                      resource_version=snap["deployments"][arm["service"]]["metadata"]["resourceVersion"])
                        ack = backend.scale(arm["service"], arm["target_replicas"], snap)
                        owned_rv = ack["metadata"]["resourceVersion"]
                        action_done = True
                        targets = action_targets
                        journal.write("ACTION_ACK", attempt_id=attempt, request_epoch=requested_epoch,
                                      ack_epoch=wall(), service=arm["service"], target=arm["target_replicas"],
                                      deployment_uid=original_uid, resource_version=owned_rv)
            if action_done and arm["action"] != "HOLD":
                ready_deadline = origin_mono + arm["anchor_seconds"] + m["readiness_timeout_seconds"]
                if e24.stable(snap, targets):
                    if not ready_observed:
                        ready_observed = True
                        journal.write("READY_OBSERVED", attempt_id=attempt, epoch=wall())
                elif clock() >= ready_deadline:
                    raise GateError("readiness_timeout")
            sleep(m.get("poll_seconds", 1))
        if not action_done: raise GateError("action_not_executed")
        if not ready_observed: raise GateError("readiness_not_observed")
        if backend.poll() != 0: raise GateError("workload_nonzero_exit")
        receipt = backend.receipt(attempt)
        journal.write("WORKLOAD_RECEIPT", attempt_id=attempt, receipt_sha256=digest(receipt))
        if receipt.get("attempt_id") != attempt or receipt.get("trace_hash") != arm["trace_hash"]:
            raise GateError("receipt_identity")
        if receipt.get("quality_pass") is not True: raise GateError("receipt_quality")
        with (backend.root / attempt / "client_requests.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        start = receipt["start_epoch"]
        cohort = accounting.evaluate(rows, start, start + arm["duration_seconds"], "request_id", 500.0)
        if m.get("r31_campaign"):
            import aligned_export
            aligned = aligned_export.export(backend.root / attempt, out / "aligned",
                                            journal_path=out / "journal.jsonl")
            journal.write("ALIGNED_EXPORT", attempt_id=attempt, **aligned)
        result.update(status="MEASURED", quality_pass=True, accounting=cohort, receipt_sha256=digest(receipt))
        journal.write("ACCOUNTED", attempt_id=attempt, starts=cohort["starts"], unresolved=cohort["unresolved"])
    except BaseException as exc:
        primary = exc
        result.update(status="FAILED", primary_error=repr(exc))
        journal.write("PRIMARY_FAILURE", attempt_id=attempt, error=repr(exc))
    finally:
        if launch_attempted:
            try:
                backend.stop(attempt)
                if hasattr(backend, "process"):
                    if backend.process is not None: raise GateError("stop_unverified")
                    pid = (owner or {}).get("pid") if "owner" in locals() else None
                    if pid is not None and os.name == "posix":
                        try: os.killpg(pid, 0)
                        except ProcessLookupError: pass
                        else: raise GateError("process_group_still_exists")
                elif backend.poll() is None:
                    raise GateError("stop_unverified")
                journal.write("STOP_CONFIRMED", attempt_id=attempt)
            except BaseException as exc:
                cleanup_errors.append("stop:" + repr(exc))
                journal.write("STOP_UNCERTAIN", attempt_id=attempt, error=repr(exc))
            # Preserve partial native CSVs and abort samples even when the
            # scientific receipt cannot be produced. This is independent of
            # baseline restoration and never retries the workload.
            if hasattr(backend, "copy_remote_evidence"):
                try:
                    backend.copy_remote_evidence(attempt)
                    journal.write("PARTIAL_EVIDENCE_COPIED", attempt_id=attempt)
                except BaseException as exc:
                    cleanup_errors.append("evidence:" + repr(exc))
                    journal.write("PARTIAL_EVIDENCE_UNCERTAIN", attempt_id=attempt, error=repr(exc))
        if scale_intent:
            try:
                snap = backend.snapshot()
                journal.write("CLEANUP_STATE_SAMPLE", attempt_id=attempt, sample_epoch=wall(),
                              state=state_sample(snap, m["services"]))
                current = snap["deployments"][arm["service"]]
                if current["metadata"]["uid"] != original_uid:
                    raise GateError("restore_deployment_uid_conflict")
                observed = current["spec"]["replicas"]
                if observed == arm["target_replicas"]:
                    # Status reconciliation may advance resourceVersion after
                    # our ACK. Use the fresh version in the atomic JSON patch.
                    if m.get("r31_campaign"):
                        validate_restore_ownership(snap, m, arm["service"], original_uid, observed)
                    else:
                        validate_admission(snap, m, dict(baseline, **{arm["service"]: observed}))
                    journal.write("RESTORE_INTENT", attempt_id=attempt, service=arm["service"],
                                  observed_resource_version=current["metadata"]["resourceVersion"])
                    ack = backend.scale(arm["service"], baseline[arm["service"]], snap)
                    journal.write("RESTORE_ACK", attempt_id=attempt, service=arm["service"],
                                  resource_version=ack["metadata"]["resourceVersion"])
                elif observed == baseline[arm["service"]]:
                    journal.write("RESTORE_ALREADY_BASELINE", attempt_id=attempt, service=arm["service"])
                else:
                    raise GateError("restore_replica_ownership_conflict")
            except BaseException as exc:
                cleanup_errors.append("restore:" + repr(exc))
                journal.write("RESTORE_UNCERTAIN", attempt_id=attempt, error=repr(exc))
        try:
            final = backend.snapshot()
            restore_timeout = m.get("restore_timeout_seconds", 120)
            settle_seconds = m.get("restore_settle_seconds", 5)
            started_restore = clock()
            stable_since = None
            while True:
                if arm["stage"] == "Q" or m.get("r31_campaign"):
                    final_node_metrics = q_validate_snapshot(final, m, backend, wall(), journal.write,
                                                             require_stable=False)
                    journal.write("NODE_METRICS_SAMPLE", attempt_id=attempt, metrics=final_node_metrics)
                journal.write("RESTORE_STATE_SAMPLE", attempt_id=attempt, sample_epoch=wall(),
                              state=state_sample(final, m["services"]))
                stable = e24.stable(final, baseline)
                stable_since = clock() if stable and stable_since is None else stable_since if stable else None
                if stable_since is not None and clock() - stable_since >= settle_seconds:
                    if arm["stage"] == "Q" or m.get("r31_campaign"):
                        q_validate_snapshot(final, m, backend, wall(), journal.write)
                    if m.get("r31_campaign") or arm["stage"] != "Q":
                        validate_admission(final, m, baseline)
                    break
                if clock() - started_restore >= restore_timeout: raise GateError("final_baseline_unstable")
                sleep(m.get("poll_seconds", 1))
                final = backend.snapshot()
            journal.write("BASELINE_VERIFIED", attempt_id=attempt)
        except BaseException as exc:
            cleanup_errors.append("final:" + repr(exc))
            journal.write("FINAL_UNCERTAIN", attempt_id=attempt, error=repr(exc))
        result["cleanup_errors"] = cleanup_errors
        if cleanup_errors: result["status"] = "RECONCILIATION_REQUIRED"
        e24.atomic(out / "result.json", result)
    if primary is not None or cleanup_errors:
        raise GateError(result["status"] + ": " + repr(primary) + "; " + "; ".join(cleanup_errors))
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["dry-run", "read-only-preflight", "execute-q", "execute-i", "execute-v"])
    p.add_argument("--manifest", type=Path)
    p.add_argument("--arm-id")
    p.add_argument("--host")
    p.add_argument("--namespace", default="online-boutique")
    p.add_argument("--authorization", type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if a.mode == "read-only-preflight":
        if not a.host: raise GateError("host_required_for_read_only")
        from readonly_preflight import collect
        collect(a.host, a.namespace, a.out)
        return
    if not a.manifest or not a.arm_id: raise GateError("manifest_and_arm_required")
    m = json.loads(a.manifest.read_text(encoding="utf-8"))
    arm = next((x for x in m.get("arms", []) if x.get("arm_id") == a.arm_id), None)
    if arm is None: raise GateError("arm_not_found")
    trace = validate(m, arm)
    if a.mode == "dry-run":
        print(json.dumps({"status": "OFFLINE_VALIDATED", "manifest_sha256": digest(m), "trace": trace, "live_calls": 0}))
        return
    if not a.authorization: raise GateError("authorization_required")
    auth = json.loads(a.authorization.read_text(encoding="utf-8"))
    authorize(m, arm, auth)
    required_stage = {"execute-q": "Q", "execute-i": "I", "execute-v": "V"}.get(a.mode)
    if arm["stage"] != required_stage or (required_stage in {"I", "V"} and not m.get("r31_campaign")):
        raise GateError("STAGE_DISABLED_OR_UNREGISTERED")
    from r30_remote_backend import RemoteBackend
    backend = RemoteBackend(m, a.out / "workloads", auth)
    print(json.dumps(run_arm(m, arm, auth, backend, a.out)))


if __name__ == "__main__": main()
