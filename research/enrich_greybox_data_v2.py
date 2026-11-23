#!/usr/bin/env python3
"""Reconcile D1 TRAIN request cohorts from verified raw artifacts; no model fitting."""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path


def build(source: Path, raw_zip: Path, output: Path) -> dict:
    data = source / "d1_aligned_30s.jsonl"
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(data.read_bytes()).hexdigest() != manifest["aligned_sha256"]:
        raise ValueError("aligned source hash mismatch")
    rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line]
    grouped = {}
    for row in rows:
        if row["fit_eligible"]:
            if row["split"] != "train" or row["role"] != "study":
                raise ValueError("unauthorized fit population")
            grouped.setdefault(row["execution_id"], []).append(row)
    with zipfile.ZipFile(raw_zip) as archive:
        package = json.loads(archive.read("package_manifest.json"))
        policy = package["dataset_policy"]
        if (policy["permitted_split"] != "D1 TRAIN" or policy["permitted_role"] != "study"
                or policy["validation_or_test_raw_payloads_included"] is not False
                or set(policy["execution_ids"]) != set(grouped)):
            raise ValueError("raw package is not the authorized D1 TRAIN set")
        for execution, windows in grouped.items():
            windows.sort(key=lambda item: item["start_epoch"])
            starts = [row["start_epoch"] for row in windows]
            bins = [{"starts": 0, "http": 0, "transport": 0, "unfinished": 0,
                     "start_slo": 0, "completion_slo": 0, "completion_count": 0}
                    for _ in windows]
            member = f"dataset/digital-twin-calibration-v2-official-v6-2-rsync/{execution}/client_requests.csv"
            payload = archive.read(member)
            if hashlib.sha256(payload).hexdigest() != package["files_sha256"][member]:
                raise ValueError(f"raw request hash mismatch: {execution}")
            seen = set()
            for request in csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline="")):
                identity = request["request_id"]
                if not identity or identity in seen:
                    raise ValueError(f"duplicate request identity: {execution}")
                seen.add(identity)
                start = float(request["t_start"])
                index = bisect.bisect_right(starts, start) - 1
                if index < 0 or start >= windows[index]["end_epoch"]:
                    continue
                end = float(request["t_end"]) if request["t_end"] else None
                censored = float(request["censored_at"]) if request["censored_at"] else None
                latency = float(request["latency_ms"]) if request["latency_ms"] else None
                status = float(request["status"]) if request["status"] else None
                completed = end is not None and (censored is None or end < censored)
                bucket = bins[index]
                bucket["starts"] += 1
                http = status is not None and status >= 400
                bucket["http"] += int(http)
                bucket["transport"] += int(bool(request["error"].strip()) and not http)
                bucket["unfinished"] += int(not completed)
                if completed and latency is not None:
                    bucket["start_slo"] += int(latency > 500)
                    end_index = bisect.bisect_right(starts, end) - 1
                    if 0 <= end_index < len(windows) and end < windows[end_index]["end_epoch"]:
                        bins[end_index]["completion_count"] += 1
                        bins[end_index]["completion_slo"] += int(latency > 500)
            for row, counts in zip(windows, bins):
                outcome = row["outcome"]
                if (counts["starts"], counts["http"], counts["transport"], counts["unfinished"]) != (
                    outcome["operation_starts"], outcome["http_errors"],
                    outcome["transport_errors"], outcome["unfinished_starts"]
                ):
                    raise ValueError(f"raw start-cohort mismatch: {execution} {row['start_epoch']}")
                outcome["slo_500ms_start"] = {
                    "violations_observed": counts["start_slo"], "starts": counts["starts"],
                    "unfinished": counts["unfinished"],
                    "fraction": counts["start_slo"] / counts["starts"]
                    if counts["starts"] and not counts["unfinished"] else None,
                }
                outcome["slo_500ms_completion"] = {
                    "violations": counts["completion_slo"], "completions_with_latency": counts["completion_count"],
                    "fraction": counts["completion_slo"] / counts["completion_count"]
                    if counts["completion_count"] else None,
                }
    output.mkdir(parents=True, exist_ok=False)
    target = output / "d1_aligned_30s_v2.jsonl"
    with target.open("x", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")
    result = {
        "schema": "d1-aligned-performance-data-v2", "records": len(rows),
        "fit_records": sum(row["fit_eligible"] for row in rows),
        "fit_trace_groups": len({row["trace_group"] for row in rows if row["fit_eligible"]}),
        "aligned_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "source_aligned_sha256": manifest["aligned_sha256"],
        "raw_train_package_sha256": hashlib.sha256(raw_zip.read_bytes()).hexdigest(),
        "slo_threshold_ms": 500, "slo_threshold_role": "thesis analysis threshold, not inferred from raw metadata",
        "cohorts": "start and completion stored separately; validation/control remain unavailable",
        "sealed_test_accessed": False, "model_fitting_performed": False,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--raw-train-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.raw_train_zip, args.output), indent=2))
