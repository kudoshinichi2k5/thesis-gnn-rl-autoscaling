"""Offline R34 coverage/provenance package. Never contacts the cluster."""
from __future__ import annotations

import csv
import hashlib
import json
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DEST = Path.home() / "Downloads" / "R34_OBSERVABILITY_CONTRACT.zip"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def build():
    raw = ROOT / "dataset/raw"
    d0_runs = sorted(p for p in raw.glob("*/run_*" ) if p.is_dir())
    names = ("arrival_trace.csv", "designed_rate.csv", "locust_stats_history.csv",
             "service_metrics.csv", "edge_metrics.csv", "node_metrics.csv",
             "client_requests.csv", "in_flight.csv")
    d0 = {
        "run_count": len(d0_runs),
        "families": dict(Counter(p.parent.name for p in d0_runs)),
        "files_present_in_runs": {n: sum((p / n).is_file() for p in d0_runs) for n in names},
        "example_collect_report": read_json(raw / "nhpp/run_01/collect_report.json"),
    }
    d1_integrity = ROOT / "research/transition_inflight_evidence/d1_execution_integrity.csv"
    d1_window = ROOT / "research/transition_inflight_evidence/inflight_windows_d1_d2.csv"
    d1_rows = csv_rows(d1_integrity)
    d1_windows = csv_rows(d1_window)
    d1 = {
        "integrity_rows": len(d1_rows),
        "split_counts": dict(Counter(r["split"] for r in d1_rows)),
        "inflight_window_rows": sum(r.get("source") == "D1" for r in d1_windows),
        "integrity_columns": list(d1_rows[0]) if d1_rows else [],
        "window_columns": list(d1_windows[0]) if d1_windows else [],
        "raw_archive_included": False,
    }
    r31 = ROOT / "research/r31_env_metrics_campaign"
    coverage = read_json(r31 / "telemetry_preflight_20261201/prometheus_coverage.json")
    prom = read_json(r31 / "telemetry_preflight_20261201/prometheus_range_raw.json")
    counters = prom["series"]["http_counter"]
    destination = sorted({s["metric"].get("destination_workload") for s in counters
                          if s["metric"].get("reporter") == "destination"})
    r31_runs = {}
    for label, attempt in (("HOLD", "attempt_01"), ("UP", "attempt_02_up")):
        folder = next((r31 / attempt / "workloads").iterdir())
        report = read_json(folder / "d0_d1_telemetry/collect_report.json")
        r31_runs[label] = {
            "result": read_json(r31 / attempt / "result.json"),
            "raw_file_presence": {n: (folder / n).is_file() for n in
                                  ("client_requests.csv", "sessions.csv", "dispatch_events.csv",
                                   "in_flight.csv", "d0_d1_telemetry/node_metrics.csv",
                                   "d0_d1_telemetry/edge_metrics.csv",
                                   "d0_d1_telemetry/service_metrics.csv")},
            "collector": {k: report.get(k) for k in
                          ("step", "node_rows", "edge_rows", "service_rows", "raw_server_spans",
                           "prometheus_query_failures", "jaeger_failed_queries",
                           "jaeger_truncated_windows", "service_empty_windows")},
        }
    evidence = {
        "schema": "r34-offline-coverage-evidence-v1",
        "scope": "repository sources and historical artifacts; no fresh live query",
        "D0": d0,
        "D1": d1,
        "R31": {
            "preflight_epoch": coverage["queried_epoch"],
            "raw_prometheus_range_path": str((r31 / "telemetry_preflight_20261201/prometheus_range_raw.json").relative_to(ROOT)).replace("\\", "/"),
            "raw_prometheus_range_sha256": sha(r31 / "telemetry_preflight_20261201/prometheus_range_raw.json"),
            "http_counter_example_labels": counters[0]["metric"],
            "http_counter_example_source_timestamps": [v[0] for v in counters[0].get("values", [])[:2]],
            "scrape_source_sample_age_seconds": {
                k: coverage["metrics"][k]["source_age_seconds"] for k in
                ("http_counter", "latency_bucket", "throttled_periods_raw",
                 "total_periods_raw", "node_cpu", "node_memory")},
            "series_count": {k: coverage["metrics"][k]["range_series"] for k in
                             ("http_counter", "latency_bucket", "throttled_periods_raw",
                              "total_periods_raw", "node_cpu", "node_memory")},
            "http_counter_reporters": dict(Counter(s["metric"].get("reporter") for s in counters)),
            "destination_workloads": destination,
            "attempts": r31_runs,
        },
    }
    paths = [
        HERE / "MEASUREMENT_CONTRACT.md",
        HERE / "build_package.py",
        ROOT / "monitoring-stack/prometheus.yml",
        ROOT / "monitoring-stack/docker-compose.yml",
        ROOT / "cluster-setup/istio-tracing.yaml",
        ROOT / "k8s-manifests/online-boutique/chart/templates/frontend.yaml",
        ROOT / "load-testing/collect_metrics.py",
        ROOT / "load-testing/locustfile.py",
        ROOT / "load-testing/workload_measurement_contract.py",
        ROOT / "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py",
        ROOT / "research/r30_physical_qualification/telemetry_native.py",
        ROOT / "research/r30_physical_qualification/integrated_pipeline.py",
        ROOT / "modeling-common/gatgru_measurement_adapter.py",
        ROOT / "artifacts/THESIS_FINAL_RESEARCH_HANDOFF/08_REPRODUCIBILITY/dataset_fingerprints/d0_d1_measurement_domain.json",
        d1_integrity,
        d1_window,
        r31 / "telemetry_preflight_20261201/prometheus_coverage.json",
        r31 / "attempt_01/workloads/42ce1bc9-825d-4a46-8f14-a69a3eb1d3e9/d0_d1_telemetry/collect_report.json",
        r31 / "attempt_02_up/workloads/dc5aef16-22e1-4fac-bc84-a92400c512fa/d0_d1_telemetry/collect_report.json",
        r31 / "CAMPAIGN_STATUS.md",
    ]
    evidence_path = HERE / "COVERAGE_EVIDENCE.json"
    evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    paths.append(evidence_path)
    manifest = {
        "schema": "r34-package-provenance-v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "no_live_queries": True,
        "files": [{"path": str(p.relative_to(ROOT)).replace("\\", "/"),
                   "bytes": p.stat().st_size, "sha256": sha(p)} for p in paths],
    }
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in paths:
            archive.write(path, str(path.relative_to(ROOT)).replace("\\", "/"))
        archive.writestr("PROVENANCE.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(DEST) as archive:
        assert archive.testzip() is None
        for row in manifest["files"]:
            assert hashlib.sha256(archive.read(row["path"])).hexdigest() == row["sha256"]
    return {"path": str(DEST), "bytes": DEST.stat().st_size,
            "sha256": sha(DEST), "files": len(paths), "integrity": "PASS"}


if __name__ == "__main__":
    print(json.dumps(build()))
