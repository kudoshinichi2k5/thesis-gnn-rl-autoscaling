"""Audit the D1 TRAIN -> GAT-GRU feature contract without fitting or guessing sampling."""
from __future__ import annotations

import csv
import ast
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))


def _load_forecast_contract() -> tuple[list[str], list[str], int]:
    tree = ast.parse((ROOT / "modeling-common" / "forecast_data.py").read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in {"NODE_FEATURES", "EDGE_FEATURES", "STEP_SEC"}:
                values[node.targets[0].id] = ast.literal_eval(node.value)
    return list(values["NODE_FEATURES"]), list(values["EDGE_FEATURES"]), int(values["STEP_SEC"])


NF, EF, STEP_SEC = _load_forecast_contract()


def _read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _num(row: dict, key: str) -> float | None:
    try:
        value = float(row.get(key, ""))
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def _nonzero(rows: list[dict], key: str) -> int:
    return sum(1 for row in rows if (_num(row, key) or 0.0) != 0.0)


def audit_run(path: Path) -> dict:
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    node = _read(path / "node_metrics.csv")
    svc = _read(path / "service_metrics.csv")
    edge = _read(path / "edge_metrics.csv")
    arrivals = _read(path / "arrival_trace.csv")
    locust_path = path / "locust_stats_history.csv"
    locust = _read(locust_path) if locust_path.exists() else []
    sampling_keys = []
    for source in (meta, json.loads((path / "collect_report.json").read_text(encoding="utf-8")) if (path / "collect_report.json").exists() else {}):
        sampling_keys.extend(sorted(k for k in source if any(token in k.lower() for token in ("sample", "sampling", "probability", "coverage"))))
    frontend_requests = sum(_num(row, "request_count") or 0.0 for row in svc if row.get("service") == "frontend")
    locust_requests = sum(_num(row, "Requests/s") or 0.0 for row in locust if row.get("Name") == "Aggregated") * STEP_SEC
    coverage_proxy = frontend_requests / locust_requests if locust_requests > 0 else None
    return {
        "path": path.relative_to(ROOT).as_posix(), "scenario": meta.get("scenario"), "run_id": path.name,
        "meta_seed": meta.get("seed"), "meta_run_id": meta.get("run_id"), "duration_sec": meta.get("duration_sec"),
        "raw_sha256": {name: _sha(path / name) for name in ("meta.json", "arrival_trace.csv", "node_metrics.csv", "service_metrics.csv", "edge_metrics.csv")},
        "rows": {"arrival": len(arrivals), "node": len(node), "service": len(svc), "edge": len(edge)},
        "columns": {"node": sorted(node[0]) if node else [], "service": sorted(svc[0]) if svc else [], "edge": sorted(edge[0]) if edge else []},
        "rps_in_contract": {"source": "service_metrics.request_count / 10 seconds", "sampled_or_full": "unknown", "sampling_probability_assumed": None, "explicit_sampling_evidence_keys": sampling_keys, "frontend_request_count": frontend_requests, "arrival_event_count": len(arrivals), "locust_coverage_proxy": coverage_proxy},
        "cpu": {"present": bool(node and "cpu_cores" in node[0]), "nonzero_rows": _nonzero(node, "cpu_cores")},
        "replicas": {"present": bool(node and "replicas" in node[0]), "desired_present": bool(node and "replicas_desired" in node[0]), "nonzero_rows": _nonzero(node, "replicas")},
        "memory_network": {key: {"present": bool(node and key in node[0]), "nonzero_rows": _nonzero(node, key)} for key in ("mem_bytes", "net_rx_bps", "net_tx_bps")},
        "edge_events": {"call_count_present": bool(edge and "call_count" in edge[0]), "latency_p95_present": bool(edge and "latency_p95_ms" in edge[0]), "positive_call_rows": _nonzero(edge, "call_count"), "distinct_edges": sorted({(row.get("source"), row.get("target")) for row in edge})},
    }


def build_report() -> dict:
    runs = []
    for family in ("nhpp", "mmpp", "onoff", "pareto"):
        path = ROOT / "dataset" / "raw" / family / "run_01"
        if path.is_dir():
            runs.append(audit_run(path))
    frozen_contract = json.loads((ROOT / "configs" / "gatgru" / "feature_contract_v01.json").read_text(encoding="utf-8"))
    return {
        "schema": "d1-train-feature-contract-audit-v2",
        "status": "CONTRACT_MISMATCH_REMAINS",
        "pipeline_contract": {"candidate_node_features": NF, "candidate_edge_features": EF, "frozen_selected_node_features": frozen_contract["node_features"], "frozen_selected_edge_features": frozen_contract["edge_features"], "step_sec": STEP_SEC, "rps_formula": "service_metrics.request_count / STEP_SEC / coverage when explicitly enabled", "default_coverage_correction_in_forecast_data": False},
        "evidence_rules": ["No sampling probability is inferred from presence of Jaeger/Locust files.", "No prediction is used as observed RPS.", "Response-dependent SessionWorkload operations are not exogenous arrivals.", "Zero or absent memory/network/edge values are not relabelled as measured absence."],
        "recommended_smallest_defensible_set": {"engineering_diagnostic": ["cpu_cores", "replicas"], "conditional_measured_additions": ["service_latency_p95_ms", "mem_bytes", "net_rx_bps", "net_tx_bps", "edge_call_count", "edge_latency_p95_ms"], "blocked_until_evidence": ["rps_in", "rps_in_delta", "rps_per_replica", "edge_call_rate", "edge_call_ratio"], "frozen_model_note": "The existing frozen GAT-GRU cannot consume a reduced set without a new explicitly authorized retraining cycle."},
        "runs": runs,
    }


def main() -> int:
    out = ROOT / "research" / "d1_feature_contract_audit_v2.json"
    out.write_text(json.dumps(build_report(), indent=2, allow_nan=False), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
