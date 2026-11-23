#!/usr/bin/env python3
"""Build a self-contained, versioned Kaggle input package without fitting."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build(output: Path):
    sources = {
        "d1_aligned_30s_v2.jsonl": "research/performance_development_v2/d1_aligned_30s_v2.jsonl",
        "data_manifest.json": "research/performance_development_v2/manifest.json",
        "action_audit.json": "research/performance_development_v2/action_audit.json",
        "d2_raw_cohorts.json": "research/performance_development_v2/d2_raw_cohorts.json",
        "source_provenance.json": "research/thesis_dynamics_development_v1/provenance.json",
        "d2_pilot_windows_enriched.csv": "research/thesis_dynamics_development_v1/d2_pilot_windows_enriched.csv",
        "v5_transitions_30s.jsonl": "research/thesis_dynamics_development_v1/v5_transitions_30s.jsonl",
        "v5_action_alignment.json": "research/thesis_dynamics_development_v1/v5_action_alignment.json",
        "greybox_performance.py": "modeling-common/greybox_performance.py",
        "calibrate_greybox_kaggle.py": "research/calibrate_greybox_kaggle.py",
        "calibrate_greybox_v2.py": "research/calibrate_greybox_v2.py",
    }
    files = {name: (ROOT / source).read_bytes() for name, source in sources.items()}
    meta = json.loads(files["data_manifest.json"])
    provenance = json.loads(files["source_provenance.json"])
    if hashlib.sha256(files["d1_aligned_30s_v2.jsonl"]).hexdigest() != meta["aligned_sha256"]:
        raise ValueError("aligned D1 hash mismatch")
    if json.loads(files["action_audit.json"])["input_sha256"] != meta["aligned_sha256"]:
        raise ValueError("action audit refers to a different dataset")
    for name in ("d2_pilot_windows_enriched.csv", "v5_transitions_30s.jsonl", "v5_action_alignment.json"):
        if hashlib.sha256(files[name]).hexdigest() != provenance["output_sha256"][name]:
            raise ValueError(f"diagnostic hash mismatch: {name}")
    if json.loads(files["d2_raw_cohorts.json"])["panel_sha256"] != provenance["output_sha256"]["d2_pilot_windows_enriched.csv"]:
        raise ValueError("D2 raw diagnostic refers to a different panel")
    manifest = {
        "schema": "greybox-kaggle-package-v2",
        "files_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "repository_sources": sources, "python": ">=3.10", "dependency": "numpy",
        "fit_population": "D1 TRAIN study only", "sealed_test_accessed": False,
        "d2_v5_role": "diagnostic only", "local_fitting_performed": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("greybox_package_manifest_v2.json", json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
