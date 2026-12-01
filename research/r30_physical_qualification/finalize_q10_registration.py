"""Register the second candidate only after a clean measured first Q arm."""
import json
from pathlib import Path
from integrated_pipeline import validate, e24

here = Path(__file__).parent
first = here / "q_execution/q05_attempt_1/result.json"
if not first.is_file(): raise RuntimeError("Q0.5 result absent")
result = json.loads(first.read_text())
if result.get("status") != "MEASURED" or result.get("quality_pass") is not True or result.get("cleanup_errors"):
    raise RuntimeError("Q0.5 not clean; Q1.0 may not be registered")
draft = json.loads((here / "registration/Q_HOLD_ONLY_DRAFT.json").read_text())
manifest = json.loads((here / "registration/Q05_REGISTERED.json").read_text())
arm = draft["arms"][1]
arm["previous_q1_result_path"] = "/mnt/d/School/HK7/thesis-gnn-rl-autoscaling/research/r30_physical_qualification/q_execution/q05_attempt_1/result.json"
arm["previous_q1_result_sha256"] = e24.filehash(first)
manifest["arms"] = [arm]
manifest["max_budget_runs"] = 2
manifest["owner_approval"] = None
validate(manifest, arm)
path = here / "registration/Q10_REGISTERED.json"
path.write_text(json.dumps(manifest, indent=2, allow_nan=False))
print(json.dumps({"path": str(path), "manifest_file_sha256": e24.filehash(path),
                  "canonical_digest": e24.digest(manifest), "arm_id": arm["arm_id"],
                  "q05_result_sha256": arm["previous_q1_result_sha256"]}))
