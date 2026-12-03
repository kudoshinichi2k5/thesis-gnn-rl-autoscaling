#!/usr/bin/env python3
"""Package expanded D1 development panels and non-TRAIN raw evidence for Kaggle."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
PANEL_ROOT = ROOT / "research" / "fixed_step_expanded_dev_v1"
BASE_PACKAGE = (
    ROOT / "research" / "kaggle_packages"
    / "thesis_kienle_d1_train_additions_v2.zip"
)
DEFAULT_OUTPUT = (
    ROOT / "research" / "kaggle_packages"
    / "thesis_kienle_expanded_dynamics_v2.zip"
)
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
LOCAL_D2_ARCHIVES = {'pilot_v2_client_raw.zip': 'artifacts/handoffs/measurement-pilot/pilot_v2_client_raw.zip', 'pilot_v2_tracing_raw.zip': 'artifacts/handoffs/measurement-pilot/pilot_v2_tracing_raw.zip', 'pilot_v2_restore_evidence.zip': 'artifacts/handoffs/measurement-pilot/pilot_v2_restore_evidence.zip', 'system_id_pilot_v2_analysis.zip': 'artifacts/handoffs/measurement-pilot/system_id_pilot_v2_analysis.zip', 'results (8).zip': 'artifacts/handoffs/digital-twin/results (8).zip'}

D2_REFERENCE_MEMBERS = {
    "results (8).zip": (
        "digital_twin_rl/pilot_empirical_evidence/dataset_manifest.json",
        "digital_twin_rl/pilot_empirical_evidence/run_audit.csv",
        "digital_twin_rl/pilot_empirical_evidence/action_events.csv",
        "digital_twin_rl/pilot_empirical_evidence/event_aligned_windows.csv",
        "digital_twin_rl/pilot_empirical_evidence/pilot_windows_enriched.csv",
        "digital_twin_rl/pilot_AB_ready_summary_DEVELOPMENT.csv",
        "digital_twin_rl/pilot_AB_ready_replay_DEVELOPMENT.csv",
    ),
}
PANEL_FILES = (
    "expanded_state_action_10s.csv",
    "expanded_client_performance_30s.csv",
    "execution_summary.csv",
    "action_event_audit.csv",
    "expanded_action_support.csv",
    "expanded_panel_manifest.json",
)
CODE_FILES = (
    "research/expanded_dynamics_kaggle.py",
    "research/kaggle_expanded_dynamics_input.py",
    "research/expanded_measurement_compatibility_v1.json",
    "research/environment_readiness_expanded_v1.json",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _add_file(source: Path, relative: str, stage: Path, hashes: dict[str, str]) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    destination = stage / Path(relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(source.read_bytes())
    hashes[Path(relative).as_posix()] = _sha256(destination)


def _add_bytes(value: bytes, relative: str, stage: Path, hashes: dict[str, str]) -> None:
    destination = stage / Path(relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(value)
    hashes[Path(relative).as_posix()] = _sha256(destination)


def _add_d2_reference(stage: Path, hashes: dict[str, str]) -> dict:
    compatibility_path = ROOT / "research" / "expanded_measurement_compatibility_v1.json"
    compatibility = json.loads(compatibility_path.read_text(encoding="utf-8"))
    reference = compatibility["separate_reference_populations"]["D2_system_id_pilot_v2"]
    source_hashes = reference["source_archives_sha256"]
    member_hashes = {}
    for archive_name, expected in source_hashes.items():
        source = ROOT / LOCAL_D2_ARCHIVES.get(archive_name, archive_name)
        if not source.is_file() or _sha256(source).lower() != str(expected).lower():
            raise ValueError(f"D2 reference source archive identity mismatch: {archive_name}")
    source_paths = {
        archive_name: ROOT / LOCAL_D2_ARCHIVES.get(archive_name, archive_name)
        for archive_name in D2_REFERENCE_MEMBERS
    }
    for archive_name, source in source_paths.items():
        with zipfile.ZipFile(source) as archive:
            for member in D2_REFERENCE_MEMBERS[archive_name]:
                try:
                    value = archive.read(member)
                except KeyError as error:
                    raise ValueError(
                        f"D2 reference member is missing: {archive_name}/{member}"
                    ) from error
                relative = (Path("d2_pilot_development") / Path(member).name).as_posix()
                _add_bytes(value, relative, stage, hashes)
                member_hashes[relative] = _sha256(stage / Path(relative))
    return {
        "role": "separate matched-development reference; not included in D1 fitting or confirmation",
        "source_archives_sha256": dict(sorted(source_hashes.items())),
        "included_member_sha256": dict(sorted(member_hashes.items())),
    }


def _read_base_package() -> tuple[dict, dict[str, dict]]:
    if not BASE_PACKAGE.is_file():
        raise FileNotFoundError(
            f"the existing D1 TRAIN additions v2 package is required: {BASE_PACKAGE}"
        )
    with zipfile.ZipFile(BASE_PACKAGE) as archive:
        package_bytes = archive.read("package_manifest.json")
        base_manifest = json.loads(package_bytes)
        if base_manifest.get("schema") != "kaggle-thesis-kienle-additions-v2":
            raise ValueError("existing D1 additions archive has an unexpected schema")
        panel_bytes = archive.read("fixed_step_d1_train_v3/panel_manifest.json")
        panel_manifest = json.loads(panel_bytes)
    return {
        "package_manifest": base_manifest,
        "package_manifest_sha256": _sha256_bytes(package_bytes),
        "panel_manifest_sha256": _sha256_bytes(panel_bytes),
        "panel_manifest": panel_manifest,
    }, {
        row["execution_id"]: row["raw_sha256"]
        for row in panel_manifest["execution_provenance"]
    }


def _stage(stage: Path) -> dict:
    panel_manifest_path = PANEL_ROOT / "expanded_panel_manifest.json"
    panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    if (
        panel_manifest.get("schema") != "expanded-fixed-step-development-v1"
        or panel_manifest.get("data_policy", {}).get("execution_counts_by_split")
        != {"train": 11, "validation": 8, "control": 3}
        or panel_manifest.get("protocol", {}).get("sealed_TEST_opened") is not False
        or panel_manifest.get("protocol", {}).get("model_fitting_performed") is not False
    ):
        raise ValueError("expanded panel has an unexpected population or fitting policy")
    base, base_train_hashes = _read_base_package()
    provenance = {
        row["execution_id"]: row for row in panel_manifest["execution_provenance"]
    }
    train_ids = sorted(
        row["execution_id"]
        for row in panel_manifest["execution_provenance"]
        if row["split"] == "train" and row["role"] == "study"
    )
    validation_control = [
        row for row in panel_manifest["execution_provenance"]
        if row["split"] in {"validation", "control"}
    ]
    if len(train_ids) != 11 or len(validation_control) != 11:
        raise ValueError("expanded source provenance has unexpected split sizes")
    for run_id in train_ids:
        if provenance[run_id]["raw_sha256"] != base_train_hashes.get(run_id):
            raise ValueError(
                f"expanded D1 TRAIN raw source identity differs from the existing package: {run_id}"
            )

    hashes: dict[str, str] = {}
    campaign_rows = []
    raw_hashes = {}
    for item in validation_control:
        run_id = item["execution_id"]
        campaign_rows.append({
            "cell_id": run_id,
            "split": item["split"],
            "role": item["role"],
            "scenario": item["scenario"],
            "seed": item.get("seed"),
            "load_multiplier": item.get("load_multiplier"),
        })
        for name in RAW_FILES:
            relative = (
                Path("dataset") / CAMPAIGN_ROOT.name / run_id / name
            ).as_posix()
            source = CAMPAIGN_ROOT / run_id / name
            expected = item["raw_sha256"].get(name)
            if expected is None or _sha256(source).lower() != str(expected).lower():
                raise ValueError(f"source provenance mismatch: {run_id}/{name}")
            _add_file(source, relative, stage, hashes)
            raw_hashes[relative] = _sha256(stage / Path(relative))

    campaign_relative = (
        Path("dataset") / CAMPAIGN_ROOT.name / "expanded_campaign_order.json"
    ).as_posix()
    campaign_path = stage / Path(campaign_relative)
    campaign_path.parent.mkdir(parents=True, exist_ok=True)
    campaign_path.write_text(
        json.dumps({
            "schema": "d1-validation-control-source-manifest-v1",
            "executions": campaign_rows,
        }, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    hashes[campaign_relative] = _sha256(campaign_path)

    for name in PANEL_FILES:
        source = PANEL_ROOT / name
        relative = (Path("fixed_step_expanded_dev_v1") / name).as_posix()
        expected = panel_manifest["generated_file_sha256"].get(name)
        if expected is not None and _sha256(source).lower() != str(expected).lower():
            raise ValueError(f"generated panel hash mismatch: {name}")
        _add_file(source, relative, stage, hashes)
    _add_bytes(
        b'"""Self-contained Kaggle research modules."""\n',
        "research/__init__.py",
        stage,
        hashes,
    )
    for relative in CODE_FILES:
        _add_file(ROOT / Path(relative), relative, stage, hashes)
    d2_reference = _add_d2_reference(stage, hashes)

    manifest = {
        "schema": "kaggle-thesis-kienle-expanded-dynamics-v2",
        "dataset_policy": {
            "primary_fit_population": "D1 TRAIN study + historical D1 VALIDATION study",
            "primary_execution_count": 19,
            "primary_train_execution_ids": train_ids,
            "validation_execution_count": 8,
            "control_execution_count": 3,
            "control_role": "separate descriptive reference, excluded from fitting",
            "test_or_test_raw_payloads_included": False,
            "sealed_TEST_opened": False,
            "historical_validation_is_independent_confirmation": False,
            "p2_registry_modified": False,
            "PPO_source_or_artifacts_included": False,
            "model_fitting_performed_during_packaging": False,
        },
        "base_d1_train_additions_v2": {
            "required_from_existing_dataset_version": True,
            "package_manifest_sha256": base["package_manifest_sha256"],
            "panel_manifest_sha256": base["panel_manifest_sha256"],
            "permitted_train_execution_ids": train_ids,
        },
        "source_policy": {
            "validation_control_raw_file_count": len(validation_control) * len(RAW_FILES),
            "raw_files_per_validation_or_control_execution": list(RAW_FILES),
            "raw_sha256": dict(sorted(raw_hashes.items())),
            "full_expanded_panel_manifest_sha256": _sha256(panel_manifest_path),
        },
        "panel_files": list(PANEL_FILES),
        "code_files": list(CODE_FILES),
        "d2_development_reference": d2_reference,
        "file_count_excluding_this_manifest": len(hashes),
        "files_sha256": dict(sorted(hashes.items())),
    }
    (stage / "package_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def package(output: Path, overwrite: bool = False) -> dict:
    output = output.resolve()
    if output.exists() and not overwrite:
        raise FileExistsError(f"refusing to overwrite existing package: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="expanded-dynamics-package-") as name:
        stage = Path(name)
        manifest = _stage(stage)
        temporary = output.with_suffix(output.suffix + ".tmp")
        if temporary.exists():
            raise FileExistsError(temporary)
        try:
            with zipfile.ZipFile(
                temporary,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=6,
            ) as archive:
                for path in sorted(stage.rglob("*")):
                    if path.is_file():
                        archive.write(path, path.relative_to(stage).as_posix())
            os.replace(temporary, output)
        finally:
            if temporary.exists():
                temporary.unlink()
    return {
        "output": str(output),
        "sha256": _sha256(output),
        "size_bytes": output.stat().st_size,
        "validation_control_raw_files": manifest["source_policy"][
            "validation_control_raw_file_count"
        ],
        "files": manifest["file_count_excluding_this_manifest"],
        "sealed_TEST_opened": False,
        "model_fitting_performed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(package(args.output, args.overwrite), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
