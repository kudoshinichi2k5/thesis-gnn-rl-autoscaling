"""Freeze one separately authorized retry after the first Q0.5 abort."""
import json
from pathlib import Path
from integrated_pipeline import validate, e24

here = Path(__file__).parent
prior = here / "q_execution/q05_attempt_1/result.json"
result = json.loads(prior.read_text())
if result.get("status") != "FAILED" or "476650u" not in result.get("primary_error", ""):
    raise RuntimeError("prior failure does not match audited CPU unit parser defect")
if result.get("cleanup_errors"):
    raise RuntimeError("prior cleanup not clean")
manifest = json.loads((here / "registration/Q05_REGISTERED.json").read_text())
manifest["campaign_id"] = "R30-Q-20261130-220100-retry1"
manifest["arms"][0]["arm_id"] = "Q-NHPP-220100-0.5-HOLD-RETRY1"
manifest["prior_failed_result_sha256"] = e24.filehash(prior)
manifest["prior_exposure_seconds"] = 715.7
validate(manifest, manifest["arms"][0])
path = here / "registration/Q05_RETRY1_REGISTERED.json"
path.write_text(json.dumps(manifest, indent=2, allow_nan=False))
print(json.dumps({"path": str(path), "manifest_file_sha256": e24.filehash(path),
                  "canonical_digest": e24.digest(manifest), "arm_id": manifest["arms"][0]["arm_id"],
                  "prior_failed_result_sha256": manifest["prior_failed_result_sha256"]}))
