#!/usr/bin/env python3
"""Package verified development data and code without fitting a model."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build(output: Path) -> dict:
    data = ROOT / "research" / "performance_development_v1"
    dev = ROOT / "research" / "thesis_dynamics_development_v1"
    paths = {
        "d1_aligned_30s.jsonl": data / "d1_aligned_30s.jsonl",
        "data_manifest.json": data / "manifest.json",
        "source_provenance.json": dev / "provenance.json",
        "d2_pilot_windows_enriched.csv": dev / "d2_pilot_windows_enriched.csv",
        "v5_transitions_30s.jsonl": dev / "v5_transitions_30s.jsonl",
        "v5_action_alignment.json": dev / "v5_action_alignment.json",
        "greybox_performance.py": ROOT / "modeling-common" / "greybox_performance.py",
        "calibrate_greybox_kaggle.py": ROOT / "research" / "calibrate_greybox_kaggle.py",
    }
    files = {name: path.read_bytes() for name, path in paths.items()}
    meta = json.loads(files["data_manifest.json"])
    provenance = json.loads(files["source_provenance.json"])
    if hashlib.sha256(files["d1_aligned_30s.jsonl"]).hexdigest() != meta["aligned_sha256"]:
        raise ValueError("aligned D1 hash mismatch")
    if hashlib.sha256(files["source_provenance.json"]).hexdigest() != meta["source_provenance_sha256"]:
        raise ValueError("source provenance hash mismatch")
    for name in ("d2_pilot_windows_enriched.csv", "v5_transitions_30s.jsonl", "v5_action_alignment.json"):
        if hashlib.sha256(files[name]).hexdigest() != provenance["output_sha256"][name]:
            raise ValueError(f"diagnostic data hash mismatch: {name}")
    manifest = {
        "schema": "greybox-kaggle-package-v1",
        "files_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "fit_population": "D1 TRAIN study only",
        "d2_v5_role": "development diagnostic only; not fit or independent validation",
        "sealed_test_accessed": False, "local_fitting_performed": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("package_manifest.json", json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
