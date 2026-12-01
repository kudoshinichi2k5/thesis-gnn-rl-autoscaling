"""Freeze the Q0.25 arm after fresh read-only checks; creates no authorization."""
from __future__ import annotations
import copy
import argparse
import json
from pathlib import Path
from integrated_pipeline import validate, e24, controller_source_path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--preflight", type=Path, required=True)
options = parser.parse_args()
pre = options.preflight
proposal = json.loads((HERE / "final_review/Q025_PROPOSED_REGISTRATION.json").read_text())
fresh = json.loads((pre / "registration_generated/Q_HOLD_ONLY_DRAFT.json").read_text())
gate = json.loads((pre / "remote_backend_readonly.json").read_text())
clock = json.loads((pre / "clock_probe.json").read_text())
trace_receipt = json.loads((HERE / "final_review/q025_trace_verification.json").read_text())
receipts = json.loads((pre / "receipts.json").read_text())
if proposal["status"] != "PROPOSED_NO_AUTHORIZATION": raise RuntimeError("wrong proposal state")
if any(gate.get(k) != "PASS_AT_CAPTURE" for k in (
    "q_snapshot_and_node_usage_gate", "remote_source_gate", "loadgen_idle_gate",
    "prelaunch_telemetry_gate")):
    raise RuntimeError("fresh Q gate failed")
if any(v.get("exit_code") != 0 for v in receipts.values() if isinstance(v, dict) and "exit_code" in v):
    raise RuntimeError("fresh snapshot command failed")
if not clock or any("error" in x or max(abs(x["offset_lower_seconds"]),
                                       abs(x["offset_upper_seconds"])) >= proposal["clock_error_bound_seconds"]
                    for x in clock):
    raise RuntimeError("fresh clock bound failed")
if trace_receipt["staged_runner_verify_trace"] != "TRACE_PASS": raise RuntimeError("trace not verified")
for key in ("baseline", "fixed_replicas", "services", "safety", "native_abort_rules",
            "q_node_safety", "remote_source_manifest_sha256", "workload_host"):
    if proposal[key] != fresh[key]: raise RuntimeError("protected field changed: " + key)
if proposal["template_fingerprint"] != fresh["template_fingerprint"]:
    raise RuntimeError("template drift since proposal")
if proposal["deployment_uids"] != fresh["deployment_uids"]:
    raise RuntimeError("deployment UID drift since proposal")
manifest = copy.deepcopy(proposal)
for key in ("cluster_ssh_host", "cluster_ssh_ip", "node_app_ip", "context", "server",
            "namespace", "namespace_uid", "deployment_uids", "deployment_resource_versions",
            "template_fingerprint", "node_occupancy", "unknown_resource_requests", "resource_admission"):
    manifest[key] = fresh[key]
manifest["status"] = "REGISTERED"
manifest["campaign_id"] = "R30-Q025-220100-ONE-v1"
manifest["arms"][0]["arm_id"] = "Q-NHPP-220100-0.25-HOLD-ONE"
manifest["researcher_decision"] = "SCIENTIFIC_GO_USER"
manifest["permission_to_execute"] = False
manifest["owner_approval"] = None
manifest["fresh_preflight_receipts_sha256"] = e24.filehash(pre / "receipts.json")
manifest["fresh_readonly_gate_sha256"] = e24.filehash(pre / "remote_backend_readonly.json")
manifest["fresh_clock_probe_sha256"] = e24.filehash(pre / "clock_probe.json")
manifest["controller_source_sha256"] = {relative: e24.filehash(controller_source_path(relative))
    for relative in (
        "research/r30_physical_qualification/integrated_pipeline.py",
        "research/r30_physical_qualification/r30_remote_backend.py",
        "research/r30_physical_qualification/telemetry_native.py",
        "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py",
        "E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py",
        "load-testing/d3_e2e_contract.py")}
validate(manifest, manifest["arms"][0])
path = HERE / "registration/Q025_REGISTERED.json"
path.write_text(json.dumps(manifest, indent=2, allow_nan=False))
print(json.dumps({"path": str(path), "file_sha256": e24.filehash(path),
                  "canonical_digest": e24.digest(manifest), "arm_id": manifest["arms"][0]["arm_id"],
                  "planned_sessions": manifest["arms"][0]["planned_session_events"],
                  "duration_seconds": manifest["arms"][0]["duration_seconds"],
                  "drain_seconds": manifest["arms"][0]["drain_seconds"],
                  "safety_unchanged": True, "live_calls": 0}))
