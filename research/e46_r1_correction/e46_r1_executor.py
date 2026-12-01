"""E46-R1 bounded timed-action adapter.

Offline by default.  The backend interface mirrors the E24 safety contract:
snapshot/launch/action/ready/rollback/receipt.  No Kubernetes client is
imported here; a production backend is injected only after the read-only gates.
"""
from __future__ import annotations
import argparse, hashlib, json, time
from pathlib import Path
from pilot_accounting import account

class GateError(RuntimeError): pass

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()

def validate_manifest(m):
    required = {"schema", "arms", "baseline", "anchor_seconds", "duration_seconds", "drain_seconds", "service"}
    missing = required - set(m)
    if missing: raise GateError("manifest_missing:" + ",".join(sorted(missing)))
    if m["schema"] != "e46-r1-timed-pilot-v1": raise GateError("manifest_schema")
    if len(m["arms"]) != 4: raise GateError("exactly_four_arms_required")
    ids = [a.get("arm_id") for a in m["arms"]]
    if len(set(ids)) != 4 or any(not x for x in ids): raise GateError("arm_ids")
    orders = [a.get("order") for a in m["arms"]]
    if orders != [0, 1, 2, 3]: raise GateError("arm_order")
    if [(a.get("block_id"), a.get("action")) for a in m["arms"]] != [("A", "HOLD"), ("A", "SCALE_UP"), ("B", "SCALE_UP"), ("B", "HOLD")]: raise GateError("counterbalance")
    if m["anchor_seconds"] <= 0 or m["anchor_seconds"] >= m["duration_seconds"]: raise GateError("anchor_window")
    if m.get("authorization", {}).get("live_authorization", False): raise GateError("live_authorization_must_be_false")
    if m.get("trace_suitability", {}).get("status") != "PASS_EXISTING_EVIDENCE": raise GateError("trace_suitability")
    for a in m["arms"]:
        if a["action"] == "HOLD" and a["from_replicas"] != a["to_replicas"]: raise GateError("hold_mutation")
        if a["action"] == "SCALE_UP" and a["to_replicas"] <= a["from_replicas"]: raise GateError("up_direction")
    return True

def authorize(m, auth, arm_id):
    if not isinstance(auth, dict) or auth.get("approved") is not True: raise GateError("authorization_required")
    if auth.get("manifest_sha256") != digest(m): raise GateError("authorization_manifest_mismatch")
    if auth.get("permitted_arm_ids") != [arm_id]: raise GateError("arm_not_authorized")
    if auth.get("allow_workload") is not True or auth.get("allow_rollback") is not True: raise GateError("authorization_scope")
    if auth.get("order") != next(a["order"] for a in m["arms"] if a["arm_id"] == arm_id): raise GateError("arm_order_unauthorized")

class TimedPilot:
    def __init__(self, manifest, backend, auth, clock=time.monotonic):
        validate_manifest(manifest); self.m=manifest; self.b=backend; self.auth=auth; self.clock=clock
    def run(self, arm_id):
        arm=next((a for a in self.m["arms"] if a["arm_id"]==arm_id), None)
        if arm is None: raise GateError("unknown_arm")
        authorize(self.m, self.auth, arm_id)
        baseline=self.b.snapshot()
        if baseline.get("replicas") != self.m["baseline"]: raise GateError("baseline_not_restored")
        self.b.launch(self.m["trace_file_sha256"], self.m["duration_seconds"])
        started=self.clock(); action_receipt=None
        # The scheduler owns the workload clock: action is never before launch.
        while self.clock()-started < self.m["duration_seconds"]:
            elapsed=self.clock()-started
            if elapsed >= self.m["anchor_seconds"] and action_receipt is None:
                if arm["action"] == "HOLD": action_receipt=self.b.hold()
                else: action_receipt=self.b.scale(self.m["service"], arm["to_replicas"])
                if not action_receipt.get("ack"): raise GateError("action_ack_failed")
                if arm["action"] != "HOLD":
                    deadline=self.clock()+self.m["readiness_timeout_seconds"]
                    while not self.b.ready(self.m["service"], arm["to_replicas"], self.m["readiness_timeout_seconds"]):
                        if self.clock() >= deadline: raise GateError("readiness_timeout")
                        self.b.tick()
            if self.b.aborted(): raise GateError("workload_aborted")
            self.b.tick()
        raw=self.b.receipt()
        result=account(raw["operations"], raw["start_epoch"])
        try: self.b.rollback(self.m["baseline"])
        except Exception as e: raise GateError("rollback_failure:"+str(e))
        return {"arm_id":arm_id,"action_receipt":action_receipt,"accounting":result,"rollback":"PASS"}

def main():
    p=argparse.ArgumentParser(); p.add_argument("--manifest",required=True); p.add_argument("--out",required=True); p.add_argument("--preflight",action="store_true"); p.add_argument("--execute",action="store_true"); p.add_argument("--arm-id"); p.add_argument("--authorization")
    a=p.parse_args(); m=json.loads(Path(a.manifest).read_text(encoding="utf-8")); validate_manifest(m)
    if a.preflight and a.execute: p.error("choose one mode")
    if a.execute: raise SystemExit("live backend is intentionally not enabled in E46-R1 readiness")
    Path(a.out).mkdir(parents=True,exist_ok=True)
    print(json.dumps({"status":"OFFLINE_PREFLIGHT_SCHEMA_PASS","manifest_sha256":digest(m),"arms":len(m["arms"]),"live_calls":0}))
if __name__ == "__main__": main()
