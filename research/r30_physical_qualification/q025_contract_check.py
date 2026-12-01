"""Offline final-manifest and arrival-horizon proof; no live calls."""
import json
from pathlib import Path
from integrated_pipeline import validate, e24

here = Path(__file__).parent
m = json.loads((here / "registration/Q025_REGISTERED.json").read_text())
p = json.loads((here / "final_review/Q025_PROPOSED_REGISTRATION.json").read_text())
a = m["arms"][0]
trace = json.loads((here / "final_review/nhpp-220100-0.25-local.json").read_text())
validate(m, a)
for key in ("baseline", "fixed_replicas", "services", "safety", "native_abort_rules",
            "q_node_safety", "remote_source_manifest_sha256", "workload_host",
            "completion_grace_seconds", "workload_argv"):
    if m[key] != p[key]: raise RuntimeError("protected field changed: " + key)
for key in ("duration_seconds", "drain_seconds", "seed", "load_level", "event_hash",
            "trace_hash", "trace_identity", "planned_session_events", "action", "target_replicas"):
    if a[key] != p["arms"][0][key]: raise RuntimeError("arm field changed: " + key)
if a["action"] != "HOLD" or len(m["arms"]) != 1 or m["max_budget_runs"] != 1:
    raise RuntimeError("non-HOLD or nonfinite campaign")
maximum = max(float(event["t"]) for event in trace["events"])
if not maximum < a["duration_seconds"]: raise RuntimeError("planned arrival after workload stop")
if a["duration_seconds"] != 900 or a["drain_seconds"] != 120:
    raise RuntimeError("duration/drain changed")
receipt = {"manifest_file_sha256": e24.filehash(here / "registration/Q025_REGISTERED.json"),
           "canonical_digest": e24.digest(m), "arm": a["arm_id"],
           "max_planned_arrival_offset_seconds": maximum,
           "arrival_horizon_seconds": a["duration_seconds"],
           "locust_runtime_seconds": a["duration_seconds"] + a["drain_seconds"],
           "controller_completion_grace_seconds": m["completion_grace_seconds"],
           "completion_grace_passed_to_driver": False,
           "safety_baseline_and_source_unchanged": True,
           "workload_launches": 0}
out = here / "q025_preflight_dec1/arrival_horizon_contract.json"
out.write_text(json.dumps(receipt, indent=2))
print(json.dumps(receipt))
