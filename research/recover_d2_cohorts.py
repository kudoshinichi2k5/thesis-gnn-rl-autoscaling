#!/usr/bin/env python3
"""Reconcile D2 raw request start/completion cohorts; diagnostic only."""
import argparse
import bisect
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path


def build(panel: Path, provenance: Path, raw_zip: Path, output: Path):
    source = json.loads(provenance.read_text(encoding="utf-8"))
    if hashlib.sha256(panel.read_bytes()).hexdigest() != source["output_sha256"][panel.name]:
        raise ValueError("D2 development panel hash mismatch")
    with panel.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    grouped = {}
    for row in rows:
        grouped.setdefault(row["run_id"], []).append(row)
    results = []
    with zipfile.ZipFile(raw_zip) as archive:
        for run, windows in grouped.items():
            windows.sort(key=lambda row: float(row["window_start_epoch"]))
            starts = [float(row["window_start_epoch"]) for row in windows]
            bins = [{"start_count": 0, "start_errors": 0, "start_unfinished": 0,
                     "start_latency_count": 0, "start_slo_500": 0,
                     "completion_count": 0, "completion_latency_count": 0,
                     "completion_errors": 0, "completion_slo_500": 0} for _ in windows]
            member = f"{run}/client_requests.csv"
            for request in csv.DictReader(io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="")):
                start = float(request["t_start"])
                end = float(request["t_end"]) if request["t_end"] else None
                censored = float(request["censored_at"]) if request["censored_at"] else None
                latency = float(request["latency_ms"]) if request["latency_ms"] else None
                status = float(request["status"]) if request["status"] else None
                completed = end is not None and (censored is None or end < censored)
                error = bool(request["error"].strip()) or (status is not None and status >= 400)
                index = bisect.bisect_right(starts, start) - 1
                if 0 <= index < len(windows) and start < float(windows[index]["window_end_epoch"]):
                    bins[index]["start_count"] += 1
                    bins[index]["start_errors"] += int(error)
                    bins[index]["start_unfinished"] += int(not completed)
                    if completed and latency is not None:
                        bins[index]["start_latency_count"] += 1
                        bins[index]["start_slo_500"] += int(latency > 500)
                if completed:
                    index = bisect.bisect_right(starts, end) - 1
                    if 0 <= index < len(windows) and end < float(windows[index]["window_end_epoch"]):
                        bins[index]["completion_count"] += 1
                        bins[index]["completion_errors"] += int(error)
                        if latency is not None:
                            bins[index]["completion_latency_count"] += 1
                            bins[index]["completion_slo_500"] += int(latency > 500)
            for window, counts in zip(windows, bins):
                counts["panel_completion_count"] = int(window["client_completions"])
                counts["panel_completion_errors"] = int(window["client_errors"])
                counts.update(run_id=run, window_start_epoch=float(window["window_start_epoch"]),
                              window_end_epoch=float(window["window_end_epoch"]))
                results.append(counts)
    report = {"schema": "d2-request-cohorts-development-v1",
              "raw_archive_sha256": hashlib.sha256(raw_zip.read_bytes()).hexdigest(),
              "panel_sha256": hashlib.sha256(panel.read_bytes()).hexdigest(),
              "slo_ms": 500, "source_role": "diagnostic only; not independent validation or fit",
              "completion_count_matches": sum(r["completion_count"] == r["panel_completion_count"] for r in results),
              "completion_error_matches": sum(r["completion_errors"] == r["panel_completion_errors"] for r in results),
              "windows": results}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--raw-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.panel, args.provenance, args.raw_zip, args.output)
    print(json.dumps({k: v for k, v in result.items() if k != "windows"}, indent=2))
