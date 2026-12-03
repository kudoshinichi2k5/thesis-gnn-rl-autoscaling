#!/usr/bin/env python3
"""Discover and verify D1 TRAIN additions against the existing Kaggle inputs."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath


ADDON_SCHEMA = "kaggle-thesis-kienle-additions-v2"
ADDON_ARCHIVE = "thesis_kienle_d1_train_additions_v2.zip"
MODEL_FILE = "gatgru_selected_model_seed_4.pt"
CODE_FILES = (
    "forecast_data.py",
    "forecast_torch.py",
    "gatgru_inference.py",
    "gatgru_measurement_adapter.py",
)
RAW_FILES = (
    "meta.json",
    "node_metrics.csv",
    "service_metrics.csv",
    "edge_metrics.csv",
    "locust_stats_history.csv",
    "collect_report.json",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest(root: Path) -> dict | None:
    path = root / "package_manifest.json"
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if value.get("schema") == ADDON_SCHEMA else None


def _find_addon(dataset_root: Path, working_root: Path) -> tuple[Path, dict]:
    extracted = []
    for path in dataset_root.rglob("package_manifest.json"):
        root = path.parent
        manifest = _manifest(root)
        if manifest is not None:
            extracted.append((root.resolve(), manifest))
    if len(extracted) > 1:
        raise RuntimeError(
            "multiple D1 additions directories found; attach one version only: "
            + ", ".join(str(root) for root, _ in extracted)
        )
    if extracted:
        return extracted[0]

    archives = sorted(
        path.resolve()
        for path in dataset_root.rglob(ADDON_ARCHIVE)
        if path.is_file()
    )
    if len(archives) != 1:
        raise FileNotFoundError(
            f"expected one {ADDON_ARCHIVE} or one extracted additions directory; "
            f"found {len(archives)}"
        )
    destination = working_root / "thesis_kienle_d1_train_additions_v2"
    if destination.exists():
        manifest = _manifest(destination)
        if manifest is None:
            raise FileExistsError(
                f"refusing to reuse incomplete or incompatible extraction: {destination}"
            )
        return destination, manifest

    staging = working_root / "thesis_kienle_d1_train_additions_v2.extracting"
    if staging.exists():
        raise FileExistsError(f"stale extraction staging directory exists: {staging}")
    staging.mkdir(parents=True)
    extracted_ok = False
    try:
        with zipfile.ZipFile(archives[0]) as archive:
            for item in archive.infolist():
                member = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                if (
                    member.is_absolute()
                    or ".." in member.parts
                    or stat.S_ISLNK(mode)
                ):
                    raise ValueError(f"unsafe archive member: {item.filename}")
            archive.extractall(staging)
        manifest = _manifest(staging)
        if manifest is None:
            raise ValueError("additions ZIP has no compatible package manifest")
        staging.replace(destination)
        extracted_ok = True
        return destination, manifest
    finally:
        if not extracted_ok and staging.exists():
            shutil.rmtree(staging)


def _find_unique(root: Path, name: str) -> Path:
    matches = sorted({path.resolve() for path in root.rglob(name) if path.is_file()})
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one {name} under {root}; found {len(matches)}"
        )
    return matches[0]


def _verify_manifest(addon_root: Path, manifest: dict) -> None:
    if (
        manifest.get("schema") != ADDON_SCHEMA
        or manifest.get("dataset_policy", {}).get("permitted_split") != "D1 TRAIN"
        or manifest.get("dataset_policy", {}).get("permitted_role") != "study"
        or manifest.get("dataset_policy", {}).get("execution_count") != 11
        or manifest.get("dataset_policy", {}).get(
            "validation_or_test_raw_payloads_included"
        ) is not False
        or manifest.get("frozen_model_checkpoint_included") is not False
        or manifest.get("unchanged_base_model_modules_included") is not False
        or manifest.get("included_raw_files_per_execution") != list(RAW_FILES)
        or manifest.get("included_raw_payload_count") != 66
    ):
        raise ValueError("D1 additions manifest violates the permitted input contract")
    file_hashes = manifest.get("files_sha256")
    if not isinstance(file_hashes, dict) or not file_hashes:
        raise ValueError("D1 additions manifest has no file hash inventory")
    for relative, expected in file_hashes.items():
        path = addon_root / Path(relative)
        if not path.is_file() or _sha256(path).lower() != str(expected).lower():
            raise ValueError(f"D1 additions file missing or hash mismatch: {relative}")

    campaign_root = (
        addon_root / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
    )
    campaign = json.loads(
        (campaign_root / "campaign_order.json").read_text(encoding="utf-8")
    )
    executions = campaign.get("executions", [])
    expected_ids = set(manifest["dataset_policy"]["execution_ids"])
    if (
        len(executions) != 11
        or {row.get("cell_id") for row in executions} != expected_ids
        or any(
            row.get("split") != "train" or row.get("role") != "study"
            for row in executions
        )
    ):
        raise ValueError("campaign manifest differs from the D1 TRAIN package identity")
    for entry in executions:
        run_id = entry["cell_id"]
        for name in RAW_FILES:
            relative = (
                Path("dataset")
                / "digital-twin-calibration-v2-official-v6-2-rsync"
                / run_id
                / name
            ).as_posix()
            if relative not in file_hashes:
                raise ValueError(f"required TRAIN raw input is not hash-bound: {relative}")
        meta = json.loads(
            (campaign_root / run_id / "meta.json").read_text(encoding="utf-8")
        )
        if (
            meta.get("run_id") != run_id
            or meta.get("profiling", {}).get("split") != "train"
            or meta.get("profiling", {}).get("role") != "study"
            or meta.get("scenario") != entry.get("scenario")
        ):
            raise PermissionError(f"raw input split or identity mismatch: {run_id}")


def prepare_inputs(
    dataset_root: str | Path = "/kaggle/input/datasets/kudo123a/thesis-kienle",
    model_path: str | Path = (
        "/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/1/"
        "gatgru_selected_model_seed_4.pt"
    ),
    working_root: str | Path = "/kaggle/working",
    require_forecast_inputs: bool = True,
) -> dict[str, Path | None]:
    dataset_root = Path(dataset_root).resolve()
    working_root = Path(working_root).resolve()
    if not dataset_root.is_dir() or not working_root.is_dir():
        raise FileNotFoundError("existing Kaggle dataset root or working directory is missing")

    addon_root, manifest = _find_addon(dataset_root, working_root)
    _verify_manifest(addon_root, manifest)
    code_root = graph_metadata = checkpoint = None
    if require_forecast_inputs:
        contract = manifest["base_input_contract"]
        code_root = dataset_root
        if not all((code_root / name).is_file() for name in CODE_FILES):
            module_path = _find_unique(dataset_root, "forecast_data.py")
            code_root = module_path.parent
        for name in CODE_FILES:
            expected = contract["sha256"][name]
            path = code_root / name
            if not path.is_file() or _sha256(path).lower() != expected.lower():
                raise ValueError(f"existing thesis_kienle source identity mismatch: {path}")

        graph_metadata = code_root / "graph_metadata.json"
        if not graph_metadata.is_file():
            graph_metadata = _find_unique(dataset_root, "graph_metadata.json")
        expected_graph = contract["sha256"]["graph_metadata.json"]
        if _sha256(graph_metadata).lower() != expected_graph.lower():
            raise ValueError("existing graph metadata differs from the frozen candidate")

        checkpoint = Path(model_path)
        if not checkpoint.is_file():
            checkpoint = _find_unique(Path("/kaggle/input"), MODEL_FILE)
        expected_model = contract["sha256"][MODEL_FILE]
        if _sha256(checkpoint).lower() != expected_model.lower():
            raise ValueError("attached GAT-GRU V1 checkpoint hash differs from the frozen candidate")

    campaign_root = (
        addon_root / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
    )
    os.environ["KAGGLE_THESIS_DATASET_ROOT"] = str(dataset_root)
    if require_forecast_inputs:
        os.environ["KAGGLE_GATGRU_CODE_ROOT"] = str(code_root)
        os.environ["KAGGLE_GATGRU_CHECKPOINT"] = str(checkpoint.resolve())
        os.environ["KAGGLE_GATGRU_GRAPH_METADATA"] = str(graph_metadata.resolve())
    os.environ["KAGGLE_D1_CAMPAIGN_ROOT"] = str(campaign_root)
    paths = [str(addon_root), str(addon_root / "modeling-common")]
    if code_root is not None:
        paths.append(str(code_root))
    sys.path[:0] = paths
    return {
        "dataset_root": dataset_root,
        "addon_root": addon_root,
        "campaign_root": campaign_root,
        "code_root": code_root,
        "checkpoint": checkpoint.resolve() if checkpoint is not None else None,
        "graph_metadata": graph_metadata.resolve() if graph_metadata is not None else None,
    }
