#!/usr/bin/env python3
"""Extend the successful D1 TRAIN v3 package with replay inputs; no data refit."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research" / "kaggle_packages" / "d1_train_only_v3.zip"
OUTPUT = ROOT / "research" / "kaggle_packages" / "d1_train_only_v4_replay.zip"

ADDITIONS = (
    "modeling-common/request_queue_simulator.py",
    "modeling-common/boutique_request_paths.py",
    "modeling-common/session_workload.py",
    "modeling-common/control_oriented_simulator.py",
    "modeling-common/request_queue_gym.py",
    "modeling-common/calibration_pipeline.py",
    "modeling-common/factual_replay_validation.py",
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> dict:
    if OUTPUT.exists():
        raise FileExistsError(f"refusing to overwrite versioned package: {OUTPUT}")
    payload = {}
    with zipfile.ZipFile(SOURCE) as source:
        for item in source.infolist():
            if item.is_dir():
                continue
            payload[item.filename] = source.read(item.filename)
        old_manifest = json.loads(payload["package_manifest.json"])
    if old_manifest.get("schema") != "kaggle-d1-train-only-package-v3":
        raise ValueError("unexpected source package schema")
    for name in ADDITIONS:
        payload[name] = (ROOT / name).read_bytes()
    manifest = json.loads(json.dumps(old_manifest))
    manifest["schema"] = "kaggle-d1-train-only-package-v4-replay"
    manifest["base_v3_sha256"] = sha(SOURCE.read_bytes())
    manifest["files_sha256"] = {name: sha(data) for name, data in payload.items()}
    manifest["replay_modules"] = list(ADDITIONS)
    manifest["dataset_policy"]["live_cluster_access"] = False
    manifest["dataset_policy"]["sealed_test_payloads_included"] = False
    manifest["dataset_policy"]["ppo_training_payloads_included"] = False
    manifest["files_sha256"] = {
        name: sha(data) for name, data in payload.items()
        if name != "package_manifest.json"
    }
    payload["package_manifest.json"] = json.dumps(manifest, indent=2).encode("utf-8")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUTPUT, "x", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(payload):
            archive.writestr(name, payload[name])
    return {
        "input_zip": str(OUTPUT),
        "sha256": sha(OUTPUT.read_bytes()),
        "module_count": len(ADDITIONS),
    }


def append_replay_cells(package_digest: str) -> None:
    notebook_path = ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    setup = r'''# Factual replay validation - existing request-stage simulator only
import sys
from pathlib import Path

DATASET_ROOT = Path("/kaggle/input/thesis-kienle")
if not DATASET_ROOT.is_dir():
    raise FileNotFoundError("Kaggle dataset thesis-kienle is not mounted")

module_names = sorted([
    "request_queue_simulator.py",
    "boutique_request_paths.py",
    "session_workload.py",
    "control_oriented_simulator.py",
    "request_queue_gym.py",
    "factual_replay_validation.py",
])
module_roots = {
    path.parent.resolve()
    for name in module_names
    for path in DATASET_ROOT.rglob(name)
}
if not module_roots:
    raise FileNotFoundError("packaged replay modules are missing")

candidate_hashes = {}
for root in module_roots:
    import hashlib
    candidate_hashes[root] = {}
    for name in module_names:
        path = root / name
        if not path.is_file():
            raise FileNotFoundError(f"complete v4 module package missing {name}")
        candidate_hashes[root][name] = hashlib.sha256(path.read_bytes()).hexdigest()
fingerprints = {
    json.dumps(hashes, sort_keys=True, separators=(",", ":"))
    for hashes in candidate_hashes.values()
}
if len(fingerprints) != 1:
    raise ValueError("multiple conflicting packaged simulator versions detected")
MODULE_ROOT = next(iter(module_roots))
sys.path.insert(0, str(MODULE_ROOT))

from factual_replay_validation import (
    resolve_duplicate_campaigns,
    resolve_verified_module_root,
    run_replay_validation,
)
MODULE_ROOT = resolve_verified_module_root(DATASET_ROOT)
sys.path.insert(0, str(MODULE_ROOT))
CAMPAIGN_ROOT = resolve_duplicate_campaigns(DATASET_ROOT)
print("Replay campaign:", CAMPAIGN_ROOT)
print("Replay modules:", MODULE_ROOT)
print("Replay input package SHA-256:", package_digest)
'''
    execute = r'''from datetime import datetime, timezone

authorized_ids = report["provenance"].get("D1_TRAIN_ids")
replay = run_replay_validation(
    CAMPAIGN_ROOT,
    report["nominal"],
    authorized_ids=authorized_ids,
)
replay["mode"] = "FACTUAL_REPLAY_VALIDATION"
replay["ppo_training_executed"] = False
replay["sealed_test_accessed"] = False
replay["timestamp_utc"] = datetime.now(timezone.utc).isoformat()

replay_dir = OUTPUT_ROOT / "thesis_calibration_replay_v1"
replay_dir.mkdir(parents=True, exist_ok=True)
(replay_dir / "factual_replay_validation.json").write_text(
    json.dumps(replay, indent=2, allow_nan=False, ensure_ascii=False),
    encoding="utf-8",
)
(replay_dir / "nominal_calibration_parameters.json").write_text(
    json.dumps(report["nominal"], indent=2, allow_nan=False, ensure_ascii=False),
    encoding="utf-8",
)
(replay_dir / "input_provenance.json").write_text(
    json.dumps(report["provenance"], indent=2, allow_nan=False, ensure_ascii=False),
    encoding="utf-8",
)

replay_archive = OUTPUT_ROOT / "thesis_calibration_replay_v1.zip"
with zipfile.ZipFile(replay_archive, "w", zipfile.ZIP_DEFLATED) as z:
    for path in sorted(replay_dir.iterdir()):
        z.write(path, path.name)

status = replay["status"]
print("Scientific replay status:", status)
print("Replay archive:", replay_archive)
print("Replay archive SHA256:", hashlib.sha256(replay_archive.read_bytes()).hexdigest())
'''

    def lines(text: str) -> list[str]:
        return text.splitlines(keepends=True)

    # Replace or append the replay cell pair once; legacy and calibration cells remain intact.
    replay_markers = {"Factual replay validation - existing request-stage simulator only",
                      "Factual replay validation - execute once"}
    notebook["cells"] = [
        cell for cell in notebook["cells"]
        if not any(marker in "".join(cell.get("source", [])) for marker in replay_markers)
    ]
    notebook["cells"].extend([
        {
            "cell_type": "markdown",
            "id": "factual-replay-heading",
            "metadata": {},
            "source": lines("## Factual replay validation - existing request-stage simulator only\n\nThis stage uses the already reproduced nominal calibration and one predeclared sensitivity set. No PPO, sealed TEST or live cluster operations."),
        },
        {
            "cell_type": "code",
            "id": "factual-replay-resolve",
            "metadata": {},
            "execution_count": None,
            "outputs": [],
            "source": lines(setup),
        },
        {
            "cell_type": "code",
            "id": "factual-replay-execute",
            "metadata": {},
            "execution_count": None,
            "outputs": [],
            "source": lines(execute),
        },
    ])
    notebook["metadata"]["factual_replay_handoff_version"] = "v1"
    notebook["metadata"]["factual_replay_package_sha256"] = package_digest
    notebook["metadata"]["ppo_training_allowed"] = False
    notebook_path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    result = build()
    append_replay_cells(result["sha256"])
    print(json.dumps(result, indent=2))
