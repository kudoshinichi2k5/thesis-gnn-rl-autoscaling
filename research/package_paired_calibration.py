#!/usr/bin/env python3
"""Package a guarded Kaggle calibration handoff; no model fitting."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def build(output: Path, dataset: Path) -> dict:
    sources = {
        "paired_trace_calibration.py": ROOT / "research" / "paired_trace_calibration.py",
        "action_evidence.json": dataset / "action_evidence.json",
        "v5_action_alignment.json": dataset / "v5_action_alignment.json",
        "provenance.json": dataset / "provenance.json",
    }
    files = {name: path.read_bytes() for name, path in sources.items()}
    provenance = json.loads(files["provenance.json"])
    for name in ("action_evidence.json", "v5_action_alignment.json"):
        if hashlib.sha256(files[name]).hexdigest() != provenance["output_sha256"][name]:
            raise ValueError(f"dataset evidence hash mismatch: {name}")
    manifest = {
        "schema": "paired-trace-kaggle-input-v1",
        "files_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "existing_evidence_role": "diagnostic only; not calibration or independent validation",
        "required_additional_input": "thesis_calibration_pairs.jsonl",
        "missing_input_behavior": "write blocked status, do not fit",
        "accelerator": "CPU",
        "dependencies": "Python standard library",
        "autonomous_training_eligible": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("package_manifest.json", json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.dataset), indent=2))
