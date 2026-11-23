#!/usr/bin/env python3
"""Package only D1 TRAIN additions for the existing thesis_kienle dataset."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
DEFAULT_PANEL = ROOT / "research" / "fixed_step_d1_train_v3"
DEFAULT_OUTPUT = (
    ROOT / "research" / "kaggle_packages"
    / "thesis_kienle_d1_train_additions_v2.zip"
)
RAW_FILES = (
    "meta.json",
    "node_metrics.csv",
    "service_metrics.csv",
    "edge_metrics.csv",
    "locust_stats_history.csv",
    "collect_report.json",
)
ADDITION_FILES = (
    "modeling-common/gatgru_inference_projection.py",
    "research/kaggle_thesis_input.py",
    "research/p2/twin_candidate_v11_10.json",
    "research/verify_gatgru_d1_train_inference.py",
    "research/evaluate_gatgru_d1_train_forecasts.py",
    "research/train_gatgru_d1_candidates.py",
    "research/run_kaggle_final_gatgru.py",
    "research/kaggle_fixed_dynamics.py",
)
CV_FILES = (
    "training_report.json",
    "forecast_metrics.csv",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_file(relative: str, stage: Path, hashes: dict[str, str]) -> None:
    source = ROOT / Path(relative)
    if not source.is_file():
        raise FileNotFoundError(source)
    destination = stage / Path(relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    hashes[destination.relative_to(stage).as_posix()] = _sha256(destination)


def _write_filtered_campaign(stage: Path, hashes: dict[str, str]) -> set[str]:
    source = CAMPAIGN_ROOT / "campaign_order.json"
    manifest = json.loads(source.read_text(encoding="utf-8"))
    executions = [
        row for row in manifest.get("executions", [])
        if row.get("split") == "train" and row.get("role") == "study"
    ]
    run_ids = {row.get("cell_id") for row in executions}
    if len(executions) != 11 or len(run_ids) != 11 or None in run_ids:
        raise ValueError("expected exactly 11 unique D1 TRAIN study executions")
    destination = (
        stage / "dataset" / CAMPAIGN_ROOT.name / "campaign_order.json"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps({
            "schema": manifest.get("schema", "d1-train-only-package-v1"),
            "executions": executions,
        }, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    hashes[destination.relative_to(stage).as_posix()] = _sha256(destination)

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
            source_path = source_dir / name
            if not source_path.is_file():
                raise FileNotFoundError(source_path)
            destination_path = destination.parent / run_id / name
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, destination_path)
            hashes[destination_path.relative_to(stage).as_posix()] = _sha256(
                destination_path
            )
    return run_ids


def _base_input_contract(candidate: dict) -> dict:
    files = candidate.get("files", {})
    required = (
        "modeling-common/forecast_data.py",
        "modeling-common/forecast_torch.py",
        "modeling-common/gatgru_inference.py",
        "modeling-common/gatgru_measurement_adapter.py",
        "configs/gatgru/graph_metadata.json",
        "artifacts/gatgru/v05_selected_features_final/gatgru_selected_model_seed_4.pt",
    )
    missing = [name for name in required if not files.get(name)]
    if missing:
        raise ValueError(f"frozen candidate misses base input hashes: {missing}")
    return {
        "dataset_root": "/kaggle/input/datasets/kudo123a/thesis-kienle",
        "model_path": (
            "/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/1/"
            "gatgru_selected_model_seed_4.pt"
        ),
        "sha256": {
            "forecast_data.py": files["modeling-common/forecast_data.py"],
            "forecast_torch.py": files["modeling-common/forecast_torch.py"],
            "gatgru_inference.py": files["modeling-common/gatgru_inference.py"],
            "gatgru_measurement_adapter.py":
                files["modeling-common/gatgru_measurement_adapter.py"],
            "graph_metadata.json": files["configs/gatgru/graph_metadata.json"],
            "gatgru_selected_model_seed_4.pt":
                files["artifacts/gatgru/v05_selected_features_final/gatgru_selected_model_seed_4.pt"],
        },
    }


def _stage(stage: Path, panel_dir: Path) -> dict:
    candidate_path = ROOT / "research" / "p2" / "twin_candidate_v11_10.json"
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    base_contract = _base_input_contract(candidate)
    hashes: dict[str, str] = {}
    run_ids = _write_filtered_campaign(stage, hashes)

    for relative in ADDITION_FILES:
        _copy_file(relative, stage, hashes)

    grouped = ROOT / "research" / "gatgru_d1_candidate_training_v1" / "grouped_5fold"
    for name in CV_FILES:
        source = grouped / name
        if not source.is_file():
            raise FileNotFoundError(source)
        destination = (
            stage / "research" / "gatgru_d1_candidate_training_v1"
            / "grouped_5fold" / name
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        hashes[destination.relative_to(stage).as_posix()] = _sha256(destination)
    for fold in range(5):
        source_dir = grouped / f"fold_{fold:02d}"
        destination_dir = (
            stage / "research" / "gatgru_d1_candidate_training_v1"
            / "grouped_5fold" / f"fold_{fold:02d}"
        )
        destination_dir.mkdir(parents=True, exist_ok=True)
        for name in (
            f"finetuned_fold_{fold:02d}_history.csv",
            f"finetuned_fold_{fold:02d}.pt",
        ):
            source = source_dir / name
            if not source.is_file():
                raise FileNotFoundError(source)
            destination = destination_dir / name
            shutil.copy2(source, destination)
            hashes[destination.relative_to(stage).as_posix()] = _sha256(destination)

    panel_manifest_path = panel_dir / "panel_manifest.json"
    panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    if (
        panel_manifest.get("data_policy", {}).get("execution_count") != 11
        or panel_manifest.get("data_policy", {}).get(
            "test_or_validation_payloads_loaded"
        ) is not False
    ):
        raise ValueError("fixed-step panel is not verified as D1 TRAIN-only")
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
        destination = stage / "fixed_step_d1_train_v3" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        hashes[destination.relative_to(stage).as_posix()] = _sha256(destination)

    (stage / "requirements.txt").write_text(
        "numpy\npandas\ntorch\nscikit-learn\n",
        encoding="utf-8",
    )
    hashes["requirements.txt"] = _sha256(stage / "requirements.txt")
    return {
        "schema": "kaggle-thesis-kienle-additions-v2",
        "dataset_policy": {
            "permitted_split": "D1 TRAIN",
            "permitted_role": "study",
            "execution_count": 11,
            "execution_ids": sorted(run_ids),
            "validation_or_test_raw_payloads_included": False,
            "p2_registry_modified": False,
            "ppo_source_or_artifacts_included": False,
        },
        "base_input_contract": base_contract,
        "included_raw_files_per_execution": list(RAW_FILES),
        "included_raw_payload_count": len(run_ids) * len(RAW_FILES),
        "frozen_model_checkpoint_included": False,
        "unchanged_base_model_modules_included": False,
        "fixed_step_panel_manifest_sha256": _sha256(panel_manifest_path),
        "file_count_excluding_this_manifest": len(hashes),
        "files_sha256": dict(sorted(hashes.items())),
    }


def package(panel_dir: Path, output: Path, overwrite: bool = False) -> dict:
    panel_dir, output = panel_dir.resolve(), output.resolve()
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} exists; pass --overwrite to replace this new bundle")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="thesis-kienle-additions-") as temp_name:
        stage = Path(temp_name)
        manifest = _stage(stage, panel_dir)
        (stage / "package_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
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
        os.replace(temporary_zip, output)
    return {
        "output": str(output),
        "sha256": _sha256(output),
        "size_bytes": output.stat().st_size,
        "execution_count": manifest["dataset_policy"]["execution_count"],
        "raw_payload_count": manifest["included_raw_payload_count"],
        "file_count": manifest["file_count_excluding_this_manifest"],
        "unchanged_model_checkpoint_included": False,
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
