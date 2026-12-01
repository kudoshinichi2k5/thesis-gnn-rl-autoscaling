"""Prepare one lower native NHPP candidate; no workload, source staging or auth."""
import hashlib
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
REPO = R30.parents[1]
sys.path.insert(0, str(R30 / "remote_bundle/r30-q-v1"))
import d3_locust_adapter as adapter
sys.path.insert(0, str(R30))
from readonly_preflight import run_ssh
from integrated_pipeline import e24

trace = adapter.build_trace_from_registration("nhpp", 220100, 900, .25)
path = HERE / "nhpp-220100-0.25-local.json"
path.write_text(json.dumps(trace, sort_keys=True, separators=(",", ":")))
event_hash = adapter.planned_event_hash(trace)
event_count = len(trace["events"])
native_session_work = sum(int(event["size"]) for event in trace["events"])
code = ('import sys,json;sys.path.insert(0,"/home/ubuntu/load-testing/r30-q-v1");'
        'import d3_locust_adapter as d;'
        't=d.build_trace_from_registration("nhpp",220100,900,0.25);'
        'print(json.dumps({"trace_identity":d.am.trace_identity(t),'
        '"event_hash":d.planned_event_hash(t),"event_count":len(t["events"]),'
        '"session_work":sum(int(e["size"]) for e in t["events"])}))')
remote = run_ssh("192.168.120.235", ["python3", "-c", "'" + code + "'"])
if remote["exit_code"]: raise RuntimeError("remote native generation failed: " + remote["stderr"][-300:])
observed = json.loads(remote["stdout"])
if (observed["event_hash"], observed["event_count"], observed["session_work"]) != (
    event_hash, event_count, native_session_work):
    raise RuntimeError("local and staged native event sequence differs")
check = run_ssh("192.168.120.235", ["python3", "/home/ubuntu/load-testing/r30-q-v1/r30_remote_runner.py",
               "verify-trace", "--family", "nhpp", "--seed", "220100", "--duration", "900",
               "--multiplier", "0.25", "--trace-identity", observed["trace_identity"],
               "--event-hash", event_hash, "--event-count", str(event_count)])
if check["exit_code"] or "TRACE_PASS" not in check["stdout"]:
    raise RuntimeError("staged runner trace verification failed")
original = json.loads((R30 / "registration/Q05_REGISTERED.json").read_text())
base = copy.deepcopy(original)
arm = dict(base["arms"][0])
arm.update(arm_id="Q-NHPP-220100-0.25-HOLD-PROPOSED", order=0,
           trace_path=path.relative_to(REPO).as_posix(), trace_hash=e24.filehash(path),
           event_hash=event_hash, trace_identity=observed["trace_identity"],
           frozen_trace_identity=adapter.am.trace_identity(trace),
           load_level=.25, planned_session_events=event_count,
           expected_operation_starts=None,
           expected_native_session_work=native_session_work,
           regime_label="lower_load_candidate_unqualified")
base.update(status="PROPOSED_NO_AUTHORIZATION", campaign_id="R30-Q-LOWER-220100-PROPOSAL-v1",
            max_budget_runs=1, arms=[arm], owner_approval=None,
            permission_to_execute=False,
            researcher_decision="PENDING",
            operational_rationale="half the attempted 0.5 session intensity; current worker-2 placement and 70% CPU guard remain; no safe-envelope proof")
for key in ("safety", "native_abort_rules", "q_node_safety", "baseline", "fixed_replicas",
            "template_fingerprint", "deployment_uids", "remote_source_manifest_sha256"):
    if base[key] != original[key]: raise RuntimeError("changed protected registration field " + key)
registration = HERE / "Q025_PROPOSED_REGISTRATION.json"
registration.write_text(json.dumps(base, indent=2, allow_nan=False))
receipt = {"local_trace_sha256": e24.filehash(path),
           "local_trace_identity": adapter.am.trace_identity(trace),
           "remote_trace_identity": observed["trace_identity"],
           "event_hash": event_hash, "event_count": event_count,
           "native_session_work": native_session_work,
           "registration_sha256": e24.filehash(registration),
           "registration_canonical_digest": e24.digest(base),
           "source_manifest_sha256": base["remote_source_manifest_sha256"],
           "protected_registration_fields_unchanged": True,
           "remote_generation": "read_only", "staged_runner_verify_trace": "TRACE_PASS",
           "workload_launches": 0,
           "cluster_mutations": 0}
(HERE / "q025_trace_verification.json").write_text(json.dumps(receipt, indent=2))
print(json.dumps(receipt))
