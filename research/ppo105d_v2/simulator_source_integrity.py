"""Fail-closed discovery of the exact v6 simulator source."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


V6_SCHEMA = "kaggle-d1-train-only-package-v6-replay"
V6_SIMULATOR_SHA256 = "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c"


class SimulatorSourceError(RuntimeError):
    pass


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_extracted_v6(root: str | Path, *, expected_sha256: str = V6_SIMULATOR_SHA256) -> dict:
    """Verify one extracted v6 package and return its authoritative module path."""
    base = Path(root).resolve()
    manifest_path = base / "package_manifest.json"
    module_path = base / "modeling-common" / "request_queue_simulator.py"
    if not manifest_path.is_file() or not module_path.is_file():
        raise SimulatorSourceError(f"v6 package is incomplete: {base}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != V6_SCHEMA:
        raise SimulatorSourceError("package schema is not the signed v6 replay schema")
    if manifest.get("dataset_policy", {}).get("sealed_test_payloads_included") is not False:
        raise SimulatorSourceError("v6 package does not explicitly exclude sealed TEST")
    inventory = manifest.get("files_sha256", {})
    expected_member = inventory.get("modeling-common/request_queue_simulator.py")
    actual = sha256_file(module_path)
    if expected_member != actual or actual != expected_sha256:
        raise SimulatorSourceError(
            f"simulator SHA mismatch: manifest={expected_member}, actual={actual}, expected={expected_sha256}"
        )
    return {"package_root": str(base), "module_path": str(module_path),
            "module_sha256": actual, "schema": manifest["schema"],
            "manifest_file_count": len(inventory), "sealed_test_included": False}


def require_one_authoritative_v6(roots: list[str | Path]) -> dict:
    """Reject zero or conflicting extracted packages instead of choosing one."""
    reports = [verify_extracted_v6(root) for root in roots]
    if len(reports) != 1:
        raise SimulatorSourceError(f"expected exactly one authoritative v6 package, found {len(reports)}")
    return reports[0]

