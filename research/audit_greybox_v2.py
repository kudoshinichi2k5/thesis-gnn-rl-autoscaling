#!/usr/bin/env python3
"""Audit feature design and independent units without fitting a model."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "modeling-common"))
from calibrate_greybox_kaggle import example
from calibrate_greybox_v2 import audit


def build(data: Path, manifest: Path, output: Path):
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta["sealed_test_accessed"] is not False or hashlib.sha256(data.read_bytes()).hexdigest() != meta["aligned_sha256"]:
        raise ValueError("invalid input hash or sealed TEST policy")
    rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line]
    items = [item for row in rows if row["fit_eligible"] and row["split"] == "train"
             and row["role"] == "study" and (item := example(row)) is not None]
    report = {"schema": "greybox-action-audit-v2", "eligible_windows": len(items),
              "input_sha256": meta["aligned_sha256"], "model_fitting_performed": False,
              "actions_and_targets": audit(items)}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.data, args.manifest, args.output), indent=2))
