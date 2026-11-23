#!/usr/bin/env python3
"""Find scheduled D1 study hold comparisons using complete registered timelines."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import pandas as pd


def scheduled_vectors(meta: dict, boundary: int) -> tuple[dict, dict]:
    before = dict(meta["profiling"]["replicas"])
    after = before
    schedule = meta["replica_schedule"]
    times = [entry["at_sec"] for entry in schedule]
    if times != sorted(set(times)):
        raise ValueError("replica schedule is not strictly ordered")
    for event in schedule:
        target = event["replicas"]
        if set(target) != set(before):
            raise ValueError("replica schedule vector is incomplete")
        if event["at_sec"] < boundary:
            before = dict(target)
            after = before
        elif event["at_sec"] == boundary:
            after = dict(target)
            break
        else:
            break
    return before, after


def find_opportunities(executions: pd.DataFrame, metadata: dict) -> list[dict]:
    study = executions[(executions.role == "study")
                       & executions.split.isin(["train", "validation"])]
    if study.execution_id.duplicated().any():
        raise ValueError("duplicate execution ID")
    if set(study.execution_id) - set(metadata):
        raise ValueError("missing registered study schedule")
    rows = []
    for _, treated in study.iterrows():
        treatment_meta = metadata[treated.execution_id]
        for event in treatment_meta["replica_schedule"]:
            boundary = event["at_sec"]
            before, after = scheduled_vectors(treatment_meta, boundary)
            if before == after:
                continue
            for _, control in study[
                (study.workload_trace_group == treated.workload_trace_group)
                & (study.execution_id != treated.execution_id)
            ].iterrows():
                control_before, control_after = scheduled_vectors(
                    metadata[control.execution_id], boundary
                )
                if before == control_before and control_before == control_after:
                    rows.append({
                        "trace_group": treated.workload_trace_group,
                        "treatment_execution": treated.execution_id,
                        "hold_execution": control.execution_id,
                        "planned_sec": boundary,
                        "pretreatment_desired_vector": before,
                        "treatment_target_vector": after,
                        "status": "PLANNED_CANDIDATE_ONLY",
                        "limitations": (
                            "Not validated against actual commands, READY/physical inventory, "
                            "carryover, arrivals or outcomes; no causal claim."
                        ),
                    })
    return rows


def run(expanded: Path, train: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError(output)
    with zipfile.ZipFile(expanded) as first, zipfile.ZipFile(train) as second:
        first_manifest = json.loads(first.read("package_manifest.json"))
        second_manifest_bytes = second.read("package_manifest.json")
        expected = first_manifest["base_d1_train_additions_v2"]["package_manifest_sha256"]
        if hashlib.sha256(second_manifest_bytes).hexdigest() != expected:
            raise ValueError("TRAIN package manifest differs from expanded package contract")
        manifests = [first_manifest, json.loads(second_manifest_bytes)]
        executions_name = "fixed_step_expanded_dev_v1/execution_summary.csv"
        data = first.read(executions_name)
        if hashlib.sha256(data).hexdigest() != first_manifest["files_sha256"][executions_name]:
            raise ValueError("execution summary hash mismatch")
        import io
        executions = pd.read_csv(io.BytesIO(data))
        allowed = set(executions.loc[
            (executions.role == "study") & executions.split.isin(["train", "validation"]),
            "execution_id",
        ])
        metadata = {}
        for archive, manifest in zip((first, second), manifests):
            for name in archive.namelist():
                parts = name.split("/")
                if not name.endswith("/meta.json") or len(parts) < 3 or parts[-2] not in allowed:
                    continue
                raw = archive.read(name)
                if hashlib.sha256(raw).hexdigest() != manifest["files_sha256"][name]:
                    raise ValueError(f"metadata hash mismatch: {name}")
                meta = json.loads(raw)
                if meta["run_id"] != parts[-2] or meta["run_id"] in metadata:
                    raise ValueError("duplicate or inconsistent metadata identity")
                metadata[meta["run_id"]] = meta
    opportunities = find_opportunities(executions, metadata)
    study = executions[(executions.role == "study")
                       & executions.split.isin(["train", "validation"])]
    report = {
        "schema": "d1-scheduled-hold-opportunities-v1",
        "study_execution_count": len(study),
        "study_trace_group_count": int(study.workload_trace_group.nunique()),
        "planned_candidate_count": len(opportunities),
        "candidates": opportunities,
        "status": "DESCRIPTIVE_NOT_CAUSAL",
        "sealed_TEST_opened": False,
        "scope": "Full planned schedules, exact workload group and entire pretreatment desired vector.",
        "limitations": "Zero candidates applies only to this strict design; observed effects and causal absence are not proven.",
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expanded-package", type=Path, required=True)
    parser.add_argument("--train-package", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.expanded_package, args.train_package, args.output), indent=2))
