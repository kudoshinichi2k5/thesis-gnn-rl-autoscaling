#!/usr/bin/env python3
"""Live executor for one registered cross-scenario pair.

The executor is intentionally one-pair-only. It performs a read-only admission
before every scale, continuously observes Pods during each workload, and
restores the complete Deployment snapshot in ``finally``. It never deletes an
incomplete output directory and never treats its own ``restored`` flag as
evidence; the coordinator validates the fresh inventory and raw artifacts.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
import shlex
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent


class RemoteStopUnconfirmed(RuntimeError):
    """Prevent scaling while a remote workload may still be active."""


def load_coordinator():
    spec = importlib.util.spec_from_file_location("cross_coordinator",
                                                  HERE / "cross_scenario_intervention.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_json(command, timeout=30):
    return json.loads(subprocess.check_output(command, text=True, timeout=timeout))


def atomic_json(coordinator, path, value):
    coordinator.atomic_json(path, value)


def release_executor_lock(args, lock_name, lock_owner):
    lock_value = run_json(kubectl_base(args) + ["get", "configmap", lock_name, "-o", "json"])
    if lock_value.get("data", {}).get("owner") != lock_owner:
        raise RuntimeError("executor lock ownership changed; refusing automatic cleanup")
    subprocess.run(kubectl_base(args) + ["delete", "configmap", lock_name],
                   check=True, timeout=30)


def append_audit(path, event, **fields):
    record = {"epoch": time.time(), "event": event, **fields}
    with Path(path).open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def kubectl_base(args):
    return ["kubectl", "--context", args.kube_context, "--request-timeout=15s",
            "-n", args.namespace]


def ssh_base(args):
    return ["ssh", "-i", str(Path(args.ssh_key).expanduser()), "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10", "-o", "ControlMaster=auto",
            "-o", "ControlPersist=120", "-o", "ControlPath=/tmp/twin-pilot-%C",
            args.loadgen_target]


def pod_ready(pod):
    return any(item.get("type") == "Ready" and item.get("status") == "True"
               for item in pod.get("status", {}).get("conditions", []))


def cluster_inventory(args):
    base = kubectl_base(args)
    deployments = run_json(base + ["get", "deployments", "-o", "json"])
    replicasets = run_json(base + ["get", "replicasets", "-o", "json"])
    pods = run_json(base + ["get", "pods", "-o", "json"])
    hpas = run_json(base + ["get", "hpa", "-o", "json"])
    api_resources = subprocess.check_output(
        base + ["api-resources", "--namespaced=true", "--verbs=list", "-o", "name"],
        text=True, timeout=30).splitlines()
    competing = ["hpa/%s" % item.get("metadata", {}).get("name")
                 for item in hpas.get("items", [])]
    for resource in ("scaledobjects.keda.sh", "scaledjobs.keda.sh",
                     "verticalpodautoscalers.autoscaling.k8s.io"):
        if resource in api_resources:
            payload = run_json(base + ["get", resource, "-o", "json"])
            competing.extend("%s/%s" % (resource, item.get("metadata", {}).get("name"))
                             for item in payload.get("items", []))
    rs_owner = {}
    for item in replicasets.get("items", []):
        owners = item.get("metadata", {}).get("ownerReferences", [])
        owner = next((x.get("name") for x in owners if x.get("kind") == "Deployment"), None)
        if owner:
            rs_owner[item.get("metadata", {}).get("name")] = owner
    by_deployment = {item.get("metadata", {}).get("name"): []
                     for item in deployments.get("items", [])}
    for pod in pods.get("items", []):
        owners = pod.get("metadata", {}).get("ownerReferences", [])
        rs_name = next((x.get("name") for x in owners if x.get("kind") == "ReplicaSet"), None)
        deployment = rs_owner.get(rs_name)
        if deployment in by_deployment:
            by_deployment[deployment].append(pod)
    result = {}
    for item in deployments.get("items", []):
        metadata, status = item.get("metadata", {}), item.get("status", {})
        name = metadata.get("name")
        annotations = metadata.get("annotations", {}) or {}
        managers = {entry.get("manager", "").lower()
                    for entry in metadata.get("managedFields", [])}
        markers = ([key for key in annotations
                    if "autoscal" in key.lower() or "keda" in key.lower()]
                   + [manager for manager in managers
                      if any(token in manager for token in ("autoscaler", "keda", "vpa"))])
        competing.extend("deployment/%s:%s" % (name, marker) for marker in markers)
        owned = by_deployment.get(name, [])
        terminating = sum(bool(p.get("metadata", {}).get("deletionTimestamp")) for p in owned)
        active = [p for p in owned if not p.get("metadata", {}).get("deletionTimestamp")]
        result[name] = {
            "uid": metadata.get("uid"), "resource_version": metadata.get("resourceVersion"),
            "template_sha256": hashlib.sha256(json.dumps(
                item.get("spec", {}).get("template", {}), sort_keys=True,
                separators=(",", ":")).encode("utf-8")).hexdigest(),
            "ownership_sha256": hashlib.sha256(json.dumps(
                metadata.get("ownerReferences", []), sort_keys=True,
                separators=(",", ":")).encode("utf-8")).hexdigest(),
            "desired": int(item.get("spec", {}).get("replicas", 0)),
            "ready": sum(pod_ready(p) for p in active), "physical": len(owned),
            "pending": sum(p.get("status", {}).get("phase") == "Pending" for p in active),
            "terminating": terminating,
            "available": int(status.get("availableReplicas", 0)),
            "pod_uids": sorted(p.get("metadata", {}).get("uid") for p in owned),
        }
    return {"observed_epoch": time.time(), "context": args.kube_context,
            "namespace": args.namespace, "deployments": result,
            "physical_total": sum(x["physical"] for x in result.values()),
            "pending_total": sum(x["pending"] for x in result.values()),
            "terminating_total": sum(x["terminating"] for x in result.values()),
            "hpa_count": len(hpas.get("items", [])),
            "competing_scalers": sorted(set(competing))}


def admission(inventory, plan, snapshot=None, allowed_frontend=None):
    safety = plan["safety"]
    deployments = inventory.get("deployments", {})
    if "redis-cart" not in deployments or len(deployments) < 11:
        raise RuntimeError("admission: incomplete Deployment inventory including Redis")
    if deployments["redis-cart"].get("desired") != safety["redis_replicas"]:
        raise RuntimeError("admission: Redis replica count differs from registered baseline")
    if (safety["hpa_must_be_absent"] and inventory.get("hpa_count") != 0
            or inventory.get("competing_scalers")):
        raise RuntimeError("admission: HPA or competing scaler present")
    if inventory["physical_total"] > safety["max_total_app_pods_including_redis"]:
        raise RuntimeError("admission: physical Pod budget exceeded")
    if inventory["pending_total"] or inventory["terminating_total"]:
        raise RuntimeError("admission: Pending or Terminating Pod present")
    for name, item in deployments.items():
        if (not item.get("uid") or not item.get("resource_version")
                or not item.get("template_sha256") or not item.get("ownership_sha256")):
            raise RuntimeError("admission: missing Deployment identity: %s" % name)
        if item["ready"] != item["desired"] or item["physical"] != item["desired"]:
            raise RuntimeError("admission: Deployment is not physically READY: %s" % name)
    if snapshot is not None:
        if set(deployments) != set(snapshot["deployments"]):
            raise RuntimeError("admission: Deployment set changed")
        for name, original in snapshot["deployments"].items():
            live = deployments[name]
            if live["uid"] != original["uid"]:
                raise RuntimeError("admission: Deployment UID changed: %s" % name)
            if (live["template_sha256"] != original["template_sha256"]
                    or live["ownership_sha256"] != original["ownership_sha256"]):
                raise RuntimeError("admission: Deployment template or ownership changed: %s" % name)
            allowed = {original["desired"]}
            if name == "frontend" and allowed_frontend is not None:
                allowed.update(allowed_frontend)
            if live["desired"] not in allowed:
                raise RuntimeError("admission: external replica mutation: %s" % name)
    return True


def preflight_overall_status(capabilities):
    statuses = [item.get("status") for item in capabilities.values()]
    if not statuses or any(status not in {"PASS", "FAIL", "UNVERIFIED"} for status in statuses):
        return "FAIL"
    if "FAIL" in statuses:
        return "FAIL"
    if "UNVERIFIED" in statuses:
        return "UNVERIFIED"
    return "PASS"


def _load_preflight_probe():
    path = HERE / "run-profiling.py"
    spec = importlib.util.spec_from_file_location("cross_scenario_dependency_probes", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load shared read-only dependency probes")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def probe_sync_manifest(args, registry, coordinator):
    manifest_path = HERE.parent / "research" / "p2" / "cross_scenario_sync_manifest_v3.json"
    if not manifest_path.is_file():
        return {"status": "UNVERIFIED", "reason": "frozen v3 sync manifest is not present"}
    try:
        manifest = coordinator.read_json(manifest_path)
        builder_spec = importlib.util.spec_from_file_location(
            "cross_scenario_manifest_contract", HERE / "build_cross_scenario_sync_manifest.py"
        )
        if builder_spec is None or builder_spec.loader is None:
            raise RuntimeError("cannot load sync manifest allowlist")
        builder = importlib.util.module_from_spec(builder_spec)
        builder_spec.loader.exec_module(builder)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"status": "FAIL", "reason": "sync manifest cannot be read: %s" % exc}

    if (not isinstance(manifest, dict)
            or not isinstance(manifest.get("roles"), dict)
            or manifest.get("schema") != "cross-scenario-sync-manifest-v1"
            or manifest.get("source_of_truth") != "WSL repository"
            or set(manifest.get("roles", {})) != {"node_app", "loadgen"}):
        return {"status": "FAIL", "reason": "sync manifest identity or roles are invalid"}

    root = HERE.parent
    expected_roles = {
        "node_app": builder.NODE_APP_FILES,
        "loadgen": builder.LOADGEN_FILES,
    }
    role_results = {}
    for role, expected_paths in expected_roles.items():
        entries = manifest["roles"].get(role)
        if (not isinstance(entries, list)
                or any(not isinstance(entry, dict) for entry in entries)
                or [entry.get("path") for entry in entries] != list(expected_paths)):
            return {"status": "FAIL", "reason": "%s manifest allowlist differs" % role}
        for entry in entries:
            if (not isinstance(entry.get("sha256"), str)
                    or len(entry["sha256"]) != 64
                    or type(entry.get("executable")) is not bool):
                return {"status": "FAIL", "reason": "%s manifest entry is malformed" % role}
        role_results[role] = entries

    local_mismatches = builder.verify_manifest_entries(root, role_results["node_app"])
    if local_mismatches:
        if any(item["actual"] == "MISSING" for item in local_mismatches):
            return {"status": "UNVERIFIED", "reason": "node-app registry/source files are incomplete",
                    "mismatches": local_mismatches}
        return {"status": "FAIL", "reason": "node-app manifest hash mismatch",
                "mismatches": local_mismatches}

    registry_entry = next(
        entry for entry in role_results["node_app"]
        if entry["path"] == "research/p2/cross_scenario_registry_v3.json"
    )
    remote_registry = coordinator.read_json(root / registry_entry["path"])
    if coordinator.digest(remote_registry) != coordinator.digest(registry):
        return {"status": "FAIL", "reason": "frozen registry differs from executor input"}

    if not getattr(args, "loadgen_target", None):
        return {"status": "UNVERIFIED", "reason": "loadgen SSH target is not configured"}
    remote_entries = role_results["loadgen"]
    remote_paths = {
        entry["path"][len("load-testing/"):]: entry["sha256"]
        for entry in remote_entries
    }
    if any(not entry["path"].startswith("load-testing/") for entry in remote_entries):
        return {"status": "FAIL", "reason": "loadgen manifest path escapes its allowlist"}
    script = (
        "import hashlib,json,pathlib,sys; root=pathlib.Path(sys.argv[1]); "
        "names=json.loads(sys.argv[2]); "
        "print(json.dumps({n:hashlib.sha256((root/n).read_bytes()).hexdigest() "
        "for n in names},sort_keys=True))"
    )
    remote_command = shlex.join([
        "python3", "-c", script, args.remote_dir, json.dumps(sorted(remote_paths))
    ])
    try:
        remote_hashes = run_json(ssh_base(args) + [remote_command], timeout=60)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        return {"status": "UNVERIFIED", "reason": "loadgen manifest probe unavailable: %s" % exc}
    if remote_hashes != remote_paths:
        return {"status": "FAIL", "reason": "loadgen manifest hash mismatch",
                "expected": remote_paths, "actual": remote_hashes}
    return {
        "status": "PASS",
        "node_app_files": len(role_results["node_app"]),
        "loadgen_files": len(remote_entries),
        "manifest_sha256": coordinator.file_sha256(manifest_path),
        "loadgen_sha256": remote_hashes,
    }


def transition_admission(inventory, plan, snapshot, target_frontend):
    """Allow only the expected frontend Pod transition; keep all hard guards."""
    safety = plan["safety"]
    deployments = inventory.get("deployments", {})
    if (set(deployments) != set(snapshot["deployments"])
            or inventory.get("hpa_count") != 0 or inventory.get("competing_scalers")):
        raise RuntimeError("transition: ownership or Deployment set changed")
    if inventory.get("physical_total", safety["max_total_app_pods_including_redis"] + 1) \
            > safety["max_total_app_pods_including_redis"]:
        raise RuntimeError("transition: physical Pod budget exceeded")
    for name, original in snapshot["deployments"].items():
        live = deployments[name]
        if live.get("uid") != original["uid"]:
            raise RuntimeError("transition: Deployment UID changed: %s" % name)
        if (live.get("template_sha256") != original.get("template_sha256")
                or live.get("ownership_sha256") != original.get("ownership_sha256")):
            raise RuntimeError("transition: Deployment template or ownership changed: %s" % name)
        expected = target_frontend if name == "frontend" else original["desired"]
        if live.get("desired") != expected:
            raise RuntimeError("transition: external desired replica mutation: %s" % name)
        if name != "frontend" and (live.get("ready") != expected
                or live.get("physical") != expected or live.get("pending")
                or live.get("terminating")):
            raise RuntimeError("transition: background Deployment drift: %s" % name)
        for field in ("ready", "physical", "pending", "terminating"):
            if type(live.get(field)) is not int or live[field] < 0:
                raise RuntimeError("transition: invalid Pod state: %s/%s" % (name, field))
    return True


def workload_admission(inventory, plan, snapshot, target_frontend):
    transition_admission(inventory, plan, snapshot, target_frontend)
    frontend = inventory["deployments"]["frontend"]
    if (frontend["ready"] != target_frontend or frontend["physical"] != target_frontend
            or frontend["pending"] or frontend["terminating"]):
        raise RuntimeError("workload: frontend left stable target")
    return True


def clock_bound(args, samples=15):
    values = []
    for _ in range(samples):
        before = time.time_ns()
        remote_ns = int(subprocess.check_output(ssh_base(args) + ["date +%s%N"],
                                                text=True, timeout=30).strip())
        after = time.time_ns()
        midpoint = (before + after) / 2
        offset = (remote_ns - midpoint) / 1e9
        uncertainty = (after - before) / 2e9
        values.append((abs(offset) + uncertainty, offset, uncertainty))
    return min(values, key=lambda row: row[0])


def wait_ready(args, plan, snapshot, target_frontend, stable_sec, audit):
    deadline, stable_from, observations = time.monotonic() + stable_sec + 300, None, []
    stable_pod_uids, previous_completed_epoch = None, None
    next_poll = time.monotonic()
    max_gap = float(plan.get("timing", {}).get(
        "readiness_max_observation_gap_sec", 2 * plan["timing"]["poll_sec"]
    ))
    while time.monotonic() <= deadline:
        probe_started = time.monotonic()
        live = cluster_inventory(args)
        transition_admission(live, plan, snapshot, target_frontend)
        probe_completed = time.monotonic()
        completed_epoch = time.time()
        frontend = live["deployments"]["frontend"]
        healthy = (frontend["desired"] == target_frontend
                   and frontend["ready"] == target_frontend
                   and frontend["physical"] == target_frontend
                   and frontend["pending"] == 0 and frontend["terminating"] == 0)
        current_uids = tuple(frontend["pod_uids"])
        gap_ok = (previous_completed_epoch is None or
                  completed_epoch - previous_completed_epoch <= max_gap)
        identity_stable = stable_pod_uids is None or current_uids == stable_pod_uids
        observations.append({"observed_epoch": live["observed_epoch"], "healthy": healthy,
                             "inventory": live, "pod_identity_stable": identity_stable,
                             "observation_gap_ok": gap_ok,
                             "probe_duration_sec": probe_completed - probe_started,
                             "observation_completed_epoch": completed_epoch,
                             "max_observation_gap_sec": max_gap})
        if healthy:
            if not gap_ok or not identity_stable:
                stable_from = None
            stable_pod_uids = current_uids
            stable_from = stable_from or time.monotonic()
            if time.monotonic() - stable_from >= stable_sec:
                append_audit(audit, "READY_STABLE", frontend=target_frontend,
                             stable_sec=stable_sec)
                return live, observations
        else:
            stable_from, stable_pod_uids = None, None
        previous_completed_epoch = completed_epoch
        next_poll += plan["timing"]["poll_sec"]
        wait = min(
            max(0.0, next_poll - time.monotonic()),
            max(0.0, deadline - time.monotonic()),
        )
        if wait:
            time.sleep(wait)
    raise RuntimeError("READY stability timeout")


def scale_frontend(args, plan, snapshot, replicas, audit):
    live = cluster_inventory(args)  # admission immediately before mutation
    admission(live, plan, snapshot, {1, 2})
    current = live["deployments"]["frontend"]
    projected = live["physical_total"] - current["physical"] + replicas
    if projected > plan["safety"]["max_total_app_pods_including_redis"]:
        raise RuntimeError("scale would exceed physical Pod budget")
    if current["desired"] == replicas:
        return
    command = kubectl_base(args) + ["scale", "deployment/frontend", "--replicas=%d" % replicas,
                                    "--resource-version=%s" % current["resource_version"]]
    subprocess.run(command, check=True, timeout=30)
    append_audit(audit, "SCALE", service="frontend", before=current["desired"], after=replicas,
                 deployment_uid=current["uid"])


def restore_all(args, plan, snapshot, audit):
    append_audit(audit, "RESTORE_STARTED")
    live = cluster_inventory(args)
    if set(live["deployments"]) != set(snapshot["deployments"]):
        raise RuntimeError("MANUAL_RECOVERY_REQUIRED: Deployment set changed")
    for name, original in snapshot["deployments"].items():
        current = live["deployments"][name]
        if current["uid"] != original["uid"]:
            raise RuntimeError("MANUAL_RECOVERY_REQUIRED: Deployment UID changed: %s" % name)
        if (current.get("template_sha256") != original.get("template_sha256")
                or current.get("ownership_sha256") != original.get("ownership_sha256")):
            raise RuntimeError("MANUAL_RECOVERY_REQUIRED: Deployment template or ownership changed: %s" % name)
        if current["desired"] != original["desired"]:
            if name != "frontend":
                raise RuntimeError("MANUAL_RECOVERY_REQUIRED: background replica mutation: %s" % name)
            subprocess.run(kubectl_base(args) + ["scale", "deployment/%s" % name,
                           "--replicas=%d" % original["desired"],
                           "--resource-version=%s" % current["resource_version"]],
                           check=True, timeout=30)
            live = cluster_inventory(args)
    restore_started = time.time()
    deadline, stable_from = time.monotonic() + plan["timing"]["recovery_sec"] + 300, None
    history, stable_uids, previous_completed_epoch = [], None, None
    next_poll = time.monotonic()
    max_gap = float(plan.get("timing", {}).get(
        "readiness_max_observation_gap_sec", 2 * plan["timing"]["poll_sec"]
    ))
    while time.monotonic() <= deadline:
        probe_started = time.monotonic()
        live = cluster_inventory(args)
        target_frontend = snapshot["deployments"]["frontend"]["desired"]
        transition_admission(live, plan, snapshot, target_frontend)
        probe_completed = time.monotonic()
        completed_epoch = time.time()
        good = set(live["deployments"]) == set(snapshot["deployments"])
        for name, original in snapshot["deployments"].items():
            current = live["deployments"].get(name, {})
            good = good and (current.get("uid") == original["uid"]
                             and current.get("desired") == original["desired"]
                             and current.get("ready") == original["desired"]
                             and current.get("physical") == original["desired"]
                             and current.get("pending") == 0
                             and current.get("terminating") == 0)
        current_uids = {name: tuple(item["pod_uids"])
                        for name, item in live["deployments"].items()}
        gap_ok = (previous_completed_epoch is None or
                  completed_epoch - previous_completed_epoch <= max_gap)
        identity_stable = stable_uids is None or current_uids == stable_uids
        history.append({"observed_epoch": live["observed_epoch"], "healthy": bool(good),
                        "inventory": live, "pod_identity_stable": identity_stable,
                        "observation_gap_ok": gap_ok,
                        "probe_duration_sec": probe_completed - probe_started,
                        "observation_completed_epoch": completed_epoch,
                        "max_observation_gap_sec": max_gap})
        if good and gap_ok and identity_stable:
            stable_uids = current_uids
            stable_from = stable_from or time.monotonic()
            if time.monotonic() - stable_from >= plan["timing"]["recovery_sec"]:
                fresh = cluster_inventory(args)  # independent observation after interval
                admission(fresh, plan, snapshot, {target_frontend})
                if fresh["observed_epoch"] <= restore_started:
                    raise RuntimeError("MANUAL_RECOVERY_REQUIRED: stale restore observation")
                if any(fresh["deployments"][name]["desired"] != original["desired"]
                       or tuple(fresh["deployments"][name]["pod_uids"]) != current_uids[name]
                       for name, original in snapshot["deployments"].items()):
                    raise RuntimeError("MANUAL_RECOVERY_REQUIRED: fresh restore inventory changed")
                fresh["transition_history"] = history
                fresh["fresh_after_epoch"] = restore_started
                append_audit(audit, "RESTORE_VERIFIED")
                return fresh
        else:
            stable_from, stable_uids = None, None
        previous_completed_epoch = completed_epoch
        next_poll += plan["timing"]["poll_sec"]
        wait = min(
            max(0.0, next_poll - time.monotonic()),
            max(0.0, deadline - time.monotonic()),
        )
        if wait:
            time.sleep(wait)
    raise RuntimeError("MANUAL_RECOVERY_REQUIRED: restore stability timeout")


def remote_abort(args, remote_path):
    script = '''import json,os,pathlib,signal,time
p=pathlib.Path(MARKER)
if not p.is_file(): raise RuntimeError('missing process identity')
m=json.loads(p.read_text()); pg=int(m['pgid'])
stat=pathlib.Path('/proc')/str(pg)/'stat'
def members():
 out=[]
 for x in pathlib.Path('/proc').iterdir():
  if not x.name.isdigit(): continue
  try:
   f=(x/'stat').read_text().split(') ',1)[1].split()
   if int(f[2])==pg and f[0] != 'Z': out.append(x.name)
  except (OSError,ValueError,IndexError): pass
 return out
active=members()
if not active: print('REMOTE_STOP_CONFIRMED'); raise SystemExit(0)
if not stat.is_file(): raise RuntimeError('process group leader missing with active members')
fields=stat.read_text().split(') ',1)[1].split()
if fields[19] != str(m['start_ticks']) or int(fields[2]) != pg or int(fields[3]) != pg:
 raise RuntimeError('process identity changed or not an isolated session')
os.killpg(pg,signal.SIGTERM)
for _ in range(20):
 if not members(): break
 time.sleep(.5)
if members():
 if not stat.is_file(): raise RuntimeError('process leader disappeared before SIGKILL')
 fields=stat.read_text().split(') ',1)[1].split()
 if fields[19] != str(m['start_ticks']) or int(fields[2]) != pg or int(fields[3]) != pg:
  raise RuntimeError('process identity changed before SIGKILL')
 os.killpg(pg,signal.SIGKILL); time.sleep(1)
if members(): raise RuntimeError('remote process group still active')
print('REMOTE_STOP_CONFIRMED')
'''.replace('MARKER', repr(remote_path + '/process_identity.json'))
    result = subprocess.run(ssh_base(args) + [shlex.join(["python3", "-c", script])],
                            timeout=30, check=True, text=True, capture_output=True)
    if result.stdout.strip() != "REMOTE_STOP_CONFIRMED":
        raise RuntimeError("remote workload stop was not confirmed")


def period_abort_rules(plan):
    return {"max_dropped": plan["safety"]["max_dropped"],
            "max_http_error_fraction": plan["safety"]["max_http_error_fraction"],
            "max_client_p95_ms": plan["safety"]["max_client_p95_ms"],
            "window_sec": 30, "min_requests": 20,
            "min_lag_samples": 20, "max_scheduling_p99_ms": 1000,
            "min_loadgen_available_mib": 256, "max_sampler_gap_sec": 3}


def run_period(args, registry, pair, level, index, output, snapshot, audit, execution_id):
    plan, timing = registry["plan"], registry["plan"]["timing"]
    replicas = pair["treatment_levels"][level]
    scale_frontend(args, plan, snapshot, replicas, audit)
    before, transition_history = wait_ready(args, plan, snapshot, replicas,
                                             timing["treatment_ready_sec"], audit)
    bound, offset, uncertainty = clock_bound(args)
    if bound > plan["safety"]["max_clock_error_sec"]:
        raise RuntimeError("clock bound exceeds registered maximum")
    period_name = "period-%d-%s" % (index + 1, level)
    local = output / period_name
    remote = registry["plan"]["remote_output_dir"] + "/" + pair["pair_id"] + "/" + period_name
    profile = {"protocol": "cross_scenario_intervention_v3", "repeat": index + 1,
               "execution_id": execution_id, "pair_id": pair["pair_id"],
               "period_index": index, "period_level": level,
               "replicas": {name: item["desired"] for name, item in before["deployments"].items()},
               "schedule": [],
               "abort_rules": period_abort_rules(plan)}
    env = {"PROFILE_CELL_JSON": json.dumps(profile, separators=(",", ":")),
           "COLLECTION_LOCK_JSON": json.dumps(registry["source_hashes"], separators=(",", ":")),
           "COLLECTION_PROTOCOL_VERSION": "cross-scenario-intervention-v3",
           "TRACE_SAMPLING_PERCENTAGE": "10", "LOAD_MULTIPLIER": str(pair["load_multiplier"]),
           "DRAIN_SEC": str(timing["drain_sec"]), "NAMESPACE": args.namespace}
    command = ["env"] + ["%s=%s" % item for item in env.items()] + [
        "setsid", "timeout", "--signal=TERM", "--kill-after=15s",
        str(timing["duration_sec"] + timing["drain_sec"] + 1920),
        "bash", args.remote_dir + "/run-profile-loadgen.sh", pair["scenario"], str(pair["seed"]),
        str(timing["duration_sec"]), "5", str(args.max_concurrent), remote]
    started = time.time()
    process = subprocess.Popen(ssh_base(args) + [shlex.join(command)])
    violation = None
    try:
        while process.poll() is None:
            live = cluster_inventory(args)
            workload_admission(live, plan, snapshot, replicas)
            time.sleep(timing["poll_sec"])
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)
    except BaseException:
        try:
            remote_abort(args, remote)
        except Exception as stop_exc:
            raise RemoteStopUnconfirmed("MANUAL_RECOVERY_REQUIRED: remote stop unconfirmed") from stop_exc
        raise
    completed = time.time()
    local.mkdir(parents=True, exist_ok=False)
    subprocess.run(["rsync", "-a", "-e", shlex.join(ssh_base(args)[:-1]),
                    args.loadgen_target + ":" + remote + "/", str(local) + "/"],
                   check=True, timeout=600)
    after = cluster_inventory(args)
    workload_admission(after, plan, snapshot, replicas)
    return build_period_evidence(registry, pair, level, execution_id, started, completed,
                                 before, after, local, bound, offset, uncertainty,
                                 transition_history)


def read_client_rows(path):
    with Path(path).open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def nearest_rank(values, fraction):
    values = sorted(values)
    if not values:
        raise ValueError("no completed client latency observations")
    return values[max(0, math.ceil(fraction * len(values)) - 1)]


NODE_FIELDS = ("cpu_cores", "cpu_sidecar_cores", "cpu_throttle_ratio", "mem_bytes",
               "net_rx_bps", "net_tx_bps", "cpu_request_cores", "cpu_limit_cores",
               "restarts_total", "replicas", "replicas_desired")
MISSING_PREFLIGHT_CAPABILITIES = (
    "prometheus_targets_labels_freshness_and_auth_lifetime",
    "jaeger_api_frontend_sampling_and_query_coverage",
    "kubernetes_worker_and_observability_clock_bounds",
    "remote_sync_manifest_parity_across_all_hosts",
)


def _canonical_trace_evidence(registry, pair, root):
    coordinator = load_coordinator()
    arrivals = coordinator.load_module(HERE / "arrival_models.py")
    config = coordinator.scaled_config(HERE, pair["scenario"], pair["load_multiplier"])
    trace = arrivals.build_trace(config, pair["trace_identity"]["duration_sec"], pair["seed"])
    if (coordinator.digest(trace["events"]) != pair["trace_identity"]["events_sha256"]
            or coordinator.digest(trace["rate"]) != pair["trace_identity"]["rate_sha256"]):
        raise ValueError("registered canonical trace cannot be reproduced")
    trace_hash = arrivals.trace_identity(trace)
    trace_meta = json.loads((root / "trace_meta.json").read_text(encoding="utf-8"))
    started = json.loads((root / "driver_started.json").read_text(encoding="utf-8"))
    if (trace_meta.get("trace_sha256") != trace_hash or started.get("trace_sha256") != trace_hash
            or trace_meta.get("n_events") != len(trace["events"])):
        raise ValueError("executed trace hash differs from canonical trace")
    events = read_client_rows(root / "arrival_trace.csv")
    if len(events) != len(trace["events"]):
        raise ValueError("executed arrival trace event count mismatch")
    for actual, expected in zip(events, trace["events"]):
        if (float(actual["t"]) != round(expected["t"], 4)
                or actual["kind"] != expected["kind"]
                or str(actual["source"]) != str(expected["source"])
                or int(actual["size"]) != expected["size"] or actual["state"] != expected["state"]):
            raise ValueError("executed arrival_trace.csv differs from canonical events")
    rates = read_client_rows(root / "designed_rate.csv")
    if len(rates) != len(trace["rate"]):
        raise ValueError("executed designed rate length mismatch")
    for actual, expected in zip(rates, trace["rate"]):
        if (int(actual["t"]) != expected["t"] or actual["state"] != expected["state"]
                or float(actual["lambda_sessions"]) != round(expected["lambda_sessions"], 5)
                or float(actual["expected_rps"]) != round(expected["expected_rps"], 5)):
            raise ValueError("executed designed_rate.csv differs from canonical rate")
    return trace, trace_hash, started


def _classify_requests(rows):
    unfinished = sum(bool(row.get("censored_at")) or row.get("error") == "right_censored"
                     for row in rows)
    timeouts = sum(not row.get("censored_at") and
                   "timeout" in str(row.get("error", "")).lower() for row in rows)
    errors = sum(not row.get("censored_at")
                 and "timeout" not in str(row.get("error", "")).lower()
                 and (bool(row.get("error")) or int(float(row.get("status") or 0)) >= 400)
                 for row in rows)
    return unfinished, timeouts, errors, len(rows) - unfinished - timeouts - errors


def _latency_summary(rows, slo):
    values = [float(row["latency_ms"]) for row in rows
              if row.get("latency_ms") not in (None, "") and not row.get("censored_at")]
    if not values:
        raise ValueError("latency population is empty")
    return {"operations": len(values), "p95_ms": nearest_rank(values, .95),
            "slo_exceedance_rate": sum(value > slo for value in values) / len(values)}


def validate_session_emission(pair, trace, sessions, requests, driver, origin):
    """Reconcile each scheduled arrival and its top-level operations."""
    events = trace["events"]
    prefix = "%s-%s-" % (pair["scenario"], pair["seed"])
    by_id, outcome_counts = {}, {"completed": 0, "driver_exception": 0,
                                 "right_censored": 0, "dropped": 0}
    for row in sessions:
        identity = row["session_id"]
        suffix = identity[len(prefix):] if identity.startswith(prefix) else ""
        if not suffix.isdigit() or str(int(suffix)) != suffix:
            raise ValueError("invalid emitted session identity")
        index = int(suffix)
        if index >= len(events) or identity in by_id:
            raise ValueError("duplicate or unregistered emitted session")
        event = events[index]
        scheduled = float(row["scheduled_ts"])
        if (not math.isfinite(scheduled) or abs(scheduled - (origin + event["t"])) > 1e-6
                or row["kind"] != event["kind"] or row["source"] != str(event["source"])
                or int(row["planned_size"]) != event["size"]):
            raise ValueError("emitted session differs from registered arrival")
        planned = (event["size"] + (3 if pair["scenario"] == "pareto" else 1)
                   if event["kind"] == "session" else 1)
        if int(row["planned_requests"]) != planned:
            raise ValueError("session planned operation count mismatch")
        dropped = int(row["dropped"])
        outcome = row["outcome"]
        if dropped not in (0, 1) or outcome not in outcome_counts or (outcome == "dropped") != bool(dropped):
            raise ValueError("invalid emitted session outcome")
        actual_size = int(row["actual_size"])
        if actual_size < 0 or actual_size > planned or (outcome == "completed" and actual_size != planned):
            raise ValueError("session actual operation count mismatch")
        if dropped:
            if row["actual_start_ts"] or actual_size:
                raise ValueError("dropped session has execution evidence")
        else:
            actual_start, lag = float(row["actual_start_ts"]), float(row["lag_ms"])
            if (not math.isfinite(actual_start) or not math.isfinite(lag) or lag < 0
                    or abs((actual_start - scheduled) * 1000 - lag) > 1000):
                raise ValueError("invalid session start or scheduling lag")
        if (outcome == "right_censored") != bool(row["censored_at"]):
            raise ValueError("session censoring mismatch")
        outcome_counts[outcome] += 1
        by_id[identity] = [row, 0]
    if len(by_id) != len(events):
        raise ValueError("missing registered emitted session")
    request_ids = set()
    for row in requests:
        identity, request_id = row["session_id"], row["request_id"]
        if (identity not in by_id or not request_id.isdigit() or int(request_id) <= 0
                or str(int(request_id)) != request_id or request_id in request_ids):
            raise ValueError("invalid request/session identity")
        request_ids.add(request_id)
        session = by_id[identity]
        if not session[0]["actual_start_ts"] or float(row["t_start"]) < float(session[0]["actual_start_ts"]) - .001:
            raise ValueError("request precedes emitted session")
        session[1] += 1
    if request_ids != {str(index) for index in range(1, len(requests) + 1)}:
        raise ValueError("non-contiguous request identities")
    if any(int(row["actual_size"]) != count for row, count in by_id.values()):
        raise ValueError("session/request operation conservation failed")
    expected = {"planned": len(events), "started": len(events) - outcome_counts["dropped"],
                "dropped": outcome_counts["dropped"], "completed": outcome_counts["completed"],
                "failed": outcome_counts["driver_exception"], "unfinished": outcome_counts["right_censored"],
                "sessions_started": len(events) - outcome_counts["dropped"],
                "sessions_completed": outcome_counts["completed"],
                "driver_exceptions": outcome_counts["driver_exception"],
                "session_censored": outcome_counts["right_censored"]}
    if any(driver.get(key) != value for key, value in expected.items()):
        raise ValueError("driver/session outcome conservation failed")
    if driver.get("execution_logging_error"):
        raise ValueError("driver execution logging or safety abort")
    return expected


def build_period_evidence(registry, pair, level, execution_id, started, completed,
                          before, after, root, bound, offset, uncertainty,
                          transition_history=None):
    plan, measurement = registry["plan"], registry["plan"]["measurement"]
    trace, trace_hash, driver_started = _canonical_trace_evidence(registry, pair, root)
    requests_all = read_client_rows(root / "client_requests.csv")
    sessions = read_client_rows(root / "sessions.csv")
    meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
    driver = json.loads((root / "driver_report.json").read_text(encoding="utf-8"))
    if (meta.get("scenario") != pair["scenario"] or meta.get("seed") != pair["seed"]
            or meta.get("duration_sec") != pair["trace_identity"]["duration_sec"]
            or driver.get("scenario") != pair["scenario"] or driver.get("seed") != pair["seed"]
            or driver.get("duration") != pair["trace_identity"]["duration_sec"]
            or float(meta.get("load_multiplier", -1)) != float(pair["load_multiplier"])
            or meta.get("profiling", {}).get("execution_id") != execution_id
            or meta.get("profiling", {}).get("pair_id") != pair["pair_id"]
            or meta.get("profiling", {}).get("period_level") != level
            or meta.get("profiling", {}).get("abort_rules") != period_abort_rules(plan)):
        raise ValueError("executed trace identity differs from registered trace")
    origin = float(driver["trace_start_epoch"])
    if (origin != float(driver_started["trace_start_epoch"])
            or int(meta.get("start")) != math.floor(origin)
            or driver_started.get("scenario") != pair["scenario"]
            or driver_started.get("seed") != pair["seed"]
            or meta.get("locust_exit_code") != 0
            or driver.get("trace_events_total") != len(trace["events"])):
        raise ValueError("actual driver clock or trace counter mismatch")
    expected_code = registry["source_hashes"]
    required_code = {"locustfile.py", "arrival_models.py", "collect_metrics.py",
                     "run-profile-loadgen.sh", pair["scenario"] + ".py"}
    if set(meta.get("code_sha256", {})) != required_code:
        raise ValueError("loadgen code hash set is incomplete")
    for name, actual in meta["code_sha256"].items():
        candidates = [value for path, value in expected_code.items()
                      if Path(path).name == name]
        if not candidates or actual not in candidates:
            raise ValueError("loadgen source identity mismatch: %s" % name)
    duration = pair["trace_identity"]["duration_sec"]
    if (driver.get("planned") != len(trace["events"])
            or driver.get("started", 0) + driver.get("dropped", 0) != driver.get("planned")
            or len(sessions) != driver.get("planned")
            or sum(int(row["dropped"]) for row in sessions) != driver.get("dropped")
            or driver.get("unfinished") != driver.get("started", 0) - driver.get("completed", 0)
               - driver.get("failed", 0)
            or len(requests_all) != driver.get("requests_started")
            or driver.get("requests_started") != driver.get("requests_completed", 0)
               + driver.get("request_censored", 0)):
        raise ValueError("driver/session/request conservation failed")
    validate_session_emission(pair, trace, sessions, requests_all, driver, origin)
    population_end = origin + duration
    requests = [row for row in requests_all if origin <= float(row["t_start"]) < population_end]
    if not requests:
        raise ValueError("registered start-cohort request population is empty")
    unfinished, timeouts, errors, completions = _classify_requests(requests)
    starts = len(requests)
    slo = float(measurement["slo_threshold_ms"])
    period_latency = _latency_summary(requests, slo)
    window_sec, window_count = plan["timing"]["window_sec"], plan["timing"]["valid_window_count"]
    window_metrics = []
    for index in range(window_count):
        left, right = origin + index * window_sec, origin + (index + 1) * window_sec
        rows = [row for row in requests if left <= float(row["t_start"]) < right]
        if rows:
            summary = dict(_latency_summary(rows, slo), status="TRAFFIC")
        else:
            summary = {"operations": 0, "p95_ms": None, "slo_exceedance_rate": None,
                       "status": "NO_TRAFFIC"}
        summary.update({"index": index, "start_epoch": left, "end_epoch": right})
        window_metrics.append(summary)
    spans_path = root / "jaeger_server_spans.csv"
    span_rows = read_client_rows(spans_path) if spans_path.is_file() else []
    frontend_spans = [row for row in span_rows if row.get("service") == "frontend"
                      and origin <= float(row["timestamp"]) < population_end]
    span_latencies = [float(row["latency_ms"]) for row in frontend_spans if row.get("latency_ms")]
    node_rows = read_client_rows(root / "node_windows_30s.csv")
    expected_services = set(before["deployments"])
    expected_keys = {(index, service, field) for index in range(window_count)
                     for service in expected_services for field in NODE_FIELDS}
    actual_keys = set()
    seen_rows = set()
    for row in node_rows:
        stamp = float(row["window_end"])
        index = round((stamp - origin) / window_sec) - 1
        if (0 <= index < window_count and row["service"] in expected_services
                and abs(stamp - (origin + (index + 1) * window_sec)) <= .001):
            row_key = (index, row["service"])
            if row_key in seen_rows:
                raise ValueError("duplicate Prometheus window/service")
            seen_rows.add(row_key)
            for field in NODE_FIELDS:
                if row.get(field) not in (None, ""):
                    value = float(row[field])
                    if not math.isfinite(value):
                        raise ValueError("non-finite Prometheus metric")
                    actual_keys.add((index, row["service"], field))
    prometheus_fraction = len(actual_keys) / len(expected_keys)
    collect_report = json.loads((root / "collect_report.json").read_text(encoding="utf-8"))
    frontend_service = collect_report.get("jaeger_services", {}).get("frontend")
    if not frontend_service:
        raise ValueError("Jaeger frontend query was not registered")
    failed_frontend = [item for item in collect_report.get("jaeger_failed_queries", [])
                       if item.get("service") in ("frontend", frontend_service)]
    if collect_report.get("jaeger_truncated_windows", 0):
        raise ValueError("Jaeger queries were truncated")
    jaeger_query_fraction = 0.0 if failed_frontend else 1.0
    traffic_windows = {item["index"] for item in window_metrics if item["status"] == "TRAFFIC"}
    sampled_windows = {int((float(row["timestamp"]) - origin) // window_sec)
                       for row in frontend_spans
                       if 0 <= float(row["timestamp"]) - origin < window_count * window_sec}
    jaeger_window_fraction = (len(sampled_windows & traffic_windows) / len(traffic_windows)
                              if traffic_windows else None)
    jaeger_sample_adequate = (len(frontend_spans) >= 30
                              and (jaeger_window_fraction is None
                                   or jaeger_window_fraction >= (2 / 3)))
    offered = starts / duration
    achieved = (completions + errors) / duration
    pod_seconds = sum(item["ready"] for item in before["deployments"].values()) * duration
    if (driver.get("dropped", 0) > plan["safety"]["max_dropped"]
            or errors / starts > plan["safety"]["max_http_error_fraction"]
            or period_latency["p95_ms"] > plan["safety"]["max_client_p95_ms"]):
        raise ValueError("post-period safety acceptance failed")
    evidence = {"level": level, "execution_id": execution_id, "workload_seed": pair["seed"],
            "trace_identity": pair["trace_identity"], "started_epoch": started,
            "completed_epoch": completed, "cluster_before": before, "cluster_after": after,
            "transition_history": transition_history or [],
            "client_counts": {"starts": starts, "completions": completions, "errors": errors,
                              "timeouts": timeouts, "unfinished": unfinished},
            "generator_counts": {key: driver.get(key) for key in
                                 ("planned", "started", "dropped", "completed", "failed",
                                  "unfinished", "requests_started", "requests_completed",
                                  "request_censored")},
            "measurement": {"client_operation": measurement["client_operation"],
                            "request_population": measurement["request_population"],
                            "p95_definition": measurement["p95_definition"],
                            "slo_threshold_ms": slo,
                            "window_definition": measurement["window_definition"],
                            "denominator_definition": measurement["denominator_definition"]},
            "metrics": {"client_p95_ms": period_latency["p95_ms"],
                        "slo_exceedance_rate": period_latency["slo_exceedance_rate"],
                        "http_error_rate": errors / starts, "timeout_rate": timeouts / starts,
                        "achieved_rps": achieved, "offered_rps": offered,
                        "pod_seconds": pod_seconds,
                        "server_span_p95_ms": nearest_rank(span_latencies, .95)},
            "window_metrics": window_metrics,
            "coverage": {"prometheus_fraction": prometheus_fraction,
                         "jaeger_fraction": jaeger_query_fraction,
                         "jaeger_window_fraction": jaeger_window_fraction,
                         "jaeger_sample_adequate": jaeger_sample_adequate,
                         "frontend_server_spans": len(frontend_spans),
                         "trace_parity_fraction": 1.0 if trace_hash else 0.0},
            "clock": {"error_bound_sec": bound, "offset_sec": offset,
                      "uncertainty_sec": uncertainty}}
    coordinator = load_coordinator()
    evidence["raw_measurement_sha256"] = coordinator.digest({
        key: evidence[key] for key in ("trace_identity", "client_counts", "generator_counts",
                                       "metrics", "window_metrics", "coverage", "measurement")})
    return evidence


def artifacts(root, coordinator):
    records = []
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and path.name not in ("pair_result.json", "executor_checkpoint.json"):
            records.append({"path": path.relative_to(root).as_posix(),
                            "sha256": coordinator.file_sha256(path), "bytes": path.stat().st_size})
    return records


def run_with_restore(run_work, restore):
    """Run acquisition and always restore; a restore error takes precedence."""
    failure, value = None, None
    try:
        value = run_work()
    except BaseException as exc:
        failure = exc
    if isinstance(failure, RemoteStopUnconfirmed):
        raise failure
    restored = restore()
    if failure is not None:
        raise failure
    return value, restored


def verify_remote_sources(args, source_hashes):
    names = ("locustfile.py", "arrival_models.py", "collect_metrics.py", "calibration.py",
             "run-profile-loadgen.sh", "scenarios/nhpp.py", "scenarios/mmpp.py",
             "scenarios/onoff.py", "scenarios/pareto.py")
    expected = {name: source_hashes[name] for name in names}
    script = ("import hashlib,json,pathlib,sys; root=pathlib.Path(sys.argv[1]); "
              "names=json.loads(sys.argv[2]); "
              "print(json.dumps({n:hashlib.sha256((root/n).read_bytes()).hexdigest() "
              "for n in names},sort_keys=True))")
    command = shlex.join(["python3", "-c", script, args.remote_dir, json.dumps(names)])
    actual = run_json(ssh_base(args) + [command], timeout=60)
    if actual != expected:
        raise RuntimeError("loadgen source hashes differ from registry")
    return actual


def validate_campaign_inventory(inventory, plan, pair, expected_background, coordinator):
    admission(inventory, plan)
    if expected_background is not None and coordinator.background_reference(inventory) != expected_background:
        raise RuntimeError("campaign background reference changed")
    frontend = inventory["deployments"]["frontend"]
    projected = inventory["physical_total"] - frontend["physical"] + max(pair["treatment_levels"].values())
    if projected > plan["safety"]["max_total_app_pods_including_redis"]:
        raise RuntimeError("preflight: treatment exceeds physical Pod budget")


def read_only_preflight(args, registry, pair, coordinator):
    coordinator.validate_registry(registry)
    if coordinator.source_hashes(HERE) != registry["source_hashes"]:
        raise RuntimeError("local source hashes differ from immutable registry")
    nodes = run_json(kubectl_base(args) + ["get", "nodes", "-o", "json"])
    node_items = nodes.get("items", [])
    if not node_items or any(
            not any(c.get("type") == "Ready" and c.get("status") == "True"
                    for c in node.get("status", {}).get("conditions", []))
            for node in node_items):
        raise RuntimeError("preflight: Kubernetes nodes are not all Ready")
    namespace = run_json(["kubectl", "--context", args.kube_context, "--request-timeout=15s",
                          "get", "namespace", args.namespace, "-o", "json"])
    if (namespace.get("metadata", {}).get("name") != args.namespace
            or namespace.get("status", {}).get("phase") != "Active"):
        raise RuntimeError("preflight: namespace is not Active")
    lock_name = "cross-scenario-executor-lock"
    cluster_auth = ["kubectl", "--context", args.kube_context, "--request-timeout=15s"]
    namespace_auth = kubectl_base(args)
    auth_checks = (
        (cluster_auth + ["auth", "can-i", "list", "nodes"], "list nodes"),
        (cluster_auth + ["auth", "can-i", "get", "namespace", args.namespace],
         "get namespace"),
        (namespace_auth + ["auth", "can-i", "list", "deployments"], "list deployments"),
        (namespace_auth + ["auth", "can-i", "list", "pods"], "list pods"),
        (namespace_auth + ["auth", "can-i", "list", "hpa"], "list HPA"),
        (namespace_auth + ["auth", "can-i", "get", "configmap", lock_name], "get lock"),
        (namespace_auth + ["auth", "can-i", "update", "deployments/scale"],
         "update deployment scale"),
        (namespace_auth + ["auth", "can-i", "create", "configmaps"], "create lock"),
        (namespace_auth + ["auth", "can-i", "delete", "configmaps"], "delete lock"),
        (namespace_auth + ["auth", "can-i", "create", "pods/exec"], "exec into Pods"),
        (cluster_auth + ["auth", "can-i", "list", "telemetry", "--all-namespaces"],
         "list Telemetry across namespaces"),
    )
    for command, label in auth_checks:
        allowed = subprocess.run(command, check=True, timeout=20,
                                  stdout=subprocess.PIPE, text=True).stdout.strip().lower()
        if allowed != "yes":
            raise RuntimeError("preflight RBAC denied: %s" % label)
    existing = subprocess.check_output(kubectl_base(args) + ["get", "configmap", lock_name,
                                      "--ignore-not-found", "-o", "name"], text=True,
                                      timeout=20).strip()
    if existing:
        raise RuntimeError("another executor lock exists on this cluster/namespace")
    inventory = cluster_inventory(args)
    expected_background = getattr(args, "background_reference_json", None)
    if expected_background is not None:
        expected_background = json.loads(expected_background)
    validate_campaign_inventory(inventory, registry["plan"], pair, expected_background, coordinator)
    probe_module = _load_preflight_probe()
    probe_args = type("DependencyProbeArgs", (), {
        "ssh_target": args.loadgen_target,
        "observability_ssh_target": getattr(args, "observability_target", None),
        "k3s_ssh_target": getattr(args, "k3s_target", None),
        "ssh_key": args.ssh_key,
        "remote_dir": args.remote_dir,
        "kube_context": args.kube_context,
        "namespace": args.namespace,
        "max_clock_skew_ms": min(
            100, int(registry["plan"]["safety"]["max_clock_error_sec"] * 1000)
        ),
        "required_monitoring_ttl_sec": (
            registry.get("runtime", {}).get("total_lower_bound_sec", 0)
            + registry["plan"]["timing"]["recovery_sec"]
        ),
    })()
    raw_capabilities = probe_module.probe_new_pilot_dependencies(
        probe_args,
        {"max_clock_error_sec": registry["plan"]["safety"]["max_clock_error_sec"]},
    )
    if not isinstance(raw_capabilities, dict):
        raise RuntimeError("shared dependency probe returned an invalid capability map")
    capabilities = {}
    for name in ("locust", "prometheus", "jaeger", "clock", "instrumentation"):
        raw = raw_capabilities.get(name, {})
        if not isinstance(raw, dict):
            capabilities[name] = {
                "status": "FAIL", "reason": "dependency probe returned malformed capability",
                "evidence_origin": "remote_probe",
            }
            continue
        normalized = {
            "status": raw.get("status", "UNVERIFIED"),
            "evidence_origin": "remote_probe",
        }
        for field in ("reason", "failure_class"):
            if raw.get(field):
                normalized[field] = raw[field]
        if raw.get("status") == "PASS":
            normalized["evidence"] = {
                key: value for key, value in raw.items()
                if key not in ("status", "reason", "failure_class")
            }
        capabilities[name] = normalized
    capabilities["sync_manifest"] = probe_sync_manifest(args, registry, coordinator)
    required_implementations = {
        "shared_dependency_probe": callable(
            getattr(probe_module, "probe_new_pilot_dependencies", None)
        ),
        "prometheus_job_parser": callable(getattr(probe_module, "prometheus_job_names", None)),
        "effective_envoy_sampling_parser": callable(
            getattr(probe_module, "envoy_random_sampling_percentages", None)
        ),
        "sync_manifest_probe": callable(probe_sync_manifest),
    }
    implementation_complete = all(required_implementations.values())
    if not implementation_complete:
        capabilities["implementation"] = {
            "status": "FAIL", "evidence_origin": "local_implementation",
            "missing": sorted(name for name, present in required_implementations.items()
                              if not present),
        }
    overall_status = preflight_overall_status(capabilities)
    remote_status = preflight_overall_status({
        key: value for key, value in capabilities.items() if key != "implementation"
    })
    return {
        "schema": "cross-scenario-read-only-preflight-v2",
        "status": overall_status,
        "implementation": {
            "complete": implementation_complete,
            "contract_version": "cross-scenario-read-only-preflight-v2",
            "capabilities": required_implementations,
        },
        "offline_fixture_verification": "NOT_USED_AS_REMOTE_EVIDENCE",
        "remote_verification_status": remote_status,
        "capabilities": capabilities,
        "verified_checks": [
            "registry_and_local_source_identity",
            "kubernetes_api_nodes_namespace_and_rbac",
            "original_inventory_ownership_budget_and_competing_scalers",
            "executor_lock_absent",
        ],
        "evidence": {
            "context": args.kube_context,
            "namespace": args.namespace,
            "inventory": inventory,
        },
        "unverified_capabilities": sorted(
            name for name, value in capabilities.items() if value.get("status") == "UNVERIFIED"
        ),
        "failed_capabilities": sorted(
            name for name, value in capabilities.items() if value.get("status") == "FAIL"
        ),
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--pair-id", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--kube-context", required=True)
    parser.add_argument("--namespace", default="online-boutique")
    parser.add_argument("--loadgen-target", required=True)
    parser.add_argument("--observability-target")
    parser.add_argument("--k3s-target")
    parser.add_argument("--ssh-key", required=True)
    parser.add_argument("--remote-dir", default="/home/ubuntu/load-testing")
    parser.add_argument("--max-concurrent", type=int, default=2000)
    parser.add_argument("--background-reference-json")
    return parser.parse_args(argv)


def main(argv=None):
    args, coordinator = parse_args(argv), load_coordinator()
    registry = coordinator.read_json(args.registry)
    pair = next((item for item in registry["pairs"] if item["pair_id"] == args.pair_id), None)
    if pair is None:
        raise ValueError("pair is not registered")
    preflight = read_only_preflight(args, registry, pair, coordinator)
    print(json.dumps(preflight, indent=2, sort_keys=True))
    if preflight["status"] != "PASS":
        return 2
    if args.preflight_only:
        return 0
    if not args.approve_live:
        raise RuntimeError("direct live executor use requires --approve-live")
    lock_name = "cross-scenario-executor-lock"
    lock_owner = uuid.uuid4().hex
    restore_verified = False

    def handle_sigterm(signum, frame):
        raise KeyboardInterrupt("received SIGTERM")

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        subprocess.run(kubectl_base(args) + ["create", "configmap", lock_name,
                       "--from-literal=owner=" + lock_owner,
                       "--from-literal=pair_id=" + pair["pair_id"]], check=True, timeout=30)
        snapshot = cluster_inventory(args)
        expected_background = (json.loads(args.background_reference_json)
                               if args.background_reference_json is not None else None)
        validate_campaign_inventory(snapshot, registry["plan"], pair, expected_background, coordinator)
        output = Path(args.output)
        output.mkdir(parents=True, exist_ok=False)
        audit, checkpoint = output / "audit.jsonl", output / "executor_checkpoint.json"
        execution_id, started = uuid.uuid4().hex, time.time()
        periods, washout_evidence = [], []
        atomic_json(coordinator, checkpoint, {"state": "SNAPSHOTTED", "execution_id": execution_id,
                                              "pair_id": pair["pair_id"], "snapshot": snapshot,
                                              "source_hashes": registry["source_hashes"]})
        append_audit(audit, "SNAPSHOT_COMMITTED", execution_id=execution_id)
    except BaseException as setup_exc:
        try:
            release_executor_lock(args, lock_name, lock_owner)
        except Exception as cleanup_exc:
            raise RuntimeError("pre-mutation setup failed and executor lock cleanup was not verified") from cleanup_exc
        raise

    baseline_target, baseline_evidence = 1, {}
    def acquire():
        scale_frontend(args, registry["plan"], snapshot, baseline_target, audit)
        baseline_inventory, baseline_history = wait_ready(
            args, registry["plan"], snapshot, baseline_target,
            registry["plan"]["timing"]["baseline_ready_sec"], audit)
        baseline_evidence.update({
            "vector": {name: (baseline_target if name == "frontend" else item["desired"])
                       for name, item in snapshot["deployments"].items()},
            "stable_inventory": baseline_inventory,
            "transition_history": baseline_history})
        for index, level in enumerate(pair["period_order"]):
            atomic_json(coordinator, checkpoint, {"state": "MUTATING", "execution_id": execution_id,
                                                  "pair_id": pair["pair_id"], "snapshot": snapshot,
                                                  "period_index": index})
            periods.append(run_period(args, registry, pair, level, index, output,
                                      snapshot, audit, execution_id))
            if index == 0:
                scale_frontend(args, registry["plan"], snapshot, baseline_target, audit)
                washout_inventory, washout_history = wait_ready(
                    args, registry["plan"], snapshot, baseline_target,
                    registry["plan"]["timing"]["washout_sec"], audit)
                washout_evidence.append({"carryover_eliminated": "NOT_ESTABLISHED",
                                         "stable_inventory": washout_inventory,
                                         "transition_history": washout_history})
        return periods

    def restore():
        nonlocal restore_verified
        try:
            atomic_json(coordinator, checkpoint, {"state": "RESTORING", "execution_id": execution_id,
                                                  "pair_id": pair["pair_id"], "snapshot": snapshot})
            post = restore_all(args, registry["plan"], snapshot, audit)
        except BaseException as restore_exc:
            atomic_json(coordinator, checkpoint, {"state": "MANUAL_RECOVERY_REQUIRED",
                                                  "execution_id": execution_id,
                                                  "pair_id": pair["pair_id"], "snapshot": snapshot,
                                                  "error": repr(restore_exc)})
            raise RuntimeError("MANUAL_RECOVERY_REQUIRED: restore failed") from restore_exc
        restore_verified = True
        return post
    try:
        periods, post = run_with_restore(acquire, restore)
    except BaseException as exc:
        try:
            append_audit(audit, "EXECUTION_FAILED", error=repr(exc))
            if isinstance(exc, RemoteStopUnconfirmed):
                atomic_json(coordinator, checkpoint, {"state": "MANUAL_RECOVERY_REQUIRED",
                            "execution_id": execution_id, "pair_id": pair["pair_id"],
                            "snapshot": snapshot, "error": repr(exc)})
        finally:
            if restore_verified:
                release_executor_lock(args, lock_name, lock_owner)
        raise
    try:
        completed = time.time()
        result = {"schema": "cross-scenario-pair-result-v3", "study_id": coordinator.STUDY_ID,
                  "pair_id": pair["pair_id"], "pair_identity_sha256": pair["pair_identity_sha256"],
                  "status": coordinator.COMPLETE, "execution_id": execution_id,
                  "execution": {"started_epoch": started, "completed_epoch": completed},
                  "source_hashes": registry["source_hashes"], "plan_sha256": registry["plan_sha256"],
                  "pre_inventory": snapshot, "experimental_baseline": baseline_evidence,
                  "washout_evidence": washout_evidence, "periods": periods,
                  "restore_evidence": {"authoritative": True, "fresh_ready_verified": True,
                                       "post_inventory": post},
                  "accounting": {"failed_periods": 0, "aborted_periods": 0,
                                 "censored_operations": sum(p["client_counts"]["unfinished"] for p in periods),
                                 "timeouts": sum(p["client_counts"]["timeouts"] for p in periods)},
                  "artifacts": artifacts(output, coordinator)}
        coordinator.validate_result(result, pair, registry, output / "pair_result.json")
        atomic_json(coordinator, output / "pair_result.json", result, exclusive=True)
        atomic_json(coordinator, checkpoint, {"state": "COMPLETE_RESTORED", "execution_id": execution_id,
                                              "pair_id": pair["pair_id"],
                                              "pair_result_sha256": coordinator.digest(result)})
    except BaseException:
        release_executor_lock(args, lock_name, lock_owner)
        raise
    release_executor_lock(args, lock_name, lock_owner)
    return 0


if __name__ == "__main__":
    sys.exit(main())
