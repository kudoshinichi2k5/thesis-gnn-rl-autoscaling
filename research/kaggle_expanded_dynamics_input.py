#!/usr/bin/env python3
"""Verify the expanded-dynamics add-on and the existing D1 TRAIN package."""
from __future__ import annotations

import hashlib
import json
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import pandas as pd


ADDON_SCHEMA = "kaggle-thesis-kienle-expanded-dynamics-v2"
BASE_SCHEMA = "kaggle-thesis-kienle-additions-v2"
ADDON_ARCHIVE = "thesis_kienle_expanded_dynamics_v2.zip"
BASE_ARCHIVE = "thesis_kienle_d1_train_additions_v2.zip"
CAMPAIGN_DIR = "digital-twin-calibration-v2-official-v6-2-rsync"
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest(root: Path, expected_schema: str) -> dict[str, Any] | None:
    path = root / "package_manifest.json"
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if value.get("schema") == expected_schema else None


def _safe_extract(archive_path: Path, destination: Path) -> Path:
    if destination.exists():
        raise FileExistsError(
            f"refusing to overwrite an existing package extraction: {destination}"
        )
    staging = destination.with_name(destination.name + ".extracting")
    if staging.exists():
        raise FileExistsError(f"stale extraction requires inspection: {staging}")
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = set()
            for item in archive.infolist():
                member = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                if (
                    member.is_absolute()
                    or ".." in member.parts
                    or stat.S_ISLNK(mode)
                    or item.filename in names
                ):
                    raise ValueError(f"unsafe or duplicate archive member: {item.filename}")
                names.add(item.filename)
            archive.extractall(staging)
        if not (staging / "package_manifest.json").is_file():
            raise ValueError(f"{archive_path.name} has no root package manifest")
        staging.replace(destination)
        return destination
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise


def _find_package(
    dataset_root: Path,
    working_root: Path,
    *,
    archive_name: str,
    schema: str,
    extraction_name: str,
) -> tuple[Path, dict[str, Any]]:
    extracted = []
    for path in dataset_root.rglob("package_manifest.json"):
        manifest = _manifest(path.parent, schema)
        if manifest is not None:
            extracted.append((path.parent.resolve(), manifest))
    if len(extracted) > 1:
        raise RuntimeError(f"multiple {schema} extracted packages are attached")
    if extracted:
        return extracted[0]
    archives = sorted(
        path.resolve()
        for path in dataset_root.rglob(archive_name)
        if path.is_file()
    )
    if len(archives) != 1:
        raise FileNotFoundError(
            f"expected one {archive_name} or one extracted {schema} package; "
            f"found {len(archives)}"
        )
    destination = working_root / extraction_name
    if destination.exists():
        manifest = _manifest(destination, schema)
        if manifest is None:
            raise FileExistsError(f"incompatible prior extraction: {destination}")
        return destination, manifest
    root = _safe_extract(archives[0], destination)
    manifest = _manifest(root, schema)
    if manifest is None:
        raise ValueError(f"{archive_name} has an unexpected package manifest")
    return root, manifest


def _verify_files(root: Path, manifest: dict[str, Any]) -> None:
    inventory = manifest.get("files_sha256")
    if not isinstance(inventory, dict) or not inventory:
        raise ValueError("package manifest has no file hash inventory")
    for relative, expected in inventory.items():
        member = PurePosixPath(str(relative))
        if member.is_absolute() or ".." in member.parts:
            raise ValueError(f"unsafe path in package manifest: {relative}")
        path = root.joinpath(*member.parts)
        if not path.is_file() or _sha256(path).lower() != str(expected).lower():
            raise ValueError(f"package file missing or hash mismatch: {relative}")


def verify_expanded_inputs(
    addon_root: str | Path,
    dataset_root: str | Path = "/kaggle/input/datasets/kudo123a/thesis-kienle",
    working_root: str | Path = "/kaggle/working",
) -> dict[str, Any]:
    addon_root = Path(addon_root).resolve()
    dataset_root = Path(dataset_root).resolve()
    working_root = Path(working_root).resolve()
    if not dataset_root.is_dir() or not working_root.is_dir():
        raise FileNotFoundError("the established thesis_kienle input or Kaggle working path is missing")
    manifest = _manifest(addon_root, ADDON_SCHEMA)
    if manifest is None:
        raise ValueError("expanded-dynamics add-on has an unexpected package schema")
    _verify_files(addon_root, manifest)
    d2_reference = manifest.get("d2_development_reference", {})
    if (
        d2_reference.get("role")
        != "separate matched-development reference; not included in D1 fitting or confirmation"
        or not d2_reference.get("included_member_sha256")
    ):
        raise ValueError("the separate D2 development reference is missing or misclassified")
    d2_members = d2_reference["included_member_sha256"]
    if (
        len(d2_members) != 7
        or any(manifest["files_sha256"].get(path) != digest
               for path, digest in d2_members.items())
        or set(d2_reference.get("source_archives_sha256", {})) != {
            "system_id_pilot_v2_analysis.zip",
            "pilot_v2_client_raw.zip",
            "pilot_v2_tracing_raw.zip",
            "pilot_v2_restore_evidence.zip",
            "results (8).zip",
        }
    ):
        raise ValueError("D2 reference source/member hashes are incomplete or inconsistent")
    policy = manifest.get("dataset_policy", {})
    if (
        policy.get("primary_fit_population")
        != "D1 TRAIN study + historical D1 VALIDATION study"
        or policy.get("primary_execution_count") != 19
        or policy.get("validation_execution_count") != 8
        or policy.get("control_execution_count") != 3
        or policy.get("test_or_test_raw_payloads_included") is not False
        or policy.get("sealed_TEST_opened") is not False
        or policy.get("historical_validation_is_independent_confirmation") is not False
    ):
        raise PermissionError("expanded package does not satisfy the development-only split policy")

    base_root, base_manifest = _find_package(
        dataset_root,
        working_root,
        archive_name=BASE_ARCHIVE,
        schema=BASE_SCHEMA,
        extraction_name="thesis_kienle_d1_train_additions_v2",
    )
    _verify_files(base_root, base_manifest)
    base_reference = manifest["base_d1_train_additions_v2"]
    base_manifest_path = base_root / "package_manifest.json"
    if _sha256(base_manifest_path) != base_reference["package_manifest_sha256"]:
        raise ValueError("attached D1 TRAIN additions v2 package identity differs")
    base_panel_manifest_path = base_root / "fixed_step_d1_train_v3" / "panel_manifest.json"
    if _sha256(base_panel_manifest_path) != base_reference["panel_manifest_sha256"]:
        raise ValueError("attached historical D1 TRAIN panel identity differs")
    base_policy = base_manifest.get("dataset_policy", {})
    expected_train_ids = set(base_reference["permitted_train_execution_ids"])
    if (
        base_policy.get("execution_count") != 11
        or set(base_policy.get("execution_ids", [])) != expected_train_ids
        or set(base_policy.get("execution_ids", []))
        != set(policy.get("primary_train_execution_ids", []))
    ):
        raise ValueError("existing D1 TRAIN and expanded-panel identities disagree")

    panel_root = addon_root / "fixed_step_expanded_dev_v1"
    panel_manifest_path = panel_root / "expanded_panel_manifest.json"
    panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    if (
        panel_manifest.get("schema") != "expanded-fixed-step-development-v1"
        or panel_manifest.get("protocol", {}).get("sealed_TEST_opened") is not False
        or panel_manifest.get("data_policy", {}).get(
            "validation_is_independent_confirmation"
        ) is not False
    ):
        raise ValueError("expanded panel protocol identity is invalid")
    for name, expected in panel_manifest.get("generated_file_sha256", {}).items():
        path = panel_root / name
        if not path.is_file() or _sha256(path).lower() != str(expected).lower():
            raise ValueError(f"expanded derived panel hash mismatch: {name}")

    campaign_path = (
        addon_root / "dataset" / CAMPAIGN_DIR / "expanded_campaign_order.json"
    )
    campaign = json.loads(campaign_path.read_text(encoding="utf-8"))
    executions = campaign.get("executions", [])
    if (
        len(executions) != 11
        or sum(row.get("split") == "validation" and row.get("role") == "study"
               for row in executions) != 8
        or sum(row.get("split") == "control" and row.get("role") == "drift_control"
               for row in executions) != 3
        or any(row.get("split") not in {"validation", "control"} for row in executions)
    ):
        raise PermissionError("validation/control source manifest contains an ineligible split")

    source_by_id = {
        row["execution_id"]: row for row in panel_manifest["execution_provenance"]
    }
    if (
        len(source_by_id) != 22
        or {
            split: sum(row.get("split") == split for row in source_by_id.values())
            for split in ("train", "validation", "control")
        } != {"train": 11, "validation": 8, "control": 3}
    ):
        raise ValueError("expanded panel provenance has unexpected split identities")
    base_panel = json.loads(base_panel_manifest_path.read_text(encoding="utf-8"))
    base_provenance = {
        row["execution_id"]: row["raw_sha256"]
        for row in base_panel["execution_provenance"]
    }
    for run_id in expected_train_ids:
        if source_by_id[run_id]["raw_sha256"] != base_provenance.get(run_id):
            raise ValueError(f"D1 TRAIN raw provenance mismatch: {run_id}")
    for row in executions:
        run_id = row["cell_id"]
        source = source_by_id.get(run_id)
        if source is None or (
            source["split"] != row["split"]
            or source["role"] != row["role"]
            or source["scenario"] != row["scenario"]
        ):
            raise ValueError(f"raw source identity mismatch: {run_id}")
        for name in RAW_FILES:
            relative = f"dataset/{CAMPAIGN_DIR}/{run_id}/{name}"
            path = addon_root.joinpath(*PurePosixPath(relative).parts)
            expected = source["raw_sha256"].get(name)
            if (
                expected is None
                or not path.is_file()
                or _sha256(path).lower() != str(expected).lower()
            ):
                raise ValueError(f"validation/control raw source hash mismatch: {run_id}/{name}")

    d2_root = addon_root / "d2_pilot_development"
    d2_manifest = json.loads(
        (d2_root / "dataset_manifest.json").read_text(encoding="utf-8")
    )
    d2_audit = pd.read_csv(d2_root / "run_audit.csv")
    d2_actions = pd.read_csv(d2_root / "action_events.csv")
    d2_windows = pd.read_csv(d2_root / "pilot_windows_enriched.csv")
    d2_aligned = pd.read_csv(d2_root / "event_aligned_windows.csv")
    d2_readiness = pd.read_csv(d2_root / "pilot_AB_ready_replay_DEVELOPMENT.csv")
    if (
        d2_manifest.get("schema") != "system_id_v2_action_response_development_v1"
        or d2_manifest.get("not_for_official_validation_or_sealed_test") is not True
        or d2_manifest.get("not_an_identified_causal_effect") is not True
        or set(d2_manifest.get("source_sha256", {})) != {
            "system_id_pilot_v2_analysis.zip",
            "pilot_v2_client_raw.zip",
            "pilot_v2_tracing_raw.zip",
            "pilot_v2_restore_evidence.zip",
        }
        or any(
            d2_reference.get("source_archives_sha256", {}).get(name) != expected
            for name, expected in d2_manifest.get("source_sha256", {}).items()
        )
        or set(d2_manifest.get("runs", [])) != set(d2_audit["run_id"])
        or len(d2_audit) != 6
        or d2_audit["run_id"].nunique() != 6
        or int(pd.to_numeric(d2_audit["failed_requests"]).sum()) != 6
        or len(d2_actions) != 12
        or int(pd.to_numeric(d2_actions["delta"]).ne(0).sum()) != 8
        or len(d2_windows) != 252
        or int(d2_windows["stable"].astype(str).str.lower().eq("true").sum()) != 156
        or len(d2_aligned) != 108
        or len(d2_readiness) != 256
    ):
        raise ValueError("D2 descriptive reference evidence differs from its verified inventory")

    state_path = panel_root / "expanded_state_action_10s.csv"
    client_path = panel_root / "expanded_client_performance_30s.csv"
    state = pd.read_csv(state_path)
    client = pd.read_csv(client_path)
    if (
        len(state) != 4620
        or len(client) != 1540
        or state["execution_id"].nunique() != 22
        or client["execution_id"].nunique() != 22
        or state.loc[state["fit_population"].astype(str).str.lower().eq("true"),
                     "execution_id"].nunique() != 19
        or client.loc[client["fit_population"].astype(str).str.lower().eq("true"),
                      "execution_id"].nunique() != 19
    ):
        raise ValueError("expanded panel rows or fit population differ from its manifest")
    return {
        "addon_root": addon_root,
        "panel_root": panel_root,
        "base_addon_root": base_root,
        "package_manifest": manifest,
        "panel_manifest": panel_manifest,
        "state_panel_rows": len(state),
        "client_panel_rows": len(client),
        "train_execution_count": 11,
        "historical_validation_execution_count": 8,
        "control_execution_count": 3,
        "d2_reference_execution_count": int(d2_audit["run_id"].nunique()),
        "d2_reference_scale_command_count": int(
            pd.to_numeric(d2_actions["delta"]).ne(0).sum()
        ),
        "d2_reference_not_in_fit": True,
        "sealed_TEST_opened": False,
    }
