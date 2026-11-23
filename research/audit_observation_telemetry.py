#!/usr/bin/env python3
"""Audit observed development telemetry without opening TEST or fitting models."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from control_oriented_simulator import SERVICES, SERVICE_EDGES

D1_SHA = "c0a2274dd1242f842ea7366a226ce82d7d00e2b2c5de7760fa98c67bf112b7ee"
V5_SHA = "f536a5a6ef58ebe55b633e381e0a3d24270f4e95842f5be54958dbe538ac8951"
D2_SHA = "283259df827cfc5f6be29fb944e9cdfa26927ae899ba71b5f99b5dff9dbdff86"
NODE_FIELDS = ("cpu_cores", "mem_bytes", "net_rx_bps", "net_tx_bps", "replicas")
SERVICE_FIELDS = ("request_count", "latency_p50_ms", "latency_p95_ms")
EDGE_FIELDS = ("call_count", "latency_p95_ms")


def read_csv(data, keys, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if not set(keys + fields) <= set(reader.fieldnames or ()):
        raise ValueError("telemetry schema incomplete")
    values = {}
    for row in reader:
        identity = tuple(row[key] for key in keys)
        if not all(identity) or identity in values:
            raise ValueError("missing or duplicate telemetry identity")
        selected = {}
        for field in fields:
            value = row[field]
            if value != "":
                number = float(value)
                if not math.isfinite(number) or number < 0:
                    raise ValueError(f"invalid telemetry field {field}")
                selected[field] = number
        values[identity] = selected
    return values


def audit_run(archive, prefix, hashes=None):
    def content(name):
        member = prefix + "/" + name
        payload = archive.read(member)
        if hashes is not None and hashlib.sha256(payload).hexdigest() != hashes[member]:
            raise ValueError("D1 member hash mismatch: " + member)
        return payload

    report = json.loads(content("collect_report.json"))
    start, end, step = report["start"], report["end"], report["step"]
    if type(step) is not int or step <= 0 or end < start:
        raise ValueError("invalid collector time grid")
    stamps = [str(ts) for ts in range(start, end + 1, step)]
    node = read_csv(content("node_metrics.csv"), ("timestamp", "service"), NODE_FIELDS)
    service = read_csv(content("service_metrics.csv"), ("timestamp", "service"), SERVICE_FIELDS)
    edges = read_csv(content("edge_metrics.csv"), ("timestamp", "source", "target"), EDGE_FIELDS)
    service_counts = {}
    for name in SERVICES:
        service_counts[name] = {
            field: sum(field in node.get((t, name), {}) for t in stamps)
            for field in NODE_FIELDS
        }
        service_counts[name].update({
            "span_" + field: sum(field in service.get((t, name), {}) for t in stamps)
            for field in SERVICE_FIELDS
        })
    edge_counts = {}
    for source, target in SERVICE_EDGES:
        edge_counts[source + "->" + target] = {
            field: sum(field in edges.get((t, source, target), {}) for t in stamps)
            for field in EDGE_FIELDS
        }
        edge_counts[source + "->" + target]["ratio_denominator_positive"] = sum(
            "call_count" in edges.get((t, source, target), {})
            and service.get((t, source), {}).get("request_count", 0) > 0 for t in stamps)
    return {
        "execution": prefix.split("/")[-1], "step_sec": step, "expected_bins": len(stamps),
        "node_and_service_finite_values": service_counts,
        "edge_finite_values": edge_counts,
        "jaeger_failed_queries": report.get("jaeger_failed_queries"),
        "jaeger_truncated_windows": report.get("jaeger_truncated_windows"),
        "prometheus_query_failures": report.get("prometheus_query_failures"),
    }


def audit(d1_path, v5_path, d2_path):
    for path, digest in ((d1_path, D1_SHA), (v5_path, V5_SHA), (d2_path, D2_SHA)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"archive hash mismatch: {path}")
    with zipfile.ZipFile(d1_path) as archive:
        manifest = json.loads(archive.read("package_manifest.json"))
        policy = manifest["dataset_policy"]
        if (policy["permitted_split"] != "D1 TRAIN" or policy["permitted_role"] != "study"
                or policy["validation_or_test_raw_payloads_included"] is not False):
            raise ValueError("D1 source is not TRAIN-only")
        names = archive.namelist()
        runs = []
        for execution in policy["execution_ids"]:
            suffix = "/" + execution + "/collect_report.json"
            matched = [name for name in names if name.endswith(suffix)]
            if len(matched) != 1:
                raise ValueError("D1 execution identity ambiguous")
            runs.append(audit_run(archive, matched[0].rsplit("/", 1)[0], manifest["files_sha256"]))
    with zipfile.ZipFile(v5_path) as archive:
        reports = [name for name in archive.namelist() if "/arm-" in name and name.endswith("/collect_report.json")]
        if len(reports) != 4:
            raise ValueError("v5 requires four identified arms")
        v5 = [audit_run(archive, name.rsplit("/", 1)[0]) for name in sorted(reports)]
    with zipfile.ZipFile(d2_path) as archive:
        manifest = json.loads(archive.read("archive_manifest.json"))
        members = {entry["path"]: entry["sha256"] for entry in manifest}
        d2 = []
        for name in sorted(n for n in members if n.endswith("/jaeger_server_spans.csv")):
            data = archive.read(name)
            if hashlib.sha256(data).hexdigest() != members[name]:
                raise ValueError("D2 span hash mismatch")
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
            if not {"timestamp", "bucket_timestamp", "service", "latency_ms", "trace_id", "span_id"} <= set(reader.fieldnames or ()):
                raise ValueError("D2 span schema incomplete")
            counts, buckets, seen = Counter(), set(), set()
            for row in reader:
                identity = (row["trace_id"], row["span_id"])
                stamp, latency = float(row["timestamp"]), float(row["latency_ms"])
                if (not all(identity) or identity in seen or not math.isfinite(stamp)
                        or not math.isfinite(latency) or latency < 0):
                    raise ValueError("invalid or duplicate D2 span")
                seen.add(identity)
                counts[row["service"]] += 1
                buckets.add((row["bucket_timestamp"], row["service"]))
            edge_name = name.rsplit("/", 1)[0] + "/edge_metrics.csv"
            edge_data = archive.read(edge_name)
            if hashlib.sha256(edge_data).hexdigest() != members[edge_name]:
                raise ValueError("D2 edge hash mismatch")
            edges = read_csv(edge_data, ("timestamp", "source", "target"), EDGE_FIELDS)
            d2.append({"execution": name.split("/")[0], "span_counts_by_service": dict(counts),
                       "distinct_sampled_service_buckets": len(buckets),
                       "edge_rows_with_p95": sum("latency_p95_ms" in row for row in edges.values())})
    return {
        "schema": "observation-telemetry-development-audit-v1",
        "sealed_test_accessed": False, "model_fitting_performed": False,
        "d1_train_archive_sha256": D1_SHA, "v5_archive_sha256": V5_SHA,
        "d2_archive_sha256": D2_SHA, "d1_train": runs, "v5_development_only": v5,
        "d2_development_only": d2,
        "interpretation": (
            "Presence is not query success, sample adequacy, causal support or simulator generation. "
            "Missing span/edge rows are not measured zero. V5 five-second percentiles cannot be "
            "aggregated into exact ten-second edge percentiles from quantiles alone."
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--d1", type=Path, required=True)
    parser.add_argument("--v5", type=Path, required=True)
    parser.add_argument("--d2", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.d1, args.v5, args.d2)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
