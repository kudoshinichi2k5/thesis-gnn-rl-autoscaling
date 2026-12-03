#!/usr/bin/env python3
"""Create a hash-bound Kaggle package containing D1 TRAIN data only."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
EVIDENCE_ROOT = ROOT / "research" / "transition_inflight_evidence"
DEFAULT_PANEL = ROOT / "research" / "fixed_step_d1_train_v3"
DEFAULT_OUTPUT = ROOT / "research" / "kaggle_packages" / "d1_train_only_v3.zip"
RAW_FILES = (
    "meta.json",
    "driver_report.json",
    "capacity_events.jsonl",
    "arrival_trace.csv",
    "designed_rate.csv",
    "node_metrics.csv",
    "cpu_counter_10s.csv",
    "service_metrics.csv",
    "edge_metrics.csv",
    "locust_stats_history.csv",
    "collect_report.json",
    "client_requests.csv",
    "sessions.csv",
    "in_flight.csv",
    "client_windows_30s.csv",
    "node_windows_30s.csv",
    "service_windows_30s.csv",
)
SOURCE_FILES = (
    "modeling-common/forecast_data.py",
    "modeling-common/forecast_torch.py",
    "modeling-common/gatgru_inference.py",
    "modeling-common/gatgru_inference_projection.py",
    "modeling-common/gatgru_measurement_adapter.py",
    "configs/gatgru/graph_metadata.json",
    "artifacts/gatgru/v05_selected_features_final/gatgru_selected_model_seed_4.pt",
    "research/verify_gatgru_d1_train_inference.py",
    "research/p2/twin_candidate_v11_10.json",
    "research/evaluate_gatgru_d1_train_forecasts.py",
    "research/train_gatgru_d1_candidates.py",
    "research/run_kaggle_final_gatgru.py",
    "research/kaggle_fixed_dynamics.py",
)
GROUPED_CV_FILES = (
    "training_report.json",
    "forecast_metrics.csv",
    "burst_metrics.csv",
    "burst_lead_time.csv",
    "predictions.npz",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_filtered_csv(source: Path, destination: Path, run_ids: set[str]) -> int:
    with source.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        if not fields or "run_id" not in fields:
            raise ValueError(f"{source} has no run_id column")
        selected = [
            row for row in reader
            if row.get("source") == "D1"
            and row.get("split", "").lower() == "train"
            and row.get("run_id") in run_ids
        ]
    if not selected:
        raise ValueError(f"no D1 TRAIN rows found in {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(selected)
    return len(selected)


def _copy_file(relative: str, stage: Path, file_hashes: dict[str, str]) -> None:
    source = ROOT / Path(relative)
    if not source.is_file():
        raise FileNotFoundError(source)
    destination = stage / Path(relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    file_hashes[relative.replace("\\", "/")] = _sha256(destination)


def _make_stage(stage: Path, panel_dir: Path) -> dict:
    campaign_manifest_path = CAMPAIGN_ROOT / "campaign_order.json"
    manifest = json.loads(campaign_manifest_path.read_text(encoding="utf-8"))
    executions = [
        row for row in manifest.get("executions", [])
        if row.get("split") == "train" and row.get("role") == "study"
    ]
    run_ids = {row.get("cell_id") for row in executions}
    if len(executions) != 11 or len(run_ids) != 11 or None in run_ids:
        raise ValueError("package requires exactly 11 unique D1 TRAIN study runs")
    minimal_manifest = {
        "schema": manifest.get("schema", "d1-train-only-package-v1"),
        "executions": executions,
    }
    manifest_destination = (
        stage / "dataset" / CAMPAIGN_ROOT.name / "campaign_order.json"
    )
    manifest_destination.parent.mkdir(parents=True, exist_ok=True)
    manifest_destination.write_text(
        json.dumps(minimal_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    file_hashes = {
        str(manifest_destination.relative_to(stage)).replace("\\", "/"):
            _sha256(manifest_destination)
    }
    required_raw = []
    for execution in executions:
        run_id = execution["cell_id"]
        source_dir = CAMPAIGN_ROOT / run_id
        meta = json.loads((source_dir / "meta.json").read_text(encoding="utf-8"))
        if (
            meta.get("run_id") != run_id
            or meta.get("profiling", {}).get("split") != "train"
            or meta.get("profiling", {}).get("role") != "study"
            or meta.get("scenario") != execution.get("scenario")
        ):
            raise PermissionError(f"raw input identity/split mismatch for {run_id}")
        for name in RAW_FILES:
            source = source_dir / name
            if not source.is_file():
                raise FileNotFoundError(source)
            destination = (
                stage / "dataset" / CAMPAIGN_ROOT.name / run_id / name
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            relative = str(destination.relative_to(stage)).replace("\\", "/")
            file_hashes[relative] = _sha256(destination)
            required_raw.append(relative)

    for relative in SOURCE_FILES:
        _copy_file(relative, stage, file_hashes)
    grouped = ROOT / "research" / "gatgru_d1_candidate_training_v1" / "grouped_5fold"
    for name in GROUPED_CV_FILES:
        source = grouped / name
        if not source.is_file():
            raise FileNotFoundError(source)
        destination = stage / "research" / "gatgru_d1_candidate_training_v1" / "grouped_5fold" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        file_hashes[str(destination.relative_to(stage)).replace("\\", "/")] = _sha256(destination)
    histories = []
    for fold in range(5):
        fold_dir = grouped / f"fold_{fold:02d}"
        for name in (
            f"finetuned_fold_{fold:02d}_history.csv",
            f"finetuned_fold_{fold:02d}.pt",
        ):
            source = fold_dir / name
            if not source.is_file():
                raise FileNotFoundError(source)
            destination = (
                stage / "research" / "gatgru_d1_candidate_training_v1"
                / "grouped_5fold" / f"fold_{fold:02d}" / name
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            file_hashes[str(destination.relative_to(stage)).replace("\\", "/")] = _sha256(destination)
            histories.append(str(destination.relative_to(stage)).replace("\\", "/"))

    panel_manifest_path = panel_dir / "panel_manifest.json"
    if not panel_manifest_path.is_file():
        raise FileNotFoundError(panel_manifest_path)
    panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    if (
        panel_manifest.get("data_policy", {}).get("execution_count") != 11
        or panel_manifest.get("data_policy", {}).get("test_or_validation_payloads_loaded") is not False
    ):
        raise ValueError("fixed-step panel is not verified as D1 TRAIN-only")
    panel_destination = stage / "fixed_step_d1_train_v3"
    for name in (
        "state_action_10s.csv",
        "client_performance_30s.csv",
        "execution_summary.csv",
        "action_support.csv",
        "panel_manifest.json",
    ):
        source = panel_dir / name
        if not source.is_file():
            raise FileNotFoundError(source)
        destination = panel_destination / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        file_hashes[str(destination.relative_to(stage)).replace("\\", "/")] = _sha256(destination)

    for relative in (
        "research/build_fixed_step_transition_panels.py",
        "research/diagnose_simulator_replay.py",
    ):
        _copy_file(relative, stage, file_hashes)
    evidence_dest = stage / "research" / "transition_inflight_evidence"
    command_rows = _write_filtered_csv(
        EVIDENCE_ROOT / "transition_commands.csv",
        evidence_dest / "transition_commands_train.csv",
        run_ids,
    )
    inflight_rows = _write_filtered_csv(
        EVIDENCE_ROOT / "inflight_windows_d1_d2.csv",
        evidence_dest / "inflight_windows_d1_train.csv",
        run_ids,
    )
    for path in (
        evidence_dest / "transition_commands_train.csv",
        evidence_dest / "inflight_windows_d1_train.csv",
    ):
        file_hashes[str(path.relative_to(stage)).replace("\\", "/")] = _sha256(path)
    (stage / "requirements.txt").write_text(
        "numpy\npandas\ntorch\nscikit-learn\n",
        encoding="utf-8",
    )
    file_hashes["requirements.txt"] = _sha256(stage / "requirements.txt")

    return {
        "schema": "kaggle-d1-train-only-package-v3",
        "dataset_policy": {
            "permitted_split": "D1 TRAIN",
            "permitted_role": "study",
            "execution_count": len(executions),
            "execution_ids": sorted(run_ids),
            "validation_or_test_raw_payloads_included": False,
            "p2_registry_modified": False,
            "ppo_source_or_artifacts_included": False,
        },
        "included_raw_files_per_execution": list(RAW_FILES),
        "included_raw_payload_count": len(required_raw),
        "filtered_transition_command_rows": command_rows,
        "filtered_inflight_evidence_rows": inflight_rows,
        "included_fold_histories_and_checkpoints": histories,
        "fixed_step_panel_manifest_sha256": _sha256(panel_manifest_path),
        "file_count_excluding_this_manifest": len(file_hashes),
        "files_sha256": dict(sorted(file_hashes.items())),
    }


def package(panel_dir: Path, output: Path, overwrite: bool = False) -> dict:
    panel_dir = panel_dir.resolve()
    output = output.resolve()
    if output.exists() and not overwrite:
        raise FileExistsError(
            f"{output} already exists; pass --overwrite only when replacement is intended"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kaggle-d1-train-") as temp_name:
        stage = Path(temp_name)
        package_manifest = _make_stage(stage, panel_dir)
        (stage / "package_manifest.json").write_text(
            json.dumps(package_manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary_zip = output.with_suffix(output.suffix + ".tmp")
        if temporary_zip.exists():
            raise FileExistsError(temporary_zip)
        with zipfile.ZipFile(
            temporary_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(stage).as_posix())
        if output.exists() and overwrite:
            output.unlink()
        os.replace(temporary_zip, output)
    return {
        "output": str(output),
        "sha256": _sha256(output),
        "size_bytes": output.stat().st_size,
        "execution_count": package_manifest["dataset_policy"]["execution_count"],
        "included_raw_payload_count": package_manifest["included_raw_payload_count"],
        "file_count": package_manifest["file_count_excluding_this_manifest"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-dir", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(package(args.panel_dir, args.output, args.overwrite), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
