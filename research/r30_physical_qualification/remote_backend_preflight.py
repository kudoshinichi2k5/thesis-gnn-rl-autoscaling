"""Exercise the actual SSH cluster backend without workload or mutations."""
import argparse
import json
import time
from pathlib import Path

from r30_remote_backend import RemoteBackend
from integrated_pipeline import q_validate_snapshot, check_freshness, e24, validate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--draft", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    manifest = json.loads(Path(a.draft).read_text(encoding="utf-8"))
    backend = RemoteBackend(manifest, Path(a.out) / "backend_workloads", {"nonce": "read-only"})
    snapshot = backend.snapshot()
    metrics = backend.node_metrics()
    result = {"context": snapshot["context"], "server": snapshot["server"],
              "namespace": snapshot["namespace"], "namespace_uid": snapshot["namespace_uid"],
              "nodes": [n["metadata"]["name"] for n in snapshot["nodes"]],
              "deployments": {k: v["spec"].get("replicas") for k, v in snapshot["deployments"].items()},
              "hpa_count": len(snapshot["hpas"]), "node_metric_count": len(metrics["items"]),
              "workload_launches": 0, "scale_writes": 0}
    try:
        q_validate_snapshot(snapshot, manifest, backend, time.time())
        result["q_snapshot_and_node_usage_gate"] = "PASS_AT_CAPTURE"
    except Exception as exc:
        import traceback
        result["q_gate_traceback"] = traceback.format_exc()
        result["q_snapshot_and_node_usage_gate"] = "FAIL"
        result["q_gate_reason"] = str(exc)
    try:
        validate(manifest, manifest["arms"][0])
        e24.validate_registered_resource_versions(snapshot, manifest)
        result["registration_and_resource_version_gate"] = "PASS_AT_CAPTURE"
    except Exception as exc:
        result["registration_and_resource_version_gate"] = "FAIL"
        result["registration_reason"] = str(exc)
    try:
        backend.verify_bundle()
        result["remote_source_gate"] = "PASS_AT_CAPTURE"
    except Exception as exc:
        result["remote_source_gate"] = "FAIL"
        result["remote_source_reason"] = str(exc)
    try:
        backend.verify_idle()
        result["loadgen_idle_gate"] = "PASS_AT_CAPTURE"
    except Exception as exc:
        result["loadgen_idle_gate"] = "FAIL"
        result["loadgen_idle_reason"] = str(exc)
    try:
        prelaunch_keys = [k for k in manifest["required_metrics"] if k not in manifest["deferred_traffic_metrics"]]
        check_freshness(manifest, time.time(), snapshot, prelaunch_keys)
        result["prelaunch_telemetry_gate"] = "PASS_AT_CAPTURE"
    except Exception as exc:
        result["prelaunch_telemetry_gate"] = "FAIL"
        result["prelaunch_telemetry_reason"] = str(exc)
    path = Path(a.out) / "remote_backend_readonly.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__": main()
