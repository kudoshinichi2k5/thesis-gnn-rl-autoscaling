"""Build raw v2 feature coverage and masked 18-bin tensors from D1 evidence.

The coverage path uses only the versioned D1 TRAIN ZIP and an explicitly
provided VALID directory. It keeps missing rows as missing; the historical
forecast_data zero-fill path is reported separately and is never relabeled as
physical observation. Tensor writing requires numpy and is intentionally
separate from the stdlib coverage report.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path
from typing import Iterable

SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
    "redis-cart", "shippingservice",
)
EDGES = (
    ("frontend", "productcatalogservice"), ("frontend", "currencyservice"),
    ("frontend", "cartservice"), ("frontend", "recommendationservice"),
    ("frontend", "shippingservice"), ("frontend", "checkoutservice"),
    ("frontend", "adservice"), ("recommendationservice", "productcatalogservice"),
    ("checkoutservice", "paymentservice"), ("checkoutservice", "productcatalogservice"),
    ("checkoutservice", "shippingservice"), ("checkoutservice", "emailservice"),
    ("checkoutservice", "currencyservice"), ("checkoutservice", "cartservice"),
    ("cartservice", "redis-cart"),
)
NODE_FEATURES = ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms", "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas")
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")


def _csv(raw: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="strict"))))


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_v6_archive(path: str | Path) -> dict:
    path = Path(path)
    archive_sha = _sha(path.read_bytes())
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("package_manifest.json"))
        if manifest.get("schema") != "kaggle-d1-train-only-package-v6-replay":
            raise ValueError("not the v6 TRAIN-only schema")
        policy = manifest.get("dataset_policy", {})
        if policy.get("sealed_test_payloads_included") is not False or policy.get("validation_or_test_raw_payloads_included") is not False:
            raise ValueError("unsafe v6 package policy")
        hashes = manifest.get("files_sha256", {})
        if len(hashes) != 234 or set(z.namelist()) != set(hashes) | {"package_manifest.json"}:
            raise ValueError("v6 manifest inventory mismatch")
        mismatches = []
        for name, expected in hashes.items():
            actual = _sha(z.read(name))
            if actual != expected:
                mismatches.append(name)
        if mismatches:
            raise ValueError("v6 member SHA mismatch: " + ",".join(mismatches[:5]))
        return {"path": str(path), "archive_sha256": archive_sha, "manifest_sha256": _sha(z.read("package_manifest.json")), "execution_ids": list(policy.get("execution_ids", [])), "file_count": len(hashes), "sealed_test_included": False}


def _run_summary(run_id: str, service_rows: list[dict], edge_rows: list[dict], node_rows: list[dict]) -> tuple[dict, list[dict], list[dict]]:
    node_ts = sorted({int(float(r["timestamp"])) for r in node_rows})
    service_keys = {(int(float(r["timestamp"])), r["service"]) for r in service_rows}
    edge_keys = {(int(float(r["timestamp"])), r["source"], r["target"]) for r in edge_rows}
    node_keys = {(int(float(r["timestamp"])), r["service"]) for r in node_rows}
    expected_node = len(node_ts) * len(SERVICES)
    expected_edge = len(node_ts) * len(EDGES)
    service_table = []
    for service in SERVICES:
        observed = sum((ts, service) in service_keys for ts in node_ts)
        node_observed = sum((ts, service) in node_keys for ts in node_ts)
        service_table.append({"run_id": run_id, "service": service, "time_bins": len(node_ts), "service_rows": observed, "service_coverage": observed / max(1, len(node_ts)), "node_rows": node_observed, "node_coverage": node_observed / max(1, len(node_ts)), "service_span_missing_rows": len(node_ts) - observed})
    edge_table = []
    for source, target in EDGES:
        observed = sum((ts, source, target) in edge_keys for ts in node_ts)
        edge_table.append({"run_id": run_id, "source": source, "target": target, "time_bins": len(node_ts), "edge_rows": observed, "edge_coverage": observed / max(1, len(node_ts)), "edge_missing_rows": len(node_ts) - observed})
    service_feature_support = {
        "rps_in": len(service_keys), "latency_p50_ms": sum("latency_p50_ms" in r and r["latency_p50_ms"] != "" for r in service_rows),
        "latency_p95_ms": sum("latency_p95_ms" in r and r["latency_p95_ms"] != "" for r in service_rows),
    }
    node_feature_support = {name: len(node_keys) for name in ("cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas")}
    edge_feature_support = {"call_rate": len(edge_keys), "call_ratio": len(edge_keys), "edge_latency_p95_ms": sum("latency_p95_ms" in r and r["latency_p95_ms"] != "" for r in edge_rows)}
    summary = {"run_id": run_id, "time_bins": len(node_ts), "expected_node_rows": expected_node, "observed_node_rows": len(node_keys), "node_grid_coverage": len(node_keys) / max(1, expected_node), "expected_edge_rows": expected_edge, "observed_edge_rows": len(edge_keys), "edge_grid_coverage": len(edge_keys) / max(1, expected_edge), "service_feature_support_rows": service_feature_support, "node_feature_support_rows": node_feature_support, "edge_feature_support_rows": edge_feature_support, "redis_cart_service_rows": sum((ts, "redis-cart") in service_keys for ts in node_ts), "cart_to_redis_edge_rows": sum((ts, "cartservice", "redis-cart") in edge_keys for ts in node_ts), "historical_zero_fill_is_physical_observation": False}
    return summary, service_table, edge_table


def _members_for_run(root: str, run_id: str) -> dict[str, str]:
    return {f: f"{root}/{run_id}/{f}" for f in ("meta.json", "service_metrics.csv", "edge_metrics.csv", "node_metrics.csv")}


def build_train_coverage(archive_path: str | Path, output_dir: str | Path) -> dict:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    verified = verify_v6_archive(archive_path)
    root = "dataset/digital-twin-calibration-v2-official-v6-2-rsync"
    summaries, services, edges = [], [], []
    with zipfile.ZipFile(archive_path) as z:
        for run_id in verified["execution_ids"]:
            members = _members_for_run(root, run_id)
            meta = json.loads(z.read(members["meta.json"]))
            if str(meta.get("split", "train")).lower() not in {"train", "d1 train"} or str(meta.get("role", "study")).lower() != "study":
                raise ValueError(f"non-TRAIN run in v6 package: {run_id}")
            summary, service_table, edge_table = _run_summary(run_id, _csv(z.read(members["service_metrics.csv"])), _csv(z.read(members["edge_metrics.csv"])), _csv(z.read(members["node_metrics.csv"])))
            summaries.append(summary); services.extend(service_table); edges.extend(edge_table)
    (output / "v6_manifest_verified.json").write_text(json.dumps(verified, indent=2), encoding="utf-8")
    (output / "train_coverage_report.json").write_text(json.dumps({"schema": "gd073-d1-train-v2-coverage-v1", "split": "D1 TRAIN", "runs": summaries, "aggregate": {"run_count": len(summaries), "node_rows": sum(x["observed_node_rows"] for x in summaries), "expected_node_rows": sum(x["expected_node_rows"] for x in summaries), "edge_rows": sum(x["observed_edge_rows"] for x in summaries), "expected_edge_rows": sum(x["expected_edge_rows"] for x in summaries), "redis_cart_service_rows": sum(x["redis_cart_service_rows"] for x in summaries), "cart_to_redis_edge_rows": sum(x["cart_to_redis_edge_rows"] for x in summaries), "historical_zero_fill_is_physical_observation": False}}, indent=2), encoding="utf-8")
    for name, rows in (("train_service_identity_coverage.csv", services), ("train_edge_identity_coverage.csv", edges)):
        fields = list(rows[0]) if rows else []
        with (output / name).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    return verified


def build_directory_coverage(run_dir: str | Path, output_dir: str | Path, *, split: str = "D1 VALID") -> dict:
    """Summarize one separately authorized raw run without fitting anything."""
    run_dir, output = Path(run_dir), Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8-sig"))
    declared = str(meta.get("profiling", {}).get("split", meta.get("split", ""))).lower()
    if split.lower() not in {declared, "validation", "d1 valid"}:
        raise ValueError(f"run metadata is not {split}: {declared}")
    summary, service_table, edge_table = _run_summary(str(meta.get("run_id", run_dir.name)), _csv((run_dir / "service_metrics.csv").read_bytes()), _csv((run_dir / "edge_metrics.csv").read_bytes()), _csv((run_dir / "node_metrics.csv").read_bytes()))
    report = {"schema": "gd073-separate-valid-v2-coverage-v1", "split": split, "run_id": meta.get("run_id", run_dir.name), "meta_sha256": _sha((run_dir / "meta.json").read_bytes()), "summary": summary, "fit_performed": False, "sealed_test_accessed": False}
    (output / "valid_coverage_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, rows in (("valid_service_identity_coverage.csv", service_table), ("valid_edge_identity_coverage.csv", edge_table)):
        fields = list(rows[0]) if rows else []
        with (output / name).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    return report


def build_windows_numpy(rows_by_run: Iterable[dict], *, output_path: str | Path, window: int = 18) -> None:
    """Write raw v2 arrays and explicit masks; requires numpy at execution time.

    `rows_by_run` must contain aligned `timestamp`, `node` and `edge` matrices.
    No fill is performed. A window is emitted only with the corresponding mask.
    """
    import numpy as np
    nodes, edges, node_masks, edge_masks, timestamps, run_ids = [], [], [], [], [], []
    for run in rows_by_run:
        node = np.asarray(run["node"], dtype=np.float32); edge = np.asarray(run["edge"], dtype=np.float32)
        nm = np.asarray(run["node_mask"], dtype=bool); em = np.asarray(run["edge_mask"], dtype=bool)
        ts = np.asarray(run["timestamp"], dtype=np.float64)
        if node.ndim != 3 or node.shape[1:] != (11, 10) or edge.shape[1:] != (15, 3) or nm.shape != node.shape or em.shape != edge.shape or len(ts) != len(node):
            raise ValueError("aligned v2 run shape/mask mismatch")
        if not np.all(np.diff(ts) == 10):
            raise ValueError("v2 timestamps are not consecutive 10-second bins")
        for start in range(len(node) - window + 1):
            sl = slice(start, start + window); nodes.append(node[sl]); edges.append(edge[sl]); node_masks.append(nm[sl]); edge_masks.append(em[sl]); timestamps.append(ts[sl]); run_ids.append(run["run_id"])
    np.savez_compressed(output_path, node=np.asarray(nodes), edge=np.asarray(edges), node_mask=np.asarray(node_masks), edge_mask=np.asarray(edge_masks), timestamp=np.asarray(timestamps), run_id=np.asarray(run_ids))


def _raw_bin_records(run_id: str, service_rows: list[dict], edge_rows: list[dict], node_rows: list[dict], *, split: str) -> list[dict]:
    services = {s: {} for s in SERVICES}
    nodes = {s: {} for s in SERVICES}
    edges = {e: {} for e in EDGES}
    timestamps = sorted({int(float(r["timestamp"])) for r in node_rows})
    for row in service_rows:
        services.setdefault(row["service"], {})[int(float(row["timestamp"]))] = row
    for row in node_rows:
        nodes.setdefault(row["service"], {})[int(float(row["timestamp"]))] = row
    for row in edge_rows:
        key = (row["source"], row["target"])
        if key in edges:
            edges[key][int(float(row["timestamp"]))] = row
    previous_rps = {s: None for s in SERVICES}
    records = []
    for timestamp in timestamps:
        node, node_mask, node_source = [], [], []
        service_rps = {}
        for service in SERVICES:
            sr = services[service].get(timestamp); nr = nodes[service].get(timestamp)
            if sr is not None:
                rps = float(sr["request_count"]) / 10.0; service_rps[service] = rps
                delta = None if previous_rps[service] is None else rps - previous_rps[service]
                p50 = float(sr["latency_p50_ms"]); p95 = float(sr["latency_p95_ms"])
            else:
                rps = delta = p50 = p95 = None
            if nr is not None:
                replicas = float(nr["replicas"]); cpu = float(nr["cpu_cores"]); mem = float(nr["mem_bytes"]) / (1024.0 * 1024.0); rx = float(nr["net_rx_bps"]) / 1024.0; tx = float(nr["net_tx_bps"]) / 1024.0
            else:
                replicas = cpu = mem = rx = tx = None
            values = [rps, delta, None if rps is None or replicas is None else rps / max(replicas, 1.0), p50, p95, cpu, mem, rx, tx, replicas]
            node.append(values); node_mask.append([v is not None for v in values]); node_source.append({"service_metrics": sr is not None, "node_metrics": nr is not None})
            if rps is not None: previous_rps[service] = rps
        edge, edge_mask, edge_source = [], [], []
        for source, target in EDGES:
            er = edges[(source, target)].get(timestamp)
            if er is None:
                values = [None, None, None]; edge_source.append(False)
            else:
                rate = float(er["call_count"]) / 10.0; caller = service_rps.get(source)
                values = [rate, None if caller is None or caller <= 0 else rate / caller, float(er["latency_p95_ms"])]
                edge_source.append(True)
            edge.append(values); edge_mask.append([v is not None for v in values])
        records.append({"run_id": run_id, "split": split, "timestamp": timestamp, "node": node, "edge": edge, "node_mask": node_mask, "edge_mask": edge_mask, "provenance": {"node": node_source, "edge": edge_source, "bin_is_causal": True, "bin_seconds": 10, "historical_zero_fill_baseline": False}})
    return records


def write_raw_bins_jsonl(records: Iterable[dict], output_path: str | Path) -> dict:
    output_path = Path(output_path); output_path.parent.mkdir(parents=True, exist_ok=True); count = 0; complete = 0
    with output_path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n"); count += 1
            complete += int(all(all(row) for row in record["node_mask"]) and all(all(row) for row in record["edge_mask"]))
    return {"path": str(output_path), "bins": count, "complete_bins": complete, "missing_bins": count - complete, "numeric_arrays": True, "masks": True, "numpy_npz_export": False}


def write_train_raw_bins(archive_path: str | Path, output_dir: str | Path) -> list[dict]:
    verified = verify_v6_archive(archive_path); root = "dataset/digital-twin-calibration-v2-official-v6-2-rsync"; output = Path(output_dir); output.mkdir(parents=True, exist_ok=True); reports = []
    with zipfile.ZipFile(archive_path) as z:
        for run_id in verified["execution_ids"]:
            prefix = f"{root}/{run_id}/"; records = _raw_bin_records(run_id, _csv(z.read(prefix + "service_metrics.csv")), _csv(z.read(prefix + "edge_metrics.csv")), _csv(z.read(prefix + "node_metrics.csv")), split="D1 TRAIN")
            reports.append(write_raw_bins_jsonl(records, output / f"{run_id}.jsonl"))
    return reports


def write_valid_raw_bins(run_dir: str | Path, output_path: str | Path) -> dict:
    path = Path(run_dir); meta = json.loads((path / "meta.json").read_text(encoding="utf-8-sig")); records = _raw_bin_records(meta["run_id"], _csv((path / "service_metrics.csv").read_bytes()), _csv((path / "edge_metrics.csv").read_bytes()), _csv((path / "node_metrics.csv").read_bytes()), split="D1 VALID"); return write_raw_bins_jsonl(records, output_path)
