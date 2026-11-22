#!/usr/bin/env python3
"""Separate, explicitly approved frontend lifecycle instrumentation smoke."""
from __future__ import annotations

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
DEFAULT_PLAN = HERE / "instrumentation-smoke-v1.json"


def _load_live():
    spec = importlib.util.spec_from_file_location(
        "instrumentation_smoke_live", HERE / "cross_scenario_live_executor.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _json(command, timeout=30):
    return json.loads(subprocess.check_output(command, text=True, timeout=timeout))


def validate_plan(plan):
    if plan.get("schema") != "instrumentation-smoke-v1":
        raise ValueError("unexpected smoke plan schema")
    phases = plan.get("phases", [])
    if [row.get("frontend_replicas") for row in phases] != [1, 2, 1]:
        raise ValueError("smoke must be hold(1), scale-up/hold(2), scale-down/hold(1)")
    if plan.get("baseline_frontend_replicas") != 1:
        raise ValueError("smoke requires an original frontend baseline of one replica")
    if not isinstance(plan.get("seed"), int) or plan["seed"] < 0:
        raise ValueError("smoke requires one fixed nonnegative trace seed")
    if plan.get("max_concurrent") != 400:
        raise ValueError("smoke concurrency must remain at the registered 400-session cap")
    derived = (
        sum(int(row["duration_sec"]) for row in phases)
        + len(phases) * int(plan["timing"]["drain_sec"])
        + int(plan["timing"]["baseline_stable_sec"])
        + int(plan["timing"]["scale_up_stable_sec"])
        + int(plan["timing"]["scale_down_stable_sec"])
        + int(plan["timing"]["recovery_sec"])
    )
    if derived != int(plan["derived_budget_sec_before_overhead"]):
        raise ValueError("derived smoke duration does not match declared budget")
    if plan["safety"]["max_total_app_pods_including_redis"] != 17:
        raise ValueError("physical Pod budget must remain 17")
    abort_rules = plan["safety"]["abort_rules"]
    for field in ("max_dropped", "max_http_error_fraction", "max_client_p95_ms"):
        if abort_rules[field] != plan["safety"][field]:
            raise ValueError(f"online abort rule differs from post-period safety: {field}")
    return derived


def lifecycle_snapshot(args, live, inventory=None, include_endpoint_slices=True):
    base = live.kubectl_base(args)
    pods = _json(base + ["get", "pods", "-o", "json"])
    slices = (
        _json(base + ["get", "endpointslices.discovery.k8s.io", "-o", "json"])
        if include_endpoint_slices else {"items": []}
    )
    return {
        "observed_epoch": time.time(),
        "deployment_inventory": inventory,
        "pods": [
            {
                "name": p.get("metadata", {}).get("name"),
                "uid": p.get("metadata", {}).get("uid"),
                "owners": p.get("metadata", {}).get("ownerReferences", []),
                "creation_timestamp": p.get("metadata", {}).get("creationTimestamp"),
                "deletion_timestamp": p.get("metadata", {}).get("deletionTimestamp"),
                "phase": p.get("status", {}).get("phase"),
                "node_name": p.get("spec", {}).get("nodeName"),
                "conditions": p.get("status", {}).get("conditions", []),
                "container_statuses": p.get("status", {}).get("containerStatuses", []),
            }
            for p in pods.get("items", [])
        ],
        "endpoint_slices": [
            {
                "name": item.get("metadata", {}).get("name"),
                "service_name": item.get("metadata", {}).get("labels", {}).get(
                    "kubernetes.io/service-name"
                ),
                "endpoints": [
                    {
                        "addresses": endpoint.get("addresses", []),
                        "target_ref": endpoint.get("targetRef"),
                        "conditions": endpoint.get("conditions", {}),
                    }
                    for endpoint in item.get("endpoints", [])
                ],
            }
            for item in slices.get("items", [])
        ],
    }


def summarize_lifecycle(snapshots):
    pods = {}
    for snap in snapshots:
        for pod in snap.get("pods", []):
            uid = pod.get("uid")
            if not uid:
                continue
            record = pods.setdefault(uid, {
                "uid": uid, "name": pod.get("name"), "owners": pod.get("owners", []),
                "creation_timestamp": pod.get("creation_timestamp"),
                "first_observed_epoch": snap["observed_epoch"],
                "last_observed_epoch": snap["observed_epoch"],
                "deletion_timestamp": None, "actual_container_termination": [],
            })
            record["last_observed_epoch"] = snap["observed_epoch"]
            record["deletion_timestamp"] = pod.get("deletion_timestamp") or record["deletion_timestamp"]
            for status in pod.get("container_statuses", []):
                terminated = status.get("state", {}).get("terminated")
                if terminated:
                    record["actual_container_termination"].append({
                        "container": status.get("name"),
                        "finished_at": terminated.get("finishedAt"),
                        "reason": terminated.get("reason"),
                        "exit_code": terminated.get("exitCode"),
                    })
    final_uids = {pod.get("uid") for pod in snapshots[-1].get("pods", [])} if snapshots else set()
    for uid, record in pods.items():
        record["termination_observed"] = bool(record["actual_container_termination"])
        record["right_censored"] = (
            uid in final_uids and not record["termination_observed"]
        )
        record["termination_observation_status"] = (
            "observed"
            if record["termination_observed"]
            else "pod_still_present_at_end"
            if uid in final_uids
            else "pod_disappeared_without_container_termination_evidence"
        )
        record["endpoint_removal_is_drain_proof"] = False
    return list(pods.values())


def _csv_rows(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader), set(reader.fieldnames or [])


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_file(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _counter(report, name):
    value = report.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"driver_report.json has an invalid {name} counter")
    return value


def validate_phase_artifacts(root, plan, phase, istio_status="UNAVAILABLE"):
    required = {
        "client_requests.csv": {
            "session_id", "endpoint", "t_start", "t_end", "status",
            "latency_ms", "redirect_count", "error", "request_id",
            "method", "redirect_chain", "censored_at",
        },
        "sessions.csv": {
            "session_id", "scheduled_ts", "actual_start_ts", "end_ts",
            "dropped", "outcome", "planned_requests", "censored_at",
        },
        "in_flight.csv": {
            "sessions_started", "sessions_completed", "requests_started",
            "requests_completed", "requests_in_flight", "sessions_in_flight",
        },
        "node_metrics.csv": {
            "timestamp", "service", "cpu_cores", "cpu_throttle_ratio",
            "replicas", "replicas_desired",
        },
        "cpu_counter_10s.csv": {
            "timestamp", "series_id", "service", "cpu_seconds_total",
        },
        "service_metrics.csv": {
            "timestamp", "service", "request_count", "error_count",
            "latency_p95_ms",
        },
        "edge_metrics.csv": {
            "timestamp", "source", "target", "call_count", "error_count",
            "latency_p50_ms", "latency_p95_ms",
        },
        "jaeger_server_spans.csv": {
            "timestamp", "bucket_timestamp", "service", "latency_ms", "error",
            "operation", "trace_id", "span_id", "end_timestamp", "endpoint",
            "effective_service_latency_ms",
        },
        "arrival_trace.csv": {"t", "kind", "source", "size", "state"},
    }
    report = {
        "status": "PASS",
        "files": {},
        "right_censoring_preserved": True,
        "istio_request_counters_and_histograms_collected": False,
    }
    csv_contents = {}
    for name, fields in required.items():
        path = Path(root) / name
        if not path.is_file():
            raise FileNotFoundError(f"required instrumentation artifact missing: {path}")
        rows, actual = _csv_rows(path)
        missing = fields - actual
        if missing:
            raise ValueError(f"{name} missing fields: {sorted(missing)}")
        report["files"][name] = {
            "fields_present": sorted(fields),
            "row_count": len(rows),
        }
        csv_contents[name] = rows

    driver = _json_file(Path(root) / "driver_report.json")
    driver_started = _json_file(Path(root) / "driver_started.json")
    trace_meta = _json_file(Path(root) / "trace_meta.json")
    meta = _json_file(Path(root) / "meta.json")
    collection = _json_file(Path(root) / "collect_report.json")
    expected_seed = int(plan["seed"])
    expected_duration = int(phase["duration_sec"])
    expected_scenario = plan["scenario"]
    if (
        driver.get("scenario") != expected_scenario
        or driver.get("seed") != expected_seed
        or driver.get("duration") != expected_duration
        or driver_started.get("scenario") != expected_scenario
        or driver_started.get("seed") != expected_seed
        or meta.get("scenario") != expected_scenario
        or meta.get("seed") != expected_seed
        or meta.get("duration_sec") != expected_duration
        or meta.get("trace_sampling_percentage") != "10"
    ):
        raise ValueError("loadgen artifacts differ from the registered smoke workload")

    profile = meta.get("profiling", {})
    if (
        profile.get("protocol") != plan["schema"]
        or profile.get("phase") != phase["name"]
        or profile.get("frontend_replicas") != phase["frontend_replicas"]
        or profile.get("seed") != expected_seed
        or profile.get("repeat") != 0
        or profile.get("abort_rules") != plan["safety"]["abort_rules"]
        or meta.get("load_multiplier") != plan["load_multiplier"]
    ):
        raise ValueError("loadgen profile, workload multiplier, or live abort rules differ")
    if not isinstance(meta.get("code_sha256"), dict):
        raise ValueError("meta.json has no actual loadgen code hashes")
    expected_code_files = {
        "locustfile.py", "arrival_models.py", "collect_metrics.py",
        "run-profile-loadgen.sh", f"{expected_scenario}.py",
    }
    code_hashes = meta["code_sha256"]
    if any(
        not isinstance(code_hashes.get(name), str)
        or len(code_hashes[name]) != 64
        or any(char not in "0123456789abcdef" for char in code_hashes[name].lower())
        for name in expected_code_files
    ):
        raise ValueError("meta.json is missing required actual loadgen code hashes")

    trace_start = float(driver.get("trace_start_epoch", math.nan))
    marker_start = float(driver_started.get("trace_start_epoch", math.nan))
    if (
        not math.isfinite(trace_start)
        or not math.isfinite(marker_start)
        or abs(trace_start - marker_start) > 1e-6
        or not math.isclose(
            trace_start,
            float(meta.get("start", math.nan)),
            abs_tol=1.0,
        )
    ):
        raise ValueError("actual driver trace start is missing or inconsistent")
    if (
        driver_started.get("trace_sha256") != trace_meta.get("trace_sha256")
        or trace_meta.get("n_events") != _counter(driver, "planned")
        or len(csv_contents["arrival_trace.csv"]) != _counter(driver, "planned")
        or meta.get("trace_sha256") != _sha256_file(Path(root) / "arrival_trace.csv")
    ):
        raise ValueError("registered trace identity or serialized arrival trace is inconsistent")

    planned = _counter(driver, "planned")
    started = _counter(driver, "started")
    dropped = _counter(driver, "dropped")
    completed = _counter(driver, "completed")
    failed = _counter(driver, "failed")
    unfinished = _counter(driver, "unfinished")
    session_rows = csv_contents["sessions.csv"]
    dropped_rows = sum(int(row["dropped"]) for row in session_rows)
    if (
        driver.get("execution_logging_error")
        or driver.get("trace_events_total") != planned
        or len(session_rows) != planned
        or len({row["session_id"] for row in session_rows}) != planned
        or dropped_rows != dropped
        or planned != started + dropped
        or started != completed + failed + unfinished
    ):
        raise ValueError("driver/session arrival conservation failed")
    if dropped > plan["safety"]["max_dropped"]:
        raise RuntimeError("smoke failed the dropped-session safety threshold")
    if unfinished > plan["safety"]["max_unfinished"]:
        raise RuntimeError("smoke failed the unfinished-session safety threshold")

    client_rows = csv_contents["client_requests.csv"]
    request_starts = sum(bool(row["t_start"]) for row in client_rows)
    request_completions = sum(bool(row["t_end"]) for row in client_rows)
    censored_requests = sum(bool(row["censored_at"]) for row in client_rows)
    inflight_rows = csv_contents["in_flight.csv"]
    if (
        not client_rows
        or not inflight_rows
        or not csv_contents["node_metrics.csv"]
        or not csv_contents["cpu_counter_10s.csv"]
    ):
        raise ValueError("client, in-flight, or CPU instrumentation is empty")
    frontend_node_rows = [
        row for row in csv_contents["node_metrics.csv"]
        if row["service"] == "frontend"
    ]
    if not frontend_node_rows or not any(
        row["cpu_cores"] and row["cpu_throttle_ratio"]
        for row in frontend_node_rows
    ):
        raise ValueError("frontend CPU or throttling measurements are unavailable")
    if not any(row["service"] == "frontend" for row in csv_contents["cpu_counter_10s.csv"]):
        raise ValueError("frontend raw CPU counters are unavailable")
    if "prometheus_query_failures" not in collection or collection.get("prometheus_query_failures"):
        raise ValueError("Prometheus collection reported query failures")

    if (
        "jaeger_failed_queries" not in collection
        or "jaeger_truncated_windows" not in collection
    ):
        raise ValueError("collect_report.json is missing Jaeger query status")
    jaeger_failures = collection.get("jaeger_failed_queries", [])
    if jaeger_failures or int(collection.get("jaeger_truncated_windows", 0)) > 0:
        raise ValueError("Jaeger query failed or returned truncated windows")
    spans = csv_contents["jaeger_server_spans.csv"]
    if not spans:
        raise ValueError("no sampled Jaeger server spans; trace availability is unverified")

    report["client_operations"] = {
        "top_level_operation_rows": len(client_rows),
        "operation_starts": request_starts,
        "operation_completions": request_completions,
        "right_censored_operations": censored_requests,
        "session_arrivals_are_a_separate_population": True,
    }
    report["session_conservation"] = {
        "planned": planned, "started": started, "dropped": dropped,
        "completed": completed, "failed": failed, "unfinished": unfinished,
    }
    report["online_abort_guard"] = {
        "applied": True,
        "rules": plan["safety"]["abort_rules"],
        "max_unfinished_post_period": plan["safety"]["max_unfinished"],
    }
    report["cpu_instrumentation"] = {
        "frontend_resource_rows": len(frontend_node_rows),
        "raw_counter_rows": len(csv_contents["cpu_counter_10s.csv"]),
        "frontend_cpu_and_throttling_available": True,
    }
    report["jaeger_trace_availability"] = {
        "successful_queries": True,
        "sampled_server_span_rows": len(spans),
        "sample_adequacy": "not assessed; 10% sampling",
        "source": "Jaeger sampled spans, not Istio request counters or histograms",
    }
    if istio_status == "PASS":
        istio_files = {
            "istio_request_counters.csv": {"timestamp", "labels_json", "value"},
            "istio_latency_histogram_buckets.csv": {"timestamp", "labels_json", "value"},
        }
        for name, fields in istio_files.items():
            rows, actual = _csv_rows(Path(root) / name)
            if fields - actual or not rows:
                raise ValueError(f"{name} is missing verified Istio telemetry")
            report["files"][name] = {
                "fields_present": sorted(fields),
                "row_count": len(rows),
            }
        report["istio_request_counters_and_histograms_collected"] = True
    else:
        report["istio_telemetry_status"] = {
            "status": "UNAVAILABLE",
            "reason": "preflight did not verify both Istio metric families",
        }
    report["endpoint_removal_treated_as_complete_drain"] = False
    return report


def _assert_physical_inventory(inventory, lifecycle):
    deployment_uids = {
        uid
        for item in inventory.get("deployments", {}).values()
        for uid in item.get("pod_uids", [])
    }
    pod_uids = [pod.get("uid") for pod in lifecycle.get("pods", [])]
    if (
        any(not uid for uid in pod_uids)
        or len(pod_uids) != len(set(pod_uids))
        or len(pod_uids) != inventory.get("physical_total")
        or set(pod_uids) != deployment_uids
    ):
        raise RuntimeError("physical Pod inventory is incomplete or changed between observations")
    return len(pod_uids)


def _shared_preflight_capabilities(args, plan, live):
    probe_module = live._load_preflight_probe()
    probe_args = type("SmokeDependencyProbeArgs", (), {
        "ssh_target": args.loadgen_target,
        "observability_ssh_target": args.observability_target,
        "k3s_ssh_target": args.k3s_target,
        "ssh_key": args.ssh_key,
        "remote_dir": args.remote_dir,
        "kube_context": args.kube_context,
        "namespace": args.namespace,
        "max_clock_skew_ms": 100,
        "required_monitoring_ttl_sec": (
            plan["derived_budget_sec_before_overhead"]
            + plan["timing"]["recovery_sec"]
        ),
    })()
    capabilities = probe_module.probe_new_pilot_dependencies(
        probe_args,
        {"max_clock_error_sec": plan["safety"]["max_clock_error_sec"]},
    )
    if not isinstance(capabilities, dict):
        raise RuntimeError("shared profiling dependency probe returned malformed results")
    required = ("locust", "jaeger", "clock", "instrumentation")
    failed = {
        name: capabilities.get(name, {})
        for name in required
        if capabilities.get(name, {}).get("status") != "PASS"
    }
    prometheus = capabilities.get("prometheus", {})
    istio_status = "PASS"
    if prometheus.get("status") == "UNVERIFIED" and "no retained frontend request series" in prometheus.get("reason", ""):
        istio_status = "UNAVAILABLE"
    elif prometheus.get("status") != "PASS":
        failed["prometheus"] = prometheus
    if failed:
        raise RuntimeError(f"shared read-only dependency preflight failed: {failed}")

    coordinator = live.load_coordinator()
    registry_path = (
        HERE.parent / "research" / "p2"
        / "cross_scenario_registry_v3.json"
    )
    registry = coordinator.read_json(registry_path)
    sync_manifest = live.probe_sync_manifest(args, registry, coordinator)
    if sync_manifest.get("status") != "PASS":
        raise RuntimeError(f"registered remote code-hash preflight failed: {sync_manifest}")
    return capabilities, sync_manifest, istio_status


def preflight(args, plan, live):
    if Path(args.output).exists():
        raise FileExistsError(f"refusing to overwrite smoke output: {args.output}")
    lock_name = "cross-scenario-executor-lock"
    lock = subprocess.check_output(
        live.kubectl_base(args) + [
            "get", "configmap", lock_name, "--ignore-not-found", "-o", "name",
        ],
        text=True,
        timeout=30,
    ).strip()
    if lock:
        raise RuntimeError("another live executor owns the namespace lock")

    permissions = {}
    for verb, resource in (
        ("get", "pods"),
        ("list", "endpointslices.discovery.k8s.io"),
        ("get", "deployments"),
        ("get", f"configmap/{lock_name}"),
        ("update", "deployments/scale"),
        ("create", "configmaps"),
        ("delete", "configmaps"),
    ):
        command = live.kubectl_base(args) + ["auth", "can-i", verb, resource]
        permissions[f"{verb}:{resource}"] = subprocess.check_output(
            command, text=True, timeout=30
        ).strip().lower()
    if any(value != "yes" for value in permissions.values()):
        raise RuntimeError(f"required Kubernetes permission missing: {permissions}")

    inventory = live.cluster_inventory(args)
    live.admission(inventory, plan)
    if (
        inventory.get("context") != args.kube_context
        or inventory.get("namespace") != args.namespace
        or inventory["deployments"]["frontend"]["desired"]
        != plan["baseline_frontend_replicas"]
    ):
        raise RuntimeError("cluster context, namespace, or frontend baseline differs from plan")
    lifecycle = lifecycle_snapshot(args, live, inventory)
    physical_total = _assert_physical_inventory(inventory, lifecycle)
    projected = (
        physical_total - inventory["deployments"]["frontend"]["physical"] + 2
    )
    if projected > plan["safety"]["max_total_app_pods_including_redis"]:
        raise RuntimeError("scale-up would exceed the 17 physical-Pod budget")

    capabilities, sync_manifest, istio_status = _shared_preflight_capabilities(
        args, plan, live
    )
    remote_paths = []
    for phase in plan["phases"]:
        remote = f"{args.remote_results}/{Path(args.output).name}/{phase['name']}"
        command = live.ssh_base(args) + [shlex.join(["test", "!", "-e", remote])]
        subprocess.run(command, check=True, timeout=20)
        remote_paths.append(remote)
    return {
        "status": "PASS",
        "mutated": False,
        "inventory": inventory,
        "physical_pod_count": physical_total,
        "projected_physical_total_at_frontend_2": projected,
        "permissions": permissions,
        "dependencies": capabilities,
        "sync_manifest": sync_manifest,
        "istio_telemetry_preflight": istio_status,
        "remote_output_paths": remote_paths,
        "smoke_code_sha256": _sha256_file(Path(__file__)),
        "budget_includes_pending_terminating_redis_and_every_namespace_pod": True,
    }


def _collect_istio_metric(args, metric_name, namespace, start, end):
    script = (
        "import json,sys,urllib.parse,urllib.request; "
        "metric,namespace,start,end=sys.argv[1:5]; "
        "query=metric+'{destination_workload_namespace='+json.dumps(namespace)+'}'; "
        "params=urllib.parse.urlencode({'query':query,'start':start,'end':end,'step':'10'}); "
        "url='http://127.0.0.1:9090/api/v1/query_range?'+params; "
        "payload=json.load(urllib.request.urlopen(url,timeout=20)); "
        "(_ for _ in ()).throw(RuntimeError(str(payload))) "
        "if payload.get('status')!='success' else None; "
        "print(json.dumps(payload.get('data',{}).get('result',[]),separators=(',',':')))"
    )
    remote_command = shlex.join([
        "python3", "-c", script, metric_name, namespace, str(start), str(end)
    ])
    ssh = [
        "ssh", "-i", str(Path(args.ssh_key).expanduser()),
        "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
        args.observability_target,
    ]
    payload = subprocess.check_output(
        ssh + [remote_command], text=True, timeout=60
    )
    result = json.loads(payload)
    rows = []
    for series in result:
        labels = series.get("metric")
        values = series.get("values")
        if not isinstance(labels, dict) or not isinstance(values, list):
            raise ValueError(f"malformed Prometheus {metric_name} range response")
        labels_json = json.dumps(labels, sort_keys=True, separators=(",", ":"))
        for timestamp, value in values:
            numeric = float(value)
            if math.isfinite(numeric):
                rows.append({
                    "timestamp": timestamp,
                    "labels_json": labels_json,
                    "value": numeric,
                })
    return rows


def collect_istio_telemetry(args, phase_dir, meta):
    origin = float(meta["profiling"]["actual_trace_start_epoch"])
    duration = int(meta["duration_sec"])
    definitions = (
        (
            "istio_requests_total",
            "istio_request_counters.csv",
        ),
        (
            "istio_request_duration_milliseconds_bucket",
            "istio_latency_histogram_buckets.csv",
        ),
    )
    for metric, filename in definitions:
        rows = _collect_istio_metric(
            args, metric, args.namespace, origin, origin + duration
        )
        if not rows:
            raise RuntimeError(f"verified Istio metric produced no smoke samples: {metric}")
        with (Path(phase_dir) / filename).open(
            "x", encoding="utf-8", newline=""
        ) as stream:
            writer = csv.DictWriter(
                stream, fieldnames=("timestamp", "labels_json", "value")
            )
            writer.writeheader()
            writer.writerows(rows)


def _inventory_uids(inventory):
    return {
        name: tuple(item["pod_uids"])
        for name, item in sorted(inventory["deployments"].items())
    }


def wait_ready_with_lifecycle(
    args, plan, snapshot, target_frontend, stable_sec, audit, snapshots, live,
    emit=None,
):
    started = time.monotonic()
    deadline = started + stable_sec + plan["timing"]["ready_timeout_sec"]
    poll_sec = float(plan["timing"]["poll_sec"])
    max_gap_sec = float(plan["timing"].get("readiness_max_observation_gap_sec", 10.0))
    max_age_sec = float(plan["timing"].get("readiness_max_observation_age_sec", 10.0))
    max_probe_sec = float(plan["timing"].get("readiness_max_probe_sec", max_gap_sec))
    if not (0 < poll_sec <= max_gap_sec and 0 < max_age_sec and 0 < max_probe_sec):
        raise ValueError("invalid readiness cadence/freshness contract")
    stable_from = None
    stable_uids = None
    previous_completed_epoch = None
    next_poll = started
    sequence = 0
    while time.monotonic() <= deadline:
        probe_started_mono = time.monotonic()
        probe_started_epoch = time.time()
        inventory = live.cluster_inventory(args)
        inventory_done_mono = time.monotonic()
        live.transition_admission(inventory, plan, snapshot, target_frontend)
        observation = lifecycle_snapshot(
            args, live, inventory, include_endpoint_slices=False
        )
        probe_completed_mono = time.monotonic()
        probe_completed_epoch = time.time()
        _assert_physical_inventory(inventory, observation)
        snapshots.append(observation)
        frontend = inventory["deployments"]["frontend"]
        healthy = (
            frontend["desired"] == target_frontend
            and frontend["ready"] == target_frontend
            and frontend["physical"] == target_frontend
            and frontend["pending"] == 0
            and frontend["terminating"] == 0
        )
        current_uids = _inventory_uids(inventory)
        gap_ok = (
            previous_completed_epoch is None
            or probe_completed_epoch - previous_completed_epoch <= max_gap_sec
        )
        identity_stable = stable_uids is None or current_uids == stable_uids
        inventory_age = probe_completed_epoch - float(inventory["observed_epoch"])
        lifecycle_age = probe_completed_epoch - float(observation["observed_epoch"])
        freshness_ok = (
            0 <= inventory_age <= max_age_sec
            and 0 <= lifecycle_age <= max_age_sec
        )
        probe_duration = probe_completed_mono - probe_started_mono
        probe_duration_ok = probe_duration <= max_probe_sec
        reset_reasons = []
        if not healthy:
            reset_reasons.append("health_predicate_failed")
        if not gap_ok:
            reset_reasons.append("observation_gap_exceeded")
        if not identity_stable:
            reset_reasons.append("pod_uid_changed")
        if not freshness_ok:
            reset_reasons.append("observation_stale_or_future")
        if not probe_duration_ok:
            reset_reasons.append("probe_duration_exceeded")
        observation["readiness"] = {
            "sequence": sequence,
            "target_frontend": target_frontend,
            "healthy": bool(healthy),
            "health_predicates": {
                "desired_matches": frontend["desired"] == target_frontend,
                "ready_matches": frontend["ready"] == target_frontend,
                "physical_matches": frontend["physical"] == target_frontend,
                "pending_zero": frontend["pending"] == 0,
                "terminating_zero": frontend["terminating"] == 0,
            },
            "observation_gap_ok": gap_ok,
            "observation_gap_sec": (
                None if previous_completed_epoch is None
                else probe_completed_epoch - previous_completed_epoch
            ),
            "max_observation_gap_sec": max_gap_sec,
            "pod_identity_stable": identity_stable,
            "uid_inventory": {name: list(values) for name, values in current_uids.items()},
            "inventory_age_sec": inventory_age,
            "lifecycle_age_sec": lifecycle_age,
            "freshness_ok": freshness_ok,
            "probe_started_epoch": probe_started_epoch,
            "probe_completed_epoch": probe_completed_epoch,
            "inventory_probe_sec": inventory_done_mono - probe_started_mono,
            "lifecycle_probe_sec": probe_completed_mono - inventory_done_mono,
            "probe_duration_sec": probe_duration,
            "probe_duration_ok": probe_duration_ok,
            "deadline_overrun_sec": max(0.0, probe_completed_mono - deadline),
            "stability_reset_reasons": reset_reasons,
        }
        append_jsonl(audit, {
            "kind": "READINESS_OBSERVATION",
            "epoch": probe_completed_epoch,
            "sequence": sequence,
            "probe_duration_sec": probe_duration,
            "observation_gap_sec": (
                None if previous_completed_epoch is None
                else probe_completed_epoch - previous_completed_epoch
            ),
            "stability_reset_reasons": reset_reasons,
            "health_predicates": observation["readiness"]["health_predicates"],
            "pod_uids": observation["readiness"]["uid_inventory"],
        })
        if emit is not None:
            emit({
                "kind": "READINESS_OBSERVATION",
                "epoch": probe_completed_epoch,
                "readiness": observation["readiness"],
                "inventory": inventory,
                "lifecycle": observation,
            })
        now = time.monotonic()
        if healthy and gap_ok and identity_stable and freshness_ok and probe_duration_ok:
            if stable_from is None:
                stable_from = now
                stable_uids = current_uids
            if now - stable_from >= stable_sec:
                confirmation_started_mono = time.monotonic()
                confirmation_started_epoch = time.time()
                fresh = live.cluster_inventory(args)
                live.transition_admission(fresh, plan, snapshot, target_frontend)
                fresh_observation = lifecycle_snapshot(args, live, fresh)
                _assert_physical_inventory(fresh, fresh_observation)
                confirmation_completed_mono = time.monotonic()
                snapshots.append(fresh_observation)
                fresh_completed_epoch = time.time()
                fresh_gap = fresh_completed_epoch - probe_completed_epoch
                confirmation_probe_duration = (
                    confirmation_completed_mono - confirmation_started_mono
                )
                fresh_age = fresh_completed_epoch - float(fresh["observed_epoch"])
                fresh_reasons = []
                if fresh["observed_epoch"] <= inventory["observed_epoch"]:
                    fresh_reasons.append("confirmation_not_newer")
                if _inventory_uids(fresh) != current_uids:
                    fresh_reasons.append("confirmation_uid_changed")
                fresh_frontend = fresh["deployments"]["frontend"]
                if not (
                    fresh_frontend["desired"] == target_frontend
                    and fresh_frontend["ready"] == target_frontend
                    and fresh_frontend["physical"] == target_frontend
                    and not fresh_frontend["pending"]
                    and not fresh_frontend["terminating"]
                ):
                    fresh_reasons.append("confirmation_health_predicate_failed")
                if not 0 <= fresh_age <= max_age_sec:
                    fresh_reasons.append("confirmation_stale_or_future")
                if confirmation_probe_duration > max_probe_sec:
                    fresh_reasons.append("confirmation_probe_duration_exceeded")
                fresh_observation["readiness"] = {
                    "sequence": sequence + 1,
                    "confirmation": True,
                    "observation_gap_sec": fresh_gap,
                    "confirmation_started_epoch": confirmation_started_epoch,
                    "confirmation_completed_epoch": fresh_completed_epoch,
                    "inventory_age_sec": fresh_age,
                    "probe_duration_sec": confirmation_probe_duration,
                    "deadline_overrun_sec": max(0.0, confirmation_completed_mono - deadline),
                    "stability_reset_reasons": fresh_reasons,
                }
                if emit is not None:
                    emit({
                        "kind": "READINESS_CONFIRMATION",
                        "epoch": fresh_completed_epoch,
                        "readiness": fresh_observation["readiness"],
                        "inventory": fresh,
                        "lifecycle": fresh_observation,
                    })
                if (
                    fresh_reasons
                ):
                    stable_from = None
                    stable_uids = None
                else:
                    live.append_audit(
                        audit, "READY_STABLE", frontend=target_frontend,
                        stable_sec=stable_sec,
                    )
                    return fresh
        else:
            stable_from = None
            stable_uids = None
        previous_completed_epoch = probe_completed_epoch
        sequence += 1
        next_poll += poll_sec
        now = time.monotonic()
        if now >= deadline:
            break
        sleep_sec = min(max(0.0, next_poll - now), max(0.0, deadline - now))
        if sleep_sec:
            time.sleep(sleep_sec)
    append_jsonl(audit, {
        "kind": "READY_STABILITY_TIMEOUT",
        "epoch": time.time(),
        "target_frontend": target_frontend,
        "stable_sec": stable_sec,
        "observation_count": len(snapshots),
        "last_probe_completed_epoch": (
            None if previous_completed_epoch is None else previous_completed_epoch
        ),
        "stability_active": stable_from is not None,
    })
    raise RuntimeError("READY stability timeout with lifecycle history retained")


def run_phase(
    args, plan, phase, root, baseline_snapshot, snapshots, audit, live,
    safety_state, istio_status,
):
    remote = f"{args.remote_results}/{root.name}/{phase['name']}"
    local = root / phase["name"]
    profile = {
        "protocol": plan["schema"], "phase": phase["name"],
        "frontend_replicas": phase["frontend_replicas"],
        "seed": plan["seed"],
        "repeat": 0,
        "load_multiplier": plan["load_multiplier"],
        "abort_rules": plan["safety"]["abort_rules"],
        "schedule": [{
            "phase": phase["name"],
            "service": "frontend",
            "replicas": phase["frontend_replicas"],
        }],
    }
    env = {
        "PROFILE_CELL_JSON": json.dumps(profile, separators=(",", ":")),
        "COLLECTION_LOCK_JSON": "{}",
        "COLLECTION_PROTOCOL_VERSION": plan["schema"],
        "TRACE_SAMPLING_PERCENTAGE": "10",
        "LOAD_MULTIPLIER": str(plan["load_multiplier"]),
        "DRAIN_SEC": str(plan["timing"]["drain_sec"]),
        "NAMESPACE": args.namespace,
    }
    duration = int(phase["duration_sec"])
    command = ["env"] + [f"{key}={value}" for key, value in env.items()] + [
        "setsid", "timeout", "--signal=TERM", "--kill-after=15s",
        str(duration + int(plan["timing"]["drain_sec"]) + 300),
        "bash", f"{args.remote_dir}/run-profile-loadgen.sh",
        plan["scenario"], str(plan["seed"]), str(duration), "5",
        str(plan["max_concurrent"]), remote,
    ]
    live.append_audit(
        audit, "PHASE_STARTED", phase=phase["name"], seed=plan["seed"],
        profile=profile,
    )
    process = None
    try:
        process = subprocess.Popen(live.ssh_base(args) + [shlex.join(command)])
        safety_state["remote_stopped"] = False
        while process.poll() is None:
            inventory = live.cluster_inventory(args)
            observation = lifecycle_snapshot(args, live, inventory)
            _assert_physical_inventory(inventory, observation)
            snapshots.append(observation)
            live.workload_admission(
                inventory, plan, baseline_snapshot, phase["frontend_replicas"]
            )
            time.sleep(plan["timing"]["poll_sec"])
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)
    except BaseException:
        try:
            live.remote_abort(args, remote)
            safety_state["remote_stopped"] = True
            if process is not None and process.poll() is None:
                process.wait(timeout=30)
        except BaseException as stop_error:
            safety_state["remote_stopped"] = False
            raise RuntimeError(
                "remote workload stop is unconfirmed; restoration is withheld"
            ) from stop_error
        raise
    live.remote_abort(args, remote)
    safety_state["remote_stopped"] = True
    local.mkdir(parents=True, exist_ok=False)
    subprocess.run([
        "rsync", "-a", "-e", shlex.join(live.ssh_base(args)[:-1]),
        f"{args.loadgen_target}:{remote}/", str(local) + "/",
    ], check=True, timeout=600)
    meta = _json_file(local / "meta.json")
    meta["profiling"]["actual_trace_start_epoch"] = _json_file(
        local / "driver_started.json"
    )["trace_start_epoch"]
    if istio_status == "PASS":
        collect_istio_telemetry(args, local, meta)
    artifact_report = validate_phase_artifacts(
        local, plan, phase, istio_status=istio_status
    )
    artifact_report["trace_identity"] = _json_file(
        local / "driver_started.json"
    )["trace_sha256"]
    (local / "instrumentation_validation.json").write_text(
        json.dumps(artifact_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    live.append_audit(
        audit, "PHASE_COMPLETED", phase=phase["name"],
        trace_identity=artifact_report["trace_identity"],
        session_conservation=artifact_report["session_conservation"],
    )
    return artifact_report


def _write_json(path, value):
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def append_jsonl(path, value):
    with Path(path).open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def execute(args, plan, live, preflight_report):
    if not args.approve_live:
        raise RuntimeError("live smoke requires --execute --approve-live")
    if not isinstance(preflight_report, dict) or preflight_report.get("status") != "PASS":
        raise RuntimeError("live smoke requires a passing read-only preflight result")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    audit = output / "audit.jsonl"
    _write_json(output / "preflight.json", preflight_report)
    live.append_audit(audit, "RUN_STARTED", smoke_code_sha256=preflight_report["smoke_code_sha256"])
    snapshots = []
    lock_name = "cross-scenario-executor-lock"
    lock_owner = uuid.uuid4().hex
    lock_acquired = False
    snapshot = None
    needs_restore = False
    restored = None
    safety_state = {"remote_stopped": True}
    trace_identities = []
    _write_json(output / "run_status.json", {
        "status": "RUNNING",
        "protocol": plan["identity"],
        "preflight": "PASS",
    })
    try:
        subprocess.run(
            live.kubectl_base(args) + [
                "create", "configmap", lock_name,
                "--from-literal=owner=" + lock_owner,
                "--from-literal=pair_id=" + plan["identity"],
            ],
            check=True,
            timeout=30,
        )
        lock_acquired = True
        snapshot = live.cluster_inventory(args)
        live.admission(snapshot, plan)
        if (
            snapshot.get("context") != args.kube_context
            or snapshot.get("namespace") != args.namespace
            or snapshot["deployments"]["frontend"]["desired"]
            != plan["baseline_frontend_replicas"]
        ):
            raise RuntimeError("fresh post-lock inventory differs from the approved baseline")
        initial_lifecycle = lifecycle_snapshot(args, live, snapshot)
        _assert_physical_inventory(snapshot, initial_lifecycle)
        snapshots.append(initial_lifecycle)
        _write_json(output / "authoritative_snapshot.json", {
            "snapshot_epoch": snapshot["observed_epoch"],
            "inventory": snapshot,
            "lifecycle": initial_lifecycle,
        })
        live.append_audit(
            audit, "AUTHORITATIVE_SNAPSHOT", observed_epoch=snapshot["observed_epoch"],
            deployment_uids={
                name: item["uid"] for name, item in snapshot["deployments"].items()
            },
            replica_vector={
                name: item["desired"] for name, item in snapshot["deployments"].items()
            },
        )
        reports = []
        for index, phase in enumerate(plan["phases"]):
            target = phase["frontend_replicas"]
            needs_restore = True
            live.scale_frontend(args, plan, snapshot, target, audit)
            stable_key = "baseline_stable_sec" if index == 0 else (
                "scale_up_stable_sec" if target == 2 else "scale_down_stable_sec"
            )
            stable_inventory = wait_ready_with_lifecycle(
                args, plan, snapshot, target, plan["timing"][stable_key],
                audit, snapshots, live,
            )
            live.append_audit(
                audit, "ACTION_EFFECTIVE", phase=phase["name"], replicas=target,
                observed_epoch=stable_inventory["observed_epoch"],
            )
            report = run_phase(
                args, plan, phase, output, snapshot, snapshots, audit, live,
                safety_state, preflight_report["istio_telemetry_preflight"],
            )
            reports.append(report)
            trace_identities.append(report["trace_identity"])
        if len(set(trace_identities)) != 1:
            raise RuntimeError("matched smoke phases did not execute the identical registered trace")
    except BaseException as exc:
        phase_error = exc
    else:
        phase_error = None

    restore_error = None
    if snapshot is not None and needs_restore:
        if not safety_state["remote_stopped"]:
            restore_error = RuntimeError(
                "remote workload stop is unconfirmed; automatic restore intentionally withheld"
            )
        else:
            try:
                restored = live.restore_all(args, plan, snapshot, audit)
                original_frontend = snapshot["deployments"]["frontend"]["desired"]
                live.admission(
                    restored, plan, snapshot, {original_frontend}
                )
                final_lifecycle = lifecycle_snapshot(args, live, restored)
                _assert_physical_inventory(restored, final_lifecycle)
                if any(
                    restored["deployments"][name]["desired"]
                    != original["desired"]
                    for name, original in snapshot["deployments"].items()
                ):
                    raise RuntimeError("fresh restore inventory differs from original replica vector")
                snapshots.append(final_lifecycle)
                _write_json(output / "restore_evidence.json", {
                    "inventory": restored,
                    "lifecycle": final_lifecycle,
                    "fresh_after_epoch": restored["fresh_after_epoch"],
                    "verified": True,
                })
            except BaseException as exc:
                restore_error = exc

    _write_json(output / "lifecycle_snapshots.json", snapshots)
    _write_json(output / "lifecycle_summary.json", summarize_lifecycle(snapshots))
    if restore_error is not None:
        _write_json(output / "run_status.json", {
            "status": "MANUAL_RECOVERY_REQUIRED",
            "phase_error": str(phase_error) if phase_error else None,
            "restore_error": str(restore_error),
            "executor_lock_retained": bool(lock_acquired),
        })
        if phase_error is not None:
            raise RuntimeError(
                "smoke failed and restore was not verified; executor lock retained"
            ) from restore_error
        raise RuntimeError(
            "smoke restore was not verified; executor lock retained"
        ) from restore_error

    try:
        if lock_acquired:
            live.release_executor_lock(args, lock_name, lock_owner)
            lock_acquired = False
    except BaseException as exc:
        _write_json(output / "run_status.json", {
            "status": "RESTORED_LOCK_CLEANUP_UNVERIFIED",
            "restore_verified": bool(restored),
            "lock_owner": lock_owner,
            "error": str(exc),
        })
        raise

    if phase_error is not None:
        _write_json(output / "run_status.json", {
            "status": "FAILED_RESTORED",
            "restore_verified": bool(restored),
            "error": str(phase_error),
        })
        raise phase_error
    _write_json(output / "run_status.json", {
        "status": "COMPLETED",
        "restore_verified": True,
        "trace_identity": trace_identities[0],
        "phase_reports": reports,
        "executor_lock_released": True,
    })
    return reports


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--output", default="dataset/instrumentation-smoke-v1")
    parser.add_argument("--kube-context", required=True)
    parser.add_argument("--namespace", default="online-boutique")
    parser.add_argument("--loadgen-target", required=True)
    parser.add_argument("--observability-target", required=True)
    parser.add_argument("--k3s-target", required=True)
    parser.add_argument("--ssh-key", required=True)
    parser.add_argument("--remote-dir", default="/home/ubuntu/load-testing")
    parser.add_argument("--remote-results", default="/home/ubuntu/dataset")
    return parser.parse_args(argv)


def _handle_sigterm(signum, _frame):
    raise KeyboardInterrupt("received SIGTERM; attempting safe stop and restore")


def main(argv=None):
    args = parse_args(argv)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    validate_plan(plan)
    if args.execute and not args.approve_live:
        raise RuntimeError("live smoke requires --execute --approve-live")
    live = _load_live()
    result = preflight(args, plan, live)
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.preflight_only:
        return 0
    previous_handler = signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        execute(args, plan, live, result)
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
