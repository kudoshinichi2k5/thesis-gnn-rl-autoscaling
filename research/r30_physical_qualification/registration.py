"""Build blocked, finite Q registration and I/V schema from fresh read-only evidence."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import integrated_pipeline as r30


def load(path): return json.loads(Path(path).read_text(encoding="utf-8"))


def build(preflight, out):
    preflight, out = Path(preflight), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    deployments = load(preflight / "deployments.json")["items"]
    by_name = {d["metadata"]["name"]: d for d in deployments}
    baseline = {s: by_name[s]["spec"]["replicas"] for s in r30.SERVICES}
    fixed = {"redis-cart": by_name["redis-cart"]["spec"]["replicas"]}
    namespace = load(preflight / "namespace.json")
    nodes = load(preflight / "nodes.json")["items"]
    pods = load(preflight / "pods_all.json")["items"]
    missing = []
    occupancy = {}
    pod_requests = []
    for n in nodes:
        name = n["metadata"]["name"]
        occupancy[name] = {"allocatable": n["status"]["allocatable"],
                           "known_cpu_requests_cores": 0, "known_memory_requests_bytes": 0,
                           "active_pod_count": 0, "complete": True}
    for pod in pods:
        if pod["status"].get("phase") in {"Succeeded", "Failed"}: continue
        name = pod["spec"].get("nodeName")
        if name not in occupancy:
            missing.append({"pod": pod["metadata"]["name"], "reason": "unassigned_or_unknown_node"})
            continue
        occupancy[name]["active_pod_count"] += 1
        item = {"namespace": pod["metadata"]["namespace"], "pod": pod["metadata"]["name"],
                "pod_uid": pod["metadata"].get("uid"), "node": name,
                "phase": pod["status"].get("phase"), "deletion_timestamp": pod["metadata"].get("deletionTimestamp"),
                "effective_cpu_request_cores": None, "effective_memory_request_bytes": None,
                "missing_reason": None}
        try:
            req = r30.effective_request(pod["spec"])
            occupancy[name]["known_cpu_requests_cores"] += req["cpu"]
            occupancy[name]["known_memory_requests_bytes"] += req["memory"]
            item["effective_cpu_request_cores"] = req["cpu"]
            item["effective_memory_request_bytes"] = req["memory"]
        except Exception as exc:
            occupancy[name]["complete"] = False
            item["missing_reason"] = str(exc)
            missing.append({"namespace": pod["metadata"]["namespace"],
                            "pod": pod["metadata"]["name"], "node": name,
                            "reason": str(exc)})
        pod_requests.append(item)
    with (out / "POD_EFFECTIVE_REQUESTS_CURRENT.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(pod_requests[0]))
        writer.writeheader(); writer.writerows(pod_requests)
    traces = r30.E24_PACKAGE / "QUALIFICATION" / "CAMPAIGN" / "REGISTRATION" / "traces"
    remote_probe_path = Path(__file__).parent / "current_preflight" / "remote_trace_probe.json"
    remote_probes = {str(item["level"]): item["remote"] for item in load(remote_probe_path)} if remote_probe_path.exists() else {}
    arms = []
    for order, level in enumerate(("0.5", "1")):
        path = traces / f"nhpp-220100-{level}.json"
        trace = load(path)
        arrival = r30.load_module("r30_registration_arrival", r30.E24 / "native" / "arrival_models.py")
        events = trace["events"]
        import hashlib
        event_hash = hashlib.sha256(json.dumps(events, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
        remote_identity = remote_probes.get(str(float(level)), {}).get("trace_identity")
        arms.append({"arm_id": f"Q-NHPP-220100-{level}-HOLD", "stage": "Q", "order": order,
                     "action": "HOLD", "service": "frontend", "target_replicas": baseline["frontend"],
                     "trace_path": path.relative_to(r30.ROOT).as_posix(), "trace_hash": r30.e24.filehash(path),
                     "event_hash": event_hash, "trace_identity": remote_identity or arrival.trace_identity(trace),
                     "frozen_trace_identity": arrival.trace_identity(trace),
                     "family": "nhpp", "seed": 220100, "load_level": float(level),
                     "duration_seconds": trace["duration"], "steady_start_seconds": 300,
                     "drain_seconds": 120, "anchor_seconds": 300,
                     "action_tolerance_seconds": 15,
                     "planned_session_events": len(events), "expected_operation_starts": None,
                     "regime_label": "candidate_only_not_physically_qualified"})
    q = {"schema": "r30-integrated-v1", "status": "DRAFT_BLOCKED",
         "cluster_ssh_host": (preflight / "hostname.txt").read_text().strip(),
         "cluster_ssh_ip": load(preflight / "receipts.json")["metadata"]["host"],
         "node_app_ip": load(preflight / "receipts.json")["metadata"]["host"],
         "loadgen_ip": "192.168.120.235", "remote_bundle_dir": "/home/ubuntu/load-testing/r30-q-v1",
         "remote_out_base": "/home/ubuntu/r30-q-runs",
         "remote_source_manifest_sha256": r30.e24.filehash(Path(__file__).parent / "remote_bundle" / "r30-q-v1" / "source_manifest.json")
             if (Path(__file__).parent / "remote_bundle" / "r30-q-v1" / "source_manifest.json").exists() else None,
         "campaign_id": "R30-Q-NHPP-220100", "max_budget_runs": 2,
         "context": (preflight / "context.txt").read_text().strip(),
         "server": "https://127.0.0.1:6443", "namespace": namespace["metadata"]["name"],
         "namespace_uid": namespace["metadata"]["uid"],
         "services": list(r30.SERVICES), "baseline": baseline, "fixed_replicas": fixed,
         "deployment_uids": {s: by_name[s]["metadata"]["uid"] for s in (*r30.SERVICES, "redis-cart")},
         "deployment_resource_versions": {s: by_name[s]["metadata"]["resourceVersion"] for s in r30.SERVICES},
         "template_fingerprint": r30.e24.fingerprint({"deployments": by_name},
                    list(r30.SERVICES) + ["redis-cart"]), "node_occupancy": occupancy,
         "unknown_resource_requests": missing, "resource_admission": "BLOCKED" if missing else "NOT_YET_PROVED",
         "readiness_timeout_seconds": 300, "completion_grace_seconds": 180,
         "origin_receipt_timeout_seconds": 60,
         "poll_seconds": 5,
         "safety": {"max_error_fraction": .05, "max_p95_ms": 5000,
                    "max_scheduler_lag_ms": 100, "max_concurrency": 400,
                    "max_progress_age_seconds": 15, "max_metric_age_seconds": 30,
                    "progress_start_grace_seconds": 60},
         "workload_argv": ["python3", "/home/ubuntu/load-testing/r30-q-v1/r30_remote_runner.py"],
         "workload_host": "http://192.168.120.242:32058",
         "workload_source_sha256": {"remote_source_manifest_sha256":
               r30.e24.filehash(Path(__file__).parent / "remote_bundle" / "r30-q-v1" / "source_manifest.json")
               if (Path(__file__).parent / "remote_bundle" / "r30-q-v1" / "source_manifest.json").exists() else None},
         "native_abort_rules": {"window_sec": 30, "min_requests": 100,
                                "max_http_error_fraction": .05, "max_client_p95_ms": 5000,
                                "min_lag_samples": 20, "max_scheduling_p99_ms": 100,
                                "max_dropped": 0, "min_loadgen_available_mib": 512,
                                "max_sampler_gap_sec": 15},
         "required_metrics": ["cpu_seconds_raw", "throttled_periods_raw",
                              "total_periods_raw", "requests", "pod_ready",
                              "desired", "ready", "available", "http_counter", "latency_bucket"],
         "deferred_traffic_metrics": ["http_counter", "latency_bucket"],
         "metric_warmup_seconds": 60, "lock_path": "/tmp/r30-q-execution.lock",
         "prometheus": "http://192.168.120.137:9090", "freshness_poll_seconds": 10,
         "q_node_safety": {"max_cpu_usage_fraction": .70,
                           "max_memory_usage_fraction": .80,
                           "max_node_metric_age_seconds": 30},
         "pod_budget": None, "max_replicas": None,
         "clock_error_bound_seconds": 2, "washout_seconds": None,
         "arms": arms,
         "progression": "Q only; no automatic I or V", "owner_approval": None}
    (out / "Q_HOLD_ONLY_DRAFT.json").write_text(json.dumps(q, indent=2, allow_nan=False), encoding="utf-8")
    future = {"schema": "r30-future-registration-v1", "status": "NOT_REGISTERED",
              "I": {"prerequisite": "Q evidence and separate owner approval",
                    "arm_fields": ["full_baseline", "trace_hash", "event_hash", "block_id", "service",
                                   "action:HOLD|UP|DOWN", "target_replicas", "order", "washout",
                                   "admission", "clock", "safety"],
                    "coverage": list(r30.SERVICES), "factorial": "only if Q/I evidence supports complementarity"},
              "V": {"prerequisite": "frozen fitted candidate and separate owner approval",
                    "held_out_by": ["trace_hash", "realization", "run_block"],
                    "no_model_selection_on_V": True}}
    (out / "I_V_REGISTRATION_SCHEMA.json").write_text(json.dumps(future, indent=2), encoding="utf-8")
    print(json.dumps({"Q_arms": len(arms), "baseline": baseline, "fixed": fixed,
                      "unknown_requests": len(missing), "status": q["status"]}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--preflight", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    build(a.preflight, a.out)
