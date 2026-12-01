"""Freeze one reviewable Q0.5 registration; never creates authorization."""
import json
from pathlib import Path
from integrated_pipeline import validate, e24

here = Path(__file__).parent
draft = json.loads((here / "registration/Q_HOLD_ONLY_DRAFT.json").read_text())
probe = json.loads((here / "current_preflight/remote_trace_verification.json").read_text())
gate = json.loads((here / "current_preflight/remote_backend_readonly.json").read_text())
if gate.get("q_snapshot_and_node_usage_gate") != "PASS_AT_CAPTURE":
    raise RuntimeError("Q snapshot gate did not pass")
if not all(row["exit_code"] == 0 and "TRACE_PASS" in row["stdout"] for row in probe):
    raise RuntimeError("remote trace gate did not pass")
draft["status"] = "REGISTERED"
draft["campaign_id"] = "R30-Q-20261130-220100-v1"
draft["max_budget_runs"] = 1
draft["arms"] = [draft["arms"][0]]
draft["owner_approval"] = None
validate(draft, draft["arms"][0])
path = here / "registration/Q05_REGISTERED.json"
path.write_text(json.dumps(draft, indent=2, allow_nan=False), encoding="utf-8")
print(json.dumps({"path": str(path), "manifest_sha256": e24.filehash(path),
                  "canonical_manifest_digest": e24.digest(draft), "arm_id": draft["arms"][0]["arm_id"]}))
