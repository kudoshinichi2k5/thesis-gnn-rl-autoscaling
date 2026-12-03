#!/usr/bin/env python3
"""Run a bounded D1 TRAIN+VALID M7.3-A3 replay and B1 evidence audit.

Reads raw D1 data, writes exclusively to a fresh output directory. Never opens
D1 TEST, edits simulator source, fits models or authorizes PPO training.
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

RUN_IDS = {
    "train": "294e916740b8975d3498",
    "validation": "2d98c92cf406e07a4533",
}
REQUIRED = {"meta.json", "arrival_trace.csv", "node_metrics.csv", "service_metrics.csv"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".m73_backups", "site-packages"}


def metadata(path: Path, split: str) -> dict:
    if not path.is_dir():
        raise ValueError(f"{split}: not a directory: {path}")
    missing = [name for name in sorted(REQUIRED) if not (path / name).is_file()]
    if missing:
        raise ValueError(f"{split}: raw D1 files missing in {path}: {missing}")
    m = json.loads((path / "meta.json").read_text(encoding="utf-8-sig"))
    found = m.get("profiling", {}).get("split")
    if found != split:
        raise ValueError(f"{split}: expected split={split!r}, got {found!r}: {path}")
    return m


def autodiscover(repo: Path) -> dict[str, Path]:
    found = {}
    for directory, subdirs, files in os.walk(repo, followlinks=False):
        subdirs[:] = [s for s in subdirs if s not in SKIP_DIRS and not s.startswith(".m73_")]
        if not REQUIRED.issubset(files):
            continue
        p = Path(directory)
        try:
            meta = json.loads((p / "meta.json").read_text(encoding="utf-8-sig"))
            split = meta.get("profiling", {}).get("split")
            if split in RUN_IDS and meta.get("run_id") == RUN_IDS[split]:
                found[split] = p.resolve()
        except (OSError, ValueError, TypeError):
            continue
        if len(found) == 2:
            break
    return found


def run_replay(repo: Path, raw_train: Path, raw_run: Path, split: str,
               seconds: int, output: Path) -> int:
    cmd = [sys.executable, "research/replay_shared_observation_d1.py",
           "--source-dir", "modeling-common", "--train-run", str(raw_train),
           "--replay-run", str(raw_run), "--expected-split", split,
           "--max-seconds", str(seconds), "--source-guided-stage-diagnostic",
           "--out", str(output), "--progress"]
    output.mkdir(parents=True, exist_ok=False)
    logfile = output.parent / f"{split}_replay.log"
    with logfile.open("w", encoding="utf-8") as log:
        print("RUN", split, "->", output, flush=True)
        return subprocess.run(cmd, cwd=repo, stdout=log, stderr=subprocess.STDOUT,
                              check=False).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--train-run", type=Path,
                        help="Raw D1 TRAIN folder (meta.json and CSVs), not replay output")
    parser.add_argument("--valid-run", type=Path,
                        help="Raw D1 VALID folder (meta.json and CSVs), not replay output")
    parser.add_argument("--seconds", type=int, default=300,
                        help="Replay prefix in simulated seconds (default 300)")
    parser.add_argument("--output-parent", type=Path, default=Path("artifacts"),
                        help="Parent for a NEW evidence folder (default artifacts)")
    args = parser.parse_args()
    repo = args.repo.resolve()
    if args.seconds < 40 or args.seconds % 10:
        parser.error("--seconds must be >=40 and a multiple of 10")
    required_scripts = [repo / "research/replay_shared_observation_d1.py",
                        repo / "research/m73_b_train_valid_measurement_diagnostics.py",
                        repo / "research/nominal_d1_train_v10_candidate.json"]
    missing_scripts = [str(p) for p in required_scripts if not p.is_file()]
    if missing_scripts:
        parser.error("Missing source scripts/candidate: " + ", ".join(missing_scripts))
    auto = autodiscover(repo) if not (args.train_run and args.valid_run) else {}
    train = args.train_run.resolve() if args.train_run else auto.get("train")
    valid = args.valid_run.resolve() if args.valid_run else auto.get("validation")
    if not train or not valid:
        print("RAW_D1_RUNS_NOT_FOUND", file=sys.stderr)
        print("The --discover result named OLD REPLAY OUTPUTS, not raw D1 runs.", file=sys.stderr)
        print("Expected TRAIN run_id:", RUN_IDS["train"], file=sys.stderr)
        print("Expected VALID run_id:", RUN_IDS["validation"], file=sys.stderr)
        print("Find raw run folders containing meta.json, arrival_trace.csv, node_metrics.csv, service_metrics.csv.", file=sys.stderr)
        print("Rerun: python3 run_m73_a3b1_replay.py --train-run '<TRAIN_RAW_DIR>' --valid-run '<VALID_RAW_DIR>'", file=sys.stderr)
        return 2
    for split, path in (("train", train), ("validation", valid)):
        meta = metadata(path, split)
        if args.seconds > int(meta.get("duration_sec", 0)):
            parser.error(f"{split}: --seconds {args.seconds} exceeds duration {meta.get('duration_sec')}")
        print(f"RAW {split.upper()}: {path} | run_id={meta.get('run_id')} | duration={meta.get('duration_sec')}", flush=True)

    parent = args.output_parent if args.output_parent.is_absolute() else repo / args.output_parent
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out = parent / ("m73_a3b1_" + stamp)
    out.mkdir(parents=True, exist_ok=False)
    output_train, output_valid = out / "train", out / "valid"
    with ThreadPoolExecutor(max_workers=2) as executor:
        a = executor.submit(run_replay, repo, train, train, "train", args.seconds, output_train)
        b = executor.submit(run_replay, repo, train, valid, "validation", args.seconds, output_valid)
        rc_train = a.result()
        rc_valid = b.result()
    for split, code in (("train", rc_train), ("validation", rc_valid)):
        log = out / f"{split}_replay.log"
        print(f"{split.upper()}_EXIT={code} | LOG: {log}")
        if code:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            print("\n".join(lines[-28:]), file=sys.stderr)
    if rc_train or rc_valid:
        print("REPLAY_FAILED: no B1 audit attempted", file=sys.stderr)
        return 1

    result_path = out / "m73_b_train_valid_report.json"
    cmd = [sys.executable, "research/m73_b_train_valid_measurement_diagnostics.py",
           "--train-dir", str(output_train), "--valid-dir", str(output_valid),
           "--out", str(result_path)]
    subprocess.run(cmd, cwd=repo, check=True)
    report = json.loads(result_path.read_text(encoding="utf-8"))
    print("\n=== RESULT ===")
    for split in ("train", "valid"):
        data = report[split]
        edge_present = sum(v["source_guided_stage_rate_present_bins"] for v in data["edges"].values())
        edge_csv = (output_train if split == 'train' else output_valid) / 'real_edge_telemetry_separate_domain.csv'
        with edge_csv.open(newline='', encoding='utf-8-sig') as f:
            positive_edges = sum(bool(r['declared_stage_starts_DIAGNOSTIC_NOT_JAEGER']) and
                                 float(r['declared_stage_starts_DIAGNOSTIC_NOT_JAEGER']) > 0
                                 for r in csv.DictReader(f))
        print(f"{split.upper()}: node_rows={data['node_bins']} edge_rows={data['edge_bins']} "
              f"diagnostic_nonmissing_bins={edge_present} diagnostic_positive_bins={positive_edges} "
              f"diag_enabled={data['source_guided_diagnostics_enabled']}")
    print("PPO_105D_TRAINING_AUTHORIZED:", report["ppo_105d_training_authorized"])
    print("EVIDENCE_DIRECTORY:", out)
    print("FINAL_REPORT:", result_path)
    print("NOTE: This is descriptive stage-vs-Jaeger evidence, NOT feature parity certification.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print("ERROR:", exc, file=sys.stderr)
        raise SystemExit(1)
