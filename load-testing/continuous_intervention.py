#!/usr/bin/env python3
"""Execute one registered four-arm continuous frontend intervention pilot."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.util
import json
import math
import os
import shlex
import signal
import subprocess
import sys
import time
import traceback
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_REGISTRATION = HERE / "continuous-intervention-frontend-v5.json"
ARM_STATES = {
    "HOLD_1": (1, 1),
    "UP_1_TO_2": (1, 2),
    "HOLD_2": (2, 2),
    "DOWN_2_TO_1": (2, 1),
}
WORKLOAD_NOT_STARTED = "NOT_STARTED"
WORKLOAD_START_UNCERTAIN = "START_UNCERTAIN"
WORKLOAD_RUNNING = "RUNNING"
WORKLOAD_STOP_UNCERTAIN = "STOP_UNCERTAIN"
WORKLOAD_STOPPED_VERIFIED = "STOPPED_VERIFIED"


class UnknownScaleOutcome(RuntimeError):
    pass


class RemoteWorkloadUnconfirmed(RuntimeError):
    pass


class ArmFailureRestorable(RuntimeError):
    """Arm failed after the remote process was authoritatively stopped."""

    def __init__(self, cause):
        super().__init__(str(cause))
        self.cause = cause


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runtime_modules():
    return {
        "live": _load(HERE / "cross_scenario_live_executor.py", "continuous_live"),
        "smoke": _load(HERE / "instrumentation_smoke.py", "continuous_smoke"),
        "capture": _load(HERE / "continuous_capture.py", "continuous_capture_core"),
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, value, exclusive=False):
    mode = "x" if exclusive else "w"
    with Path(path).open(mode, encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def append_jsonl(path, value):
    with Path(path).open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def set_workload_state(workload_state, state, journal, **fields):
    previous = workload_state.get("state")
    workload_state["state"] = state
    append_jsonl(journal, {
        "kind": "WORKLOAD_STATE_CHANGED",
        "epoch": time.time(),
        "from": previous,
        "to": state,
        **fields,
    })


def validate_registration(registration):
    if registration.get("schema") != "continuous-intervention-registration-v1":
        raise ValueError("invalid continuous intervention registration schema")
    order = registration.get("order")
    if order != list(ARM_STATES):
        raise ValueError("four-arm order is not the registered safe order")
    if set(registration.get("arms", {})) != set(ARM_STATES):
        raise ValueError("registration must name exactly four arms")
    if registration.get("service") != "frontend" or registration.get("baseline_frontend_replicas") != 1:
        raise ValueError("pilot must control frontend from the one-replica baseline")
    if registration.get("max_physical_pods_including_redis") != 17:
        raise ValueError("physical Pod budget must remain 17")
    allowlist = registration.get("sync_allowlist")
    expected_remote = sorted(
        "load-testing/" + name for name in registration.get("remote_source_sha256", {})
    )
    if (
        not isinstance(allowlist, dict)
        or allowlist.get("controller_local") != [
            "load-testing/continuous_intervention.py",
            "load-testing/instrumentation_smoke.py",
            "load-testing/continuous_capture.py",
            "load-testing/cross_scenario_live_executor.py",
            "research/analyze_continuous_requests.py",
        ]
        or allowlist.get("loadgen_remote") != expected_remote
    ):
        raise ValueError("registration synchronization allowlist is incomplete or reordered")
    duration = int(registration["duration_sec"])
    planned = int(registration["planned_sec"])
    stable = int(registration["stable_offset_sec"])
    drain = int(registration["drain_sec"])
    if not (0 < planned < planned + 120 <= planned + stable < duration and drain >= 120):
        raise ValueError("invalid action, response, recovery, or drain timing")
    expected_runtime = (
        len(order) * (
            int(registration["arm_initialization_stable_sec"]) + duration + drain
        )
        + int(registration["recovery_sec"])
    )
    if expected_runtime != int(registration["registered_runtime_sec_before_overhead"]):
        raise ValueError("registered runtime does not match its timing components")
    cadence = float(registration["poll_sec"])
    max_gap = float(registration["readiness_max_observation_gap_sec"])
    max_age = float(registration["readiness_max_observation_age_sec"])
    max_probe = float(registration["readiness_max_probe_sec"])
    if not (0 < cadence <= max_gap and max_age > 0 and max_probe > 0):
        raise ValueError("invalid registered readiness cadence/freshness bounds")
    for relative, expected in registration["source_sha256"].items():
        path = ROOT / relative
        if not path.is_file() or sha256_file(path) != expected:
            raise ValueError(f"registered source hash mismatch: {relative}")
    sys.path.insert(0, str(HERE))
    arrival = importlib.import_module("arrival_models")
    config = importlib.import_module(
        f"scenarios.{registration['scenario']}"
    ).CONFIG
    trace = arrival.build_trace(
        arrival.scaled_config(config, registration["load_multiplier"]),
        duration,
        int(registration["seed"]),
    )
    if arrival.trace_identity(trace) != registration["trace_identity"]:
        raise ValueError("registered trace identity cannot be reproduced")
    if len(trace["events"]) != registration["trace_event_count"]:
        raise ValueError("registered trace event count cannot be reproduced")
    return registration


def execution_plan(registration):
    """Adapter for shared admission/readiness/recovery helpers."""
    return {
        "schema": registration["schema"],
        "identity": registration["pilot_id"],
        "baseline_frontend_replicas": registration["baseline_frontend_replicas"],
        "derived_budget_sec_before_overhead": registration["registered_runtime_sec_before_overhead"],
        "timing": {
            "poll_sec": registration["poll_sec"],
            "ready_timeout_sec": registration["ready_timeout_sec"],
            "recovery_sec": registration["recovery_sec"],
            "readiness_max_observation_gap_sec": registration[
                "readiness_max_observation_gap_sec"
            ],
            "readiness_max_observation_age_sec": registration[
                "readiness_max_observation_age_sec"
            ],
            "readiness_max_probe_sec": registration["readiness_max_probe_sec"],
        },
        "safety": {
            "max_total_app_pods_including_redis": 17,
            "redis_replicas": 1,
            "hpa_must_be_absent": True,
            "max_clock_error_sec": registration["max_clock_error_sec"],
        },
    }


def _remote_hashes(args, registration, live):
    paths = registration["remote_source_sha256"]
    script = (
        "import hashlib,json,pathlib,sys;root=pathlib.Path(sys.argv[1]);"
        "items=json.loads(sys.argv[2]);print(json.dumps({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in items},sort_keys=True))"
    )
    command = shlex.join(["python3", "-c", script, args.remote_dir, json.dumps(sorted(paths))])
    actual = json.loads(subprocess.check_output(
        live.ssh_base(args) + [command], text=True, timeout=60
    ))
    if actual != paths:
        raise RuntimeError("remote workload sources differ from the pilot registration")
    return actual


def preflight(args, registration, modules):
    live, smoke = modules["live"], modules["smoke"]
    if Path(args.output).exists():
        raise FileExistsError(f"refusing to overwrite {args.output}")
    lock_name = registration["lock_name"]
    lock = subprocess.check_output(
        live.kubectl_base(args) + ["get", "configmap", lock_name, "--ignore-not-found", "-o", "name"],
        text=True, timeout=30,
    ).strip()
    if lock:
        raise RuntimeError("another executor owns the namespace lock")
    permissions = {}
    for verb, resource in (
        ("get", "pods"), ("list", "endpointslices.discovery.k8s.io"),
        ("get", "deployments"), ("update", "deployments/scale"),
        ("create", "configmaps"), ("delete", "configmaps"),
    ):
        value = subprocess.check_output(
            live.kubectl_base(args) + ["auth", "can-i", verb, resource],
            text=True, timeout=30,
        ).strip().lower()
        permissions[f"{verb}:{resource}"] = value
    if any(value != "yes" for value in permissions.values()):
        raise RuntimeError(f"required Kubernetes permission missing: {permissions}")
    plan = execution_plan(registration)
    inventory = live.cluster_inventory(args)
    live.admission(inventory, plan)
    if (inventory.get("context") != args.kube_context
            or inventory.get("namespace") != args.namespace
            or inventory["deployments"]["frontend"]["desired"] != 1):
        raise RuntimeError("context, namespace, or frontend baseline differs from registration")
    lifecycle = smoke.lifecycle_snapshot(args, live, inventory)
    smoke._assert_physical_inventory(inventory, lifecycle)
    projected = inventory["physical_total"] - inventory["deployments"]["frontend"]["physical"] + 2
    if projected > 17:
        raise RuntimeError("registered scale-up would exceed the 17 physical-Pod budget")
    clock = live.clock_bound(args)
    if clock[0] > registration["max_clock_error_sec"]:
        raise RuntimeError("controller/loadgen clock bound exceeds registration")
    remote_hashes = _remote_hashes(args, registration, live)
    probe = live._load_preflight_probe()
    probe_args = type("ContinuousPilotProbeArgs", (), {
        "ssh_target": args.loadgen_target,
        "observability_ssh_target": args.observability_target,
        "k3s_ssh_target": args.k3s_target,
        "ssh_key": args.ssh_key,
        "remote_dir": args.remote_dir,
        "kube_context": args.kube_context,
        "namespace": args.namespace,
        "max_clock_skew_ms": 100,
        "required_monitoring_ttl_sec": registration["registered_runtime_sec_before_overhead"],
    })()
    capabilities = probe.probe_new_pilot_dependencies(
        probe_args, {"max_clock_error_sec": registration["max_clock_error_sec"]}
    )
    failed = {
        name: capabilities.get(name, {})
        for name in ("locust", "jaeger", "clock", "instrumentation")
        if capabilities.get(name, {}).get("status") != "PASS"
    }
    prometheus = capabilities.get("prometheus", {})
    istio_status = "PASS"
    if (prometheus.get("status") == "UNVERIFIED"
            and "no retained frontend request series" in prometheus.get("reason", "")):
        istio_status = "UNAVAILABLE"
    elif prometheus.get("status") != "PASS":
        failed["prometheus"] = prometheus
    if failed:
        raise RuntimeError(f"continuous-pilot dependency preflight failed: {failed}")
    for arm in registration["order"]:
        remote = f"{args.remote_results}/{Path(args.output).name}/{registration['arms'][arm]}"
        subprocess.run(live.ssh_base(args) + [shlex.join(["test", "!", "-e", remote])],
                       check=True, timeout=20)
    return {
        "status": "PASS", "mutated": False, "inventory": inventory,
        "lifecycle": lifecycle, "permissions": permissions,
        "projected_physical_total_at_frontend_2": projected,
        "clock": {"bound": clock[0], "offset": clock[1], "uncertainty": clock[2]},
        "remote_source_sha256": remote_hashes,
        "dependencies": capabilities,
        "istio_telemetry_preflight": istio_status,
        "registration_sha256": sha256_file(args.registration),
        "p2_registry_used_for_integrity": False,
    }


def _remote_json(args, live, path):
    script = "import json,pathlib,sys;print(json.dumps(json.loads(pathlib.Path(sys.argv[1]).read_text()),separators=(',',':')))"
    command = shlex.join(["python3", "-c", script, path])
    return json.loads(subprocess.check_output(live.ssh_base(args) + [command], text=True, timeout=20))


def wait_driver_marker(args, live, remote, registration, process):
    deadline = time.monotonic() + registration["driver_marker_timeout_sec"]
    marker_path = remote + "/driver_started.json"
    while time.monotonic() <= deadline:
        if process.poll() is not None:
            raise RuntimeError("remote workload exited before driver marker")
        try:
            marker = _remote_json(args, live, marker_path)
        except (subprocess.SubprocessError, FileNotFoundError, json.JSONDecodeError):
            time.sleep(1)
            continue
        if (marker.get("trace_sha256") != registration["trace_identity"]
                or marker.get("scenario") != registration["scenario"]
                or marker.get("seed") != registration["seed"]):
            raise RuntimeError("remote driver marker differs from registration")
        identity = _remote_json(args, live, remote + "/process_identity.json")
        return marker, identity
    raise RuntimeError("driver marker timeout")


def remote_process_alive(args, live, remote, identity):
    script = (
        "import json,pathlib,sys;want=json.loads(sys.argv[1]);pg=int(want['pgid']);"
        "p=pathlib.Path('/proc')/str(pg)/'stat';"
        "f=p.read_text().split(') ',1)[1].split() if p.is_file() else [];"
        "print('ALIVE' if f and f[19]==str(want['start_ticks']) and int(f[2])==pg and int(f[3])==pg else 'DEAD')"
    )
    command = shlex.join(["python3", "-c", script, json.dumps(identity)])
    try:
        value = subprocess.check_output(live.ssh_base(args) + [command], text=True, timeout=15).strip()
    except subprocess.SubprocessError:
        return False
    return value == "ALIVE"


def online_health(args, live, remote, identity, registration, clock_measurement):
    script = (
        "import json,pathlib,sys;"
        "p=pathlib.Path(sys.argv[1]);"
        "print(p.read_text() if p.is_file() else '{}')"
    )
    command = shlex.join(["python3", "-c", script, remote + "/latest_health.json"])
    completed = None
    try:
        completed = subprocess.run(
            live.ssh_base(args) + [command], text=True, timeout=15,
            check=True, capture_output=True,
        )
        data = json.loads(completed.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError, ValueError) as exc:
        return {
            "status": "FAIL", "observed_epoch": time.time(),
            "category": "SSH_SNAPSHOT_READ_FAILURE",
            "reason": "remote health snapshot unreadable",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "stderr": completed.stderr if completed is not None else getattr(exc, "stderr", ""),
            "traceback": traceback.format_exc(),
        }
    now = time.time()
    if not isinstance(data, dict):
        return {"status": "FAIL", "observed_epoch": now,
                "category": "INSTRUMENTATION_FAILURE",
                "reason": "health snapshot is not an object", "snapshot": data}
    try:
        json.dumps(data, allow_nan=False)
    except (ValueError, TypeError):
        return {"status": "FAIL", "observed_epoch": now,
                "category": "INSTRUMENTATION_FAILURE",
                "reason": "health snapshot contains non-finite or invalid values",
                "snapshot_repr": repr(data)}
    stamp = data.get("observed_epoch")
    elapsed = data.get("monotonic_sec")
    sequence = data.get("sequence")
    bound, offset, uncertainty = clock_measurement
    counters = ("sessions_started", "sessions_completed", "sessions_in_flight",
                "requests_started", "requests_completed", "requests_in_flight",
                "driver_exceptions", "http_error_responses", "transport_errors", "dropped")
    if (
        data.get("schema") != "continuous-loadgen-health-v1"
        or isinstance(stamp, bool) or not isinstance(stamp, (int, float))
        or not math.isfinite(stamp)
        or isinstance(elapsed, bool) or not isinstance(elapsed, (int, float))
        or not math.isfinite(elapsed) or elapsed < 0
        or not isinstance(data.get("abort_category"), str)
        or not isinstance(data.get("abort_reason"), str)
        or isinstance(sequence, bool)
        or not isinstance(sequence, int) or sequence < 1
        or any(type(data.get(key)) is not int or data[key] < 0 for key in counters)
        or data["requests_started"] - data["requests_completed"] != data["requests_in_flight"]
        or data["sessions_started"] - data["sessions_completed"] - data["driver_exceptions"]
           != data["sessions_in_flight"]
        or not isinstance(data.get("recorder_closed"), bool)
    ):
        return {
            "status": "FAIL", "observed_epoch": now,
            "category": "INSTRUMENTATION_FAILURE",
            "reason": "remote health snapshot is malformed",
            "snapshot": data,
        }
    if not remote_process_alive(args, live, remote, identity):
        return {
            "status": "FAIL", "observed_epoch": now,
            "category": "REMOTE_PROCESS_FAILURE",
            "reason": "remote identity lost", "snapshot": data,
        }
    corrected_stamp = stamp - offset
    age = now - corrected_stamp
    if age < -uncertainty or age + uncertainty > registration["max_observation_age_sec"]:
        return {
            "status": "FAIL", "observed_epoch": now,
            "category": "STALE_TELEMETRY",
            "reason": "remote health sampler stale",
            "remote_sample_epoch": stamp,
            "clock_corrected_sample_epoch": corrected_stamp,
            "sample_age_sec": age,
            "clock_offset_sec": offset,
            "clock_uncertainty_sec": uncertainty,
            "snapshot": data,
        }
    if data.get("status") != "RUNNING" or data["recorder_closed"]:
        category = data.get("abort_category") or "DRIVER_NOT_RUNNING"
        return {
            "status": "FAIL", "observed_epoch": now,
            "category": category,
            "reason": data.get("abort_reason") or "driver recorder is not RUNNING",
            "remote_sample_epoch": stamp,
            "sample_age_sec": age,
            "snapshot": data,
        }
    return {
        "status": "PASS", "observed_epoch": now,
        "remote_sample_epoch": stamp,
        "clock_corrected_sample_epoch": corrected_stamp,
        "sample_age_sec": age,
        "sequence": sequence,
        "requests_in_flight": data["requests_in_flight"],
        "requests_started": data["requests_started"],
        "requests_completed": data["requests_completed"],
        "sessions_started": data["sessions_started"],
        "sessions_completed": data["sessions_completed"],
        "sessions_in_flight": data["sessions_in_flight"],
        "driver_exceptions": data["driver_exceptions"],
    }


def apply_scale(args, live, plan, snapshot, registration, service, target, observed):
    if service != "frontend" or target not in (1, 2):
        raise ValueError("unregistered scale request")
    if observed.get("uid") != snapshot["deployments"][service]["uid"]:
        raise RuntimeError("deployment UID changed before scale")
    command = live.kubectl_base(args) + [
        "scale", f"deployment/{service}", f"--replicas={target}",
        f"--resource-version={observed['resource_version']}",
    ]
    requested = time.time()
    try:
        completed = subprocess.run(command, check=True, timeout=30, capture_output=True, text=True)
        return {"status": "ACCEPTED", "requested_epoch": requested,
                "command_returncode": completed.returncode, "reconciled": False}
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        fresh = live.cluster_inventory(args)
        try:
            live.transition_admission(fresh, plan, snapshot, target)
        except BaseException as reconcile_error:
            raise UnknownScaleOutcome(
                "scale command outcome is unknown and live state cannot be reconciled"
            ) from reconcile_error
        focal = fresh["deployments"][service]
        if focal.get("uid") != observed.get("uid") or focal.get("desired") != target:
            raise UnknownScaleOutcome(
                "scale command outcome is unknown and target desired state is unconfirmed"
            ) from exc
        return {"status": "ACCEPTED", "requested_epoch": requested,
                "command_error": repr(exc), "reconciled": True,
                "fresh_observed_epoch": fresh["observed_epoch"]}


def launch_remote(args, live, registration, arm, remote, initialized):
    initial, target = ARM_STATES[arm]
    profile = {
        "protocol": registration["schema"], "pilot_id": registration["pilot_id"],
        "arm": arm, "service": "frontend", "initial_replicas": initial,
        "target_replicas": target, "planned_sec": registration["planned_sec"],
        "trace_identity": registration["trace_identity"],
        "abort_rules": registration["abort_rules"],
        "repeat": registration["order"].index(arm) + 1,
        "execution_id": uuid.uuid4().hex,
        "replicas": {name: deployment["desired"]
                     for name, deployment in initialized["deployments"].items()},
        "initial_inventory_observed_epoch": initialized["observed_epoch"],
    }
    env = {
        "PROFILE_CELL_JSON": json.dumps(profile, separators=(",", ":")),
        "COLLECTION_LOCK_JSON": json.dumps(registration["remote_source_sha256"], separators=(",", ":")),
        "COLLECTION_PROTOCOL_VERSION": registration["schema"],
        "TRACE_SAMPLING_PERCENTAGE": "10",
        "LOAD_MULTIPLIER": str(registration["load_multiplier"]),
        "DRAIN_SEC": str(registration["drain_sec"]),
        "NAMESPACE": args.namespace,
    }
    timeout = registration["duration_sec"] + registration["drain_sec"] + 300
    command = ["env"] + [f"{key}={value}" for key, value in env.items()] + [
        "setsid", "timeout", "--signal=TERM", "--kill-after=15s", str(timeout),
        "bash", f"{args.remote_dir}/run-profile-loadgen.sh", registration["scenario"],
        str(registration["seed"]), str(registration["duration_sec"]), "5",
        str(registration["max_concurrent"]), remote,
    ]
    return subprocess.Popen(live.ssh_base(args) + [shlex.join(command)]), profile


def collect_arm(args, live, smoke, registration, arm, remote, local, profile):
    local.mkdir(parents=True, exist_ok=False)
    subprocess.run([
        "rsync", "-a", "-e", shlex.join(live.ssh_base(args)[:-1]),
        f"{args.loadgen_target}:{remote}/", str(local) + "/",
    ], check=True, timeout=600)
    marker = json.loads((local / "driver_started.json").read_text(encoding="utf-8"))
    driver = json.loads((local / "driver_report.json").read_text(encoding="utf-8"))
    meta = json.loads((local / "meta.json").read_text(encoding="utf-8"))
    meta_profile = meta.get("profiling", {})
    profile_fields = {key: value for key, value in meta_profile.items()
                      if key != "actual_trace_start_epoch"}
    health_path = local / "latest_health.json"
    if not health_path.is_file():
        raise ValueError(f"collected arm lacks atomic health evidence: {arm}")
    health = json.loads(health_path.read_text(encoding="utf-8"))
    if (marker.get("trace_sha256") != registration["trace_identity"]
            or driver.get("trace_start_epoch") != marker.get("trace_start_epoch")
            or driver.get("duration") != registration["duration_sec"]
            or driver.get("execution_logging_error")
            or profile_fields != profile
            or meta_profile.get("actual_trace_start_epoch") != marker.get("trace_start_epoch")
            or marker.get("execution_id") != profile["execution_id"]
            or driver.get("execution_id") != profile["execution_id"]
            or meta.get("scenario") != registration["scenario"]
            or meta.get("seed") != registration["seed"]
            or meta.get("duration_sec") != registration["duration_sec"]
            or meta.get("repeat") != profile["repeat"]
            or meta.get("load_multiplier") != registration["load_multiplier"]
            or meta.get("collection_code_sha256") != registration["remote_source_sha256"]
            or meta.get("locust_exit_code") != 0):
        raise ValueError(f"collected arm identity or runtime validation failed: {arm}")
    for path, digest in registration["remote_source_sha256"].items():
        if meta.get("code_sha256", {}).get(Path(path).name) != digest:
            raise ValueError(f"collected arm code hash mismatch: {path}")
    collect_report = json.loads((local / "collect_report.json").read_text(encoding="utf-8"))
    if collect_report.get("prometheus_query_failures") or collect_report.get("jaeger_failed_queries"):
        raise ValueError(f"collected arm telemetry queries failed: {arm}")
    if (
        health.get("schema") != "continuous-loadgen-health-v1"
        or health.get("status") != "STOPPED_VERIFIED"
        or health.get("recorder_closed") is not True
        or health.get("requests_started") != driver.get("requests_started")
        or health.get("requests_completed") != driver.get("requests_completed")
        or health.get("sessions_started") != driver.get("started")
        or health.get("sessions_completed") != driver.get("completed")
    ):
        raise ValueError(f"collected arm health/driver conservation failed: {arm}")
    if driver.get("planned") != driver.get("started", 0) + driver.get("dropped", 0):
        raise ValueError(f"session arrival conservation failed: {arm}")
    if getattr(args, "istio_status", "UNAVAILABLE") == "PASS":
        smoke.collect_istio_telemetry(args, local, meta)
    return {
        "arm": arm, "trace_start_epoch": marker["trace_start_epoch"],
        "driver_report_sha256": sha256_file(local / "driver_report.json"),
        "latest_health_sha256": sha256_file(health_path),
    }


def preserve_partial_arm(args, live, remote, local, journal, original_error):
    local.mkdir(parents=True, exist_ok=True)
    command = [
        "rsync", "-a", "-e", shlex.join(live.ssh_base(args)[:-1]),
        f"{args.loadgen_target}:{remote}/", str(local) + "/",
    ]
    try:
        completed = subprocess.run(
            command, check=True, timeout=600, text=True, capture_output=True
        )
        append_jsonl(journal, {
            "kind": "PARTIAL_ARTIFACTS_PRESERVED",
            "epoch": time.time(),
            "original_error": repr(original_error),
            "rsync_returncode": completed.returncode,
        })
    except BaseException as exc:
        append_jsonl(journal, {
            "kind": "PARTIAL_ARTIFACT_PRESERVATION_FAILED",
            "epoch": time.time(),
            "original_error": repr(original_error),
            "collection_error": repr(exc),
            "collection_traceback": traceback.format_exc(),
        })


def run_arm(
    args, registration, arm, snapshot, output, modules, audit, workload_state=None
):
    live, smoke, capture_core = modules["live"], modules["smoke"], modules["capture"]
    workload_state = workload_state if workload_state is not None else {
        "state": WORKLOAD_NOT_STARTED
    }
    workload_state["state"] = WORKLOAD_NOT_STARTED
    plan = execution_plan(registration)
    initial, target = ARM_STATES[arm]
    directory_name = registration["arms"][arm]
    remote = f"{args.remote_results}/{output.name}/{directory_name}"
    local = output / directory_name
    journal = output / f"{directory_name}.execution.jsonl"
    snapshots = []
    emit_arm = arm_event_logger(journal, registration, arm)
    append_jsonl(journal, {
        "kind": "ARM_INITIALIZATION_STARTED", "epoch": time.time(),
        "arm": arm, "initial_replicas": initial,
        "workload_state": workload_state["state"],
    })
    try:
        live.scale_frontend(args, plan, snapshot, initial, audit)
        initialized = smoke.wait_ready_with_lifecycle(
            args, plan, snapshot, initial,
            registration["arm_initialization_stable_sec"],
            audit, snapshots, live,
            emit=emit_arm,
        )
    except BaseException as initialization_error:
        append_jsonl(journal, {
            "kind": "ARM_INITIALIZATION_FAILED", "epoch": time.time(),
            "arm": arm, "workload_state": workload_state["state"],
            "error": repr(initialization_error),
            "traceback": traceback.format_exc(),
            "lifecycle_observation_count": len(snapshots),
        })
        raise ArmFailureRestorable(initialization_error) from initialization_error
    append_jsonl(journal, {"kind": "ARM_INITIALIZED", "epoch": time.time(), "arm": arm,
                           "inventory": initialized,
                           "workload_state": workload_state["state"]})
    process = None
    stopped = False
    try:
        set_workload_state(workload_state, WORKLOAD_START_UNCERTAIN, journal)
        append_jsonl(journal, {
            "kind": "REMOTE_LAUNCH_REQUESTED", "epoch": time.time(),
            "remote": remote, "workload_state": workload_state["state"],
        })
        process, profile = launch_remote(args, live, registration, arm, remote, initialized)
        marker, identity = wait_driver_marker(args, live, remote, registration, process)
        if "execution_id" in profile and marker.get("execution_id") != profile["execution_id"]:
            raise RuntimeError("remote driver execution identity differs from launch profile")
        set_workload_state(workload_state, WORKLOAD_RUNNING, journal)
        append_jsonl(journal, {
            "kind": "REMOTE_RUNNING_VERIFIED", "epoch": time.time(),
            "marker": marker, "process_identity": identity,
            "workload_state": workload_state["state"],
        })
        clock_measurement = live.clock_bound(args)
        if clock_measurement[0] > registration["max_clock_error_sec"]:
            raise RuntimeError("fresh arm clock bound exceeds registration")

        def inspect():
            probe_started = time.monotonic()
            probe_started_epoch = time.time()
            inventory = live.cluster_inventory(args)
            lifecycle = smoke.lifecycle_snapshot(args, live, inventory)
            probe_completed = time.monotonic()
            probe_completed_epoch = time.time()
            append_jsonl(journal, {
                "kind": "ARM_PROBE",
                "probe_started_epoch": probe_started_epoch,
                "probe_completed_epoch": probe_completed_epoch,
                "probe_duration_sec": probe_completed - probe_started,
                "inventory_observed_epoch": inventory.get("observed_epoch"),
                "lifecycle_observed_epoch": lifecycle.get("observed_epoch"),
            })
            return inventory, lifecycle

        def scale(service, replicas, observed):
            return apply_scale(args, live, plan, snapshot, registration,
                               service, replicas, observed)

        arm_registration = {
            **registration,
            "arm": arm,
            "service": "frontend",
        }
        capture_core.capture(
            process=process, marker=marker, registration=arm_registration,
            snapshot=snapshot, inspect=inspect,
            validate_physical=smoke._assert_physical_inventory,
            check_health=lambda: online_health(
                args, live, remote, identity, registration, clock_measurement
            ),
            apply_scale=scale,
            emit=emit_arm,
            clock_measurement=clock_measurement,
            remote_alive=lambda: remote_process_alive(args, live, remote, identity),
        )
        # The wrapper performs the drain, a 20s scrape delay, and collector queries.
        deadline = time.monotonic() + registration["drain_sec"] + 300
        next_poll = time.monotonic()
        while process.poll() is None and time.monotonic() < deadline:
            inventory, lifecycle = inspect()
            live.transition_admission(inventory, plan, snapshot, target)
            smoke._assert_physical_inventory(inventory, lifecycle)
            append_jsonl(journal, {"kind": "DRAIN_INVENTORY", "epoch": time.time(),
                                   "inventory": inventory, "lifecycle": lifecycle})
            next_poll += registration["poll_sec"]
            remaining = max(0.0, deadline - time.monotonic())
            wait = min(max(0.0, next_poll - time.monotonic()), remaining)
            if wait:
                time.sleep(wait)
        if process.poll() is None:
            raise RuntimeError("remote workload exceeded registered drain timeout")
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, ["remote workload"])
        live.remote_abort(args, remote)
        stopped = True
        set_workload_state(workload_state, WORKLOAD_STOPPED_VERIFIED, journal)
        append_jsonl(journal, {
            "kind": "REMOTE_STOPPED_VERIFIED", "epoch": time.time(),
            "workload_state": workload_state["state"],
        })
        result = collect_arm(args, live, smoke, registration, arm, remote, local, profile)
        append_jsonl(journal, {"kind": "ARM_COLLECTED", "epoch": time.time(), **result})
        return {**result, "journal": journal.name, "profile": profile}
    except BaseException as arm_error:
        arm_traceback = traceback.format_exc()
        try:
            live.remote_abort(args, remote)
            stopped = True
            set_workload_state(workload_state, WORKLOAD_STOPPED_VERIFIED, journal,
                              original_error=repr(arm_error))
            append_jsonl(journal, {
                "kind": "REMOTE_STOPPED_VERIFIED_AFTER_FAILURE",
                "epoch": time.time(), "workload_state": workload_state["state"],
                "original_error": repr(arm_error),
            })
            preserve_partial_arm(args, live, remote, local, journal, arm_error)
        except BaseException as stop_error:
            set_workload_state(workload_state, WORKLOAD_STOP_UNCERTAIN, journal,
                              original_error=repr(arm_error), stop_error=repr(stop_error))
            append_jsonl(journal, {
                "kind": "REMOTE_STOP_UNCERTAIN", "epoch": time.time(),
                "workload_state": workload_state["state"],
                "original_error": repr(arm_error),
                "original_traceback": arm_traceback,
                "stop_error": repr(stop_error),
                "stop_traceback": traceback.format_exc(),
            })
            raise RemoteWorkloadUnconfirmed(
                "remote workload identity could not be stopped and verified"
            ) from stop_error
        raise ArmFailureRestorable(arm_error) from arm_error
    finally:
        if process is not None and not stopped and process.poll() is not None:
            try:
                live.remote_abort(args, remote)
            except BaseException:
                pass


def create_archive(output, registration):
    archive = output.with_suffix(".zip")
    if archive.exists():
        raise FileExistsError(archive)
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as stream:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                stream.write(path, path.relative_to(output.parent).as_posix())
    return {"path": str(archive), "sha256": sha256_file(archive),
            "bytes": archive.stat().st_size}


def operator_log(message):
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"[{timestamp}] {message}", flush=True)


def arm_event_logger(journal, registration, arm):
    last_progress_mono = -60.0
    driver_origin = None

    def emit(entry):
        nonlocal last_progress_mono, driver_origin
        append_jsonl(journal, entry)
        kind = entry.get("kind")
        now = time.monotonic()
        if kind == "DRIVER_STARTED":
            driver_origin = entry.get("origin")
            operator_log(
                f"ARM {arm} workload started; duration={registration['duration_sec']}s "
                f"action={registration['planned_sec']}s"
            )
        elif kind == "INVENTORY" and now - last_progress_mono >= 20:
            health = entry.get("health", {})
            inventory = entry.get("inventory", {})
            frontend = inventory.get("deployments", {}).get("frontend", {})
            elapsed = max(0, float(entry.get("epoch", 0)) - float(driver_origin or 0))
            pct = min(100.0, 100 * elapsed / registration["duration_sec"]) if elapsed else 0.0
            operator_log(
                f"ARM {arm} progress={pct:.1f}% health={health.get('status')} "
                f"sample_age={health.get('sample_age_sec')}s "
                f"sessions={health.get('sessions_completed')}/{health.get('sessions_started')} "
                f"requests={health.get('requests_completed')}/{health.get('requests_started')} "
                f"frontend={frontend.get('desired')}/{frontend.get('ready')}/"
                f"{frontend.get('physical')} desired/ready/physical"
            )
            last_progress_mono = now
        elif kind in ("ACTION_REQUESTED", "ACTION_COMMAND_ACCEPTED", "ACTION_HOLD",
                      "DRAIN_INVENTORY", "HEALTH_FAILED", "FAILED",
                      "REMOTE_STOPPED_VERIFIED_AFTER_FAILURE", "REMOTE_STOP_UNCERTAIN"):
            operator_log(
                f"ARM {arm} event={kind} "
                f"detail={entry.get('category') or entry.get('reason') or entry.get('error', '')}"
            )
    return emit


def readiness_diagnostic(args, registration, modules, preflight_report):
    """Run baseline readiness verification without lock, scaling, or workload."""
    live, smoke = modules["live"], modules["smoke"]
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    audit = output / "readiness.jsonl"
    plan = execution_plan(registration)
    started = time.time()
    snapshots = []
    report = {
        "schema": "continuous-intervention-readiness-diagnostic-v1",
        "status": "RUNNING",
        "mutated": False,
        "lock_acquired": False,
        "workload_started": False,
        "registration_sha256": sha256_file(args.registration),
        "preflight": preflight_report,
    }
    write_json(output / "diagnostic_status.json", report, exclusive=True)
    append_jsonl(audit, {"kind": "DIAGNOSTIC_STARTED", "epoch": started})
    try:
        snapshot = live.cluster_inventory(args)
        live.admission(snapshot, plan)
        lifecycle = smoke.lifecycle_snapshot(args, live, snapshot)
        smoke._assert_physical_inventory(snapshot, lifecycle)
        append_jsonl(audit, {
            "kind": "DIAGNOSTIC_BASELINE",
            "epoch": time.time(),
            "inventory": snapshot,
            "lifecycle": lifecycle,
        })
        result = smoke.wait_ready_with_lifecycle(
            args, plan, snapshot, registration["baseline_frontend_replicas"],
            registration["arm_initialization_stable_sec"], audit, snapshots, live,
            emit=lambda entry: append_jsonl(audit, entry),
        )
        observations = [item.get("readiness", {}) for item in snapshots]
        durations = [
            float(item["probe_duration_sec"]) for item in observations
            if item.get("probe_duration_sec") is not None
        ]
        gaps = [
            float(item["observation_gap_sec"]) for item in observations
            if item.get("observation_gap_sec") is not None
        ]
        reset_reasons = {}
        for item in observations:
            for reason in item.get("stability_reset_reasons", []):
                reset_reasons[reason] = reset_reasons.get(reason, 0) + 1
        report.update({
            "status": "PASS",
            "completed_epoch": time.time(),
            "baseline_inventory": snapshot,
            "verified_inventory": result,
            "observation_count": len(observations),
            "probe_duration_sec": {
                "count": len(durations),
                "min": min(durations) if durations else None,
                "max": max(durations) if durations else None,
                "mean": sum(durations) / len(durations) if durations else None,
            },
            "observation_gap_sec": {
                "count": len(gaps),
                "min": min(gaps) if gaps else None,
                "max": max(gaps) if gaps else None,
                "mean": sum(gaps) / len(gaps) if gaps else None,
            },
            "missed_deadline_count": sum(
                item.get("deadline_overrun_sec", 0) > 0 for item in observations
            ),
            "stability_reset_reasons": reset_reasons,
            "readiness_contract": {
                "nominal_poll_sec": registration["poll_sec"],
                "max_observation_gap_sec": registration[
                    "readiness_max_observation_gap_sec"
                ],
                "max_observation_age_sec": registration[
                    "readiness_max_observation_age_sec"
                ],
                "max_probe_sec": registration["readiness_max_probe_sec"],
            },
        })
    except BaseException as exc:
        report.update({
            "status": "FAIL",
            "completed_epoch": time.time(),
            "error": repr(exc),
            "traceback": traceback.format_exc(),
            "observation_count": len(snapshots),
        })
    write_json(output / "readiness_snapshots.json", snapshots, exclusive=True)
    write_json(output / "diagnostic_status.json", report)
    return report


def acquire_lock(args, live, lock_name, lock_owner, pilot_id):
    command = live.kubectl_base(args) + [
        "create", "configmap", lock_name, "--from-literal=owner=" + lock_owner,
        "--from-literal=pair_id=" + pilot_id,
    ]
    try:
        subprocess.run(command, check=True, timeout=30)
        return True
    except subprocess.TimeoutExpired as exc:
        try:
            value = json.loads(subprocess.check_output(
                live.kubectl_base(args) + ["get", "configmap", lock_name, "-o", "json"],
                text=True, timeout=30,
            ))
        except BaseException as reconcile_error:
            raise RuntimeError("executor-lock creation outcome is unknown") from reconcile_error
        if value.get("data", {}).get("owner") == lock_owner:
            return True
        raise RuntimeError("executor-lock creation timed out and ownership is not ours") from exc


def execute(args, registration, modules, preflight_report):
    if not args.approve_live or preflight_report.get("status") != "PASS":
        raise RuntimeError("execution requires --approve-live and a passing fresh preflight")
    live, smoke = modules["live"], modules["smoke"]
    args.istio_status = preflight_report.get("istio_telemetry_preflight", "UNAVAILABLE")
    output = Path(args.output)
    operator_log(f"EXECUTION starting output={output}")
    output.mkdir(parents=True, exist_ok=False)
    audit = output / "audit.jsonl"
    write_json(output / "registration.json", registration, exclusive=True)
    write_json(output / "preflight.json", preflight_report, exclusive=True)
    lock_name, lock_owner = registration["lock_name"], uuid.uuid4().hex
    lock_acquired = False
    snapshot = None
    remote_stopped = True
    results = []
    phase_error = None
    phase_traceback = None
    restore_error = None
    restore_traceback = None
    workload_state = {"state": WORKLOAD_NOT_STARTED}
    try:
        lock_acquired = acquire_lock(
            args, live, lock_name, lock_owner, registration["pilot_id"]
        )
        operator_log("LOCK acquired")
        snapshot = live.cluster_inventory(args)
        live.admission(snapshot, execution_plan(registration))
        lifecycle = smoke.lifecycle_snapshot(args, live, snapshot)
        smoke._assert_physical_inventory(snapshot, lifecycle)
        write_json(output / "authoritative_snapshot.json", {
            "inventory": snapshot, "lifecycle": lifecycle,
            "observed_epoch": snapshot["observed_epoch"],
        }, exclusive=True)
        for arm in registration["order"]:
            operator_log(f"ARM {arm} initialization starting")
            workload_state = {"state": WORKLOAD_NOT_STARTED, "arm": arm}
            results.append(run_arm(
                args, registration, arm, snapshot, output, modules, audit,
                workload_state=workload_state,
            ))
            operator_log(f"ARM {arm} collected successfully")
    except BaseException as exc:
        phase_traceback = traceback.format_exc()
        phase_error = exc.cause if isinstance(exc, ArmFailureRestorable) else exc

    restored = None
    if snapshot is not None:
        recovery_safe_states = {WORKLOAD_NOT_STARTED, WORKLOAD_STOPPED_VERIFIED}
        if workload_state["state"] not in recovery_safe_states:
            restore_error = RuntimeError(
                "remote workload state is not recovery-safe; restoration withheld: "
                + workload_state["state"]
            )
            restore_traceback = "restoration withheld by workload lifecycle state machine"
        else:
            try:
                operator_log("RECOVERY restore starting")
                restored = live.restore_all(args, execution_plan(registration), snapshot, audit)
                live.admission(restored, execution_plan(registration), snapshot, {1})
                lifecycle = smoke.lifecycle_snapshot(args, live, restored)
                smoke._assert_physical_inventory(restored, lifecycle)
                write_json(output / "restore_evidence.json", {
                    "verified": True, "inventory": restored, "lifecycle": lifecycle,
                }, exclusive=True)
                operator_log("RECOVERY verified baseline")
            except BaseException as exc:
                restore_error = exc
                restore_traceback = traceback.format_exc()

    if restore_error is not None:
        operator_log(f"EXECUTION status=MANUAL_RECOVERY_REQUIRED error={restore_error!r}")
        write_json(output / "execution_manifest.json", {
            "schema": "continuous-intervention-execution-v1",
            "status": "MANUAL_RECOVERY_REQUIRED", "restore_verified": False,
            "lock_retained": lock_acquired, "phase_error": repr(phase_error),
            "phase_traceback": phase_traceback,
            "restore_error": repr(restore_error),
            "restore_traceback": restore_traceback,
            "workload_state": workload_state,
            "arms": results,
        })
        raise RuntimeError("pilot restoration not verified; namespace lock retained") from restore_error

    if lock_acquired:
        live.release_executor_lock(args, lock_name, lock_owner)
        lock_acquired = False
        operator_log("LOCK released after verified recovery")
    if phase_error is not None:
        operator_log(f"EXECUTION status=FAILED_RESTORED reason={phase_error!r}")
        write_json(output / "execution_manifest.json", {
            "schema": "continuous-intervention-execution-v1",
            "status": "FAILED_RESTORED", "restore_verified": True,
            "lock_released": True, "error": repr(phase_error),
            "phase_traceback": phase_traceback,
            "workload_state": workload_state,
            "arms": results,
        })
        raise phase_error
    manifest = {
        "schema": "continuous-intervention-execution-v1",
        "status": "COMPLETE_RESTORED", "restore_verified": True,
        "lock_released": True, "arms": results,
        "per_pod_request_drain_attribution": "UNAVAILABLE_NOT_REQUIRED",
    }
    operator_log("EXECUTION status=COMPLETE_RESTORED")
    write_json(output / "execution_manifest.json", manifest, exclusive=True)
    manifest["archive"] = create_archive(output, registration)
    write_json(output / "execution_manifest.json", manifest)
    return manifest


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", type=Path, default=DEFAULT_REGISTRATION)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--readiness-diagnostic", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--output", required=True)
    parser.add_argument("--kube-context", required=True)
    parser.add_argument("--namespace", default="online-boutique")
    parser.add_argument("--loadgen-target", required=True)
    parser.add_argument("--observability-target", required=True)
    parser.add_argument("--k3s-target", required=True)
    parser.add_argument("--ssh-key", required=True)
    parser.add_argument("--remote-dir", default="/home/ubuntu/load-testing")
    parser.add_argument("--remote-results", default="/home/ubuntu/dataset/continuous-intervention-v1")
    return parser.parse_args(argv)


def main(argv=None, modules=None):
    args = parse_args(argv)
    registration = validate_registration(json.loads(args.registration.read_text(encoding="utf-8")))
    if args.execute and not args.approve_live:
        raise RuntimeError("live pilot requires --execute --approve-live")
    modules = modules or runtime_modules()
    operator_log(f"PREFLIGHT starting registration={registration['registration_revision']}")
    preflight_started = time.monotonic()
    report = preflight(args, registration, modules)
    clock_bound = report.get("clock", {}).get("bound")
    operator_log(
        f"PREFLIGHT PASS duration={time.monotonic() - preflight_started:.1f}s "
        f"clock_bound={clock_bound}"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.preflight_only:
        return 0
    if args.readiness_diagnostic:
        diagnostic = readiness_diagnostic(args, registration, modules, report)
        operator_log(
            f"READINESS diagnostic status={diagnostic['status']} "
            f"observations={diagnostic.get('observation_count')}"
        )
        print(json.dumps(diagnostic, indent=2, sort_keys=True))
        return 0 if diagnostic["status"] == "PASS" else 2
    execute(args, registration, modules, report)
    return 0


def _sigterm(_signum, _frame):
    raise KeyboardInterrupt("received SIGTERM; entering stop/restore path")


if __name__ == "__main__":
    previous = signal.signal(signal.SIGTERM, _sigterm)
    try:
        raise SystemExit(main())
    finally:
        signal.signal(signal.SIGTERM, previous)
