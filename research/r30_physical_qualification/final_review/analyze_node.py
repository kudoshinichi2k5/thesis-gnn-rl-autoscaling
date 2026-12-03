"""Read-only retrospective node placement and independently observed cgroup usage."""
from __future__ import annotations
import csv
import json
import math
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
sys.path.insert(0, str(R30))
from integrated_pipeline import parse_cpu_cores, e24

BASE = "http://192.168.120.137:9090"
CPU = 'container_cpu_usage_seconds_total{container!="",container!="POD"}'
MEM = 'container_memory_working_set_bytes{container!="",container!="POD"}'


def write_csv(path, rows):
    if not rows: return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def query(expression, start, end):
    url = BASE + "/api/v1/query_range?" + urllib.parse.urlencode(
        {"query": expression, "start": start, "end": end, "step": 10})
    with urllib.request.urlopen(url, timeout=60) as response:
        payload = json.load(response)
    if payload.get("status") != "success": raise RuntimeError("Prometheus query failed")
    return payload["data"]["result"]


def ident(labels): return tuple(sorted((k, v) for k, v in labels.items() if k != "__name__"))


def category(labels):
    if labels.get("namespace") == "online-boutique":
        return "istio_proxy" if labels.get("container") == "istio-proxy" else "application"
    return "other_pod_cgroup"


def source_pairs(series, stamp_series):
    stamps = {float(t): float(v) for t, v in stamp_series.get("values", [])}
    unique = {}
    for grid, value in series.get("values", []):
        source = stamps.get(float(grid))
        if source is not None: unique[source] = float(value)
    return sorted(unique.items())


def bounds(pairs, start, end):
    if len(pairs) < 2: return None, None, "insufficient_source_samples"
    if any(pairs[i][1] < pairs[i-1][1] for i in range(1, len(pairs))):
        return None, None, "counter_reset"
    left0 = [p for p in pairs if p[0] <= start]
    left1 = [p for p in pairs if p[0] >= start]
    right0 = [p for p in pairs if p[0] <= end]
    right1 = [p for p in pairs if p[0] >= end]
    if not all((left0, left1, right0, right1)):
        return None, None, "boundary_not_bracketed"
    lower = max(0.0, right0[-1][1] - left1[0][1]) if right0[-1][0] >= left1[0][0] else 0.0
    upper = right1[0][1] - left0[-1][1]
    return lower, upper, None


def node_metrics_and_placement(label, journal, out):
    events = [json.loads(line) for line in journal.read_text().splitlines() if line]
    metrics = []
    placement = {}
    for row in events:
        if row.get("event") == "NODE_METRICS_SAMPLE":
            for item in row["metrics"]["items"]:
                metrics.append({"attempt": label, "observed_epoch": row.get("time_utc"),
                                "node": item["metadata"]["name"],
                                "source_timestamp": item["timestamp"], "window": item.get("window"),
                                "cpu_raw": item["usage"]["cpu"],
                                "cpu_cores": parse_cpu_cores(item["usage"]["cpu"]),
                                "memory_raw": item["usage"]["memory"],
                                "memory_bytes": e24.quantity(item["usage"]["memory"])})
        if row.get("event") == "STATE_SAMPLE":
            for pod in row["state"]["pods"]:
                uid = pod.get("pod_uid")
                if not uid: continue
                key = (label, uid)
                if key not in placement:
                    placement[key] = {"attempt": label, "pod_uid": uid,
                                      "pod": pod.get("pod_name"), "service": pod.get("service"),
                                      "node": pod.get("node"),
                                      "first_observed_epoch": row["sample_epoch"],
                                      "last_observed_epoch": row["sample_epoch"],
                                      "full_cpu_request": (pod.get("effective_request") or {}).get("cpu"),
                                      "app_cpu_request": (pod.get("app_only_request") or {}).get("cpu"),
                                      "full_memory_request": (pod.get("effective_request") or {}).get("memory"),
                                      "app_memory_request": (pod.get("app_only_request") or {}).get("memory")}
                else:
                    if placement[key]["node"] != pod.get("node"):
                        raise RuntimeError("Pod UID moved nodes")
                    placement[key]["last_observed_epoch"] = row["sample_epoch"]
    write_csv(out / f"{label}_node_metrics_windows.csv", metrics)
    write_csv(out / f"{label}_pod_placement.csv", list(placement.values()))
    return metrics, list(placement.values())


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    summary = {}
    for label, raw_dir, journal in (
        ("first", R30 / "q_execution/remote_raw_copy", R30 / "q_execution/q05_attempt_1/journal.jsonl"),
        ("retry", R30 / "q_execution/retry_remote_raw_copy", R30 / "q_execution/q05_retry1/journal.jsonl")):
        start = float(json.loads((raw_dir / "driver_started.json").read_text())["trace_start_epoch"])
        end = float(json.loads((raw_dir / "stop_receipt.json").read_text())["checked_epoch"])
        node_rows, placement = node_metrics_and_placement(label, journal, HERE)
        raw = {}
        for key, expression in (("cpu", CPU), ("cpu_source", "timestamp(" + CPU + ")"),
                                ("memory", MEM), ("memory_source", "timestamp(" + MEM + ")")):
            raw[key] = query(expression, start - 45, end + 45)
        (HERE / f"{label}_node_cadvisor_raw.json").write_text(json.dumps(
            {"start": start, "end": end, "query_start": start - 45,
             "query_end": end + 45, "step": 10, "queries": {"cpu": CPU, "memory": MEM},
             "series": raw}, allow_nan=False))
        stamps = {ident(s["metric"]): s for s in raw["cpu_source"]}
        cpu_rows = []
        for series in raw["cpu"]:
            labels = series["metric"]
            pairs = source_pairs(series, stamps.get(ident(labels), {}))
            lower, upper, reason = bounds(pairs, start, end)
            cpu_rows.append({"attempt": label, "node": labels.get("node"),
                             "namespace": labels.get("namespace"), "pod": labels.get("pod"),
                             "container": labels.get("container"), "container_id": labels.get("id"),
                             "category": category(labels), "source_samples": len(pairs),
                             "first_source_epoch": pairs[0][0] if pairs else None,
                             "last_source_epoch": pairs[-1][0] if pairs else None,
                             "cpu_core_seconds_lower": lower, "cpu_core_seconds_upper": upper,
                             "missing_reason": reason})
        write_csv(HERE / f"{label}_node_cpu_series.csv", cpu_rows)
        mem_stamps = {ident(s["metric"]): s for s in raw["memory_source"]}
        memory_rows = []
        for series in raw["memory"]:
            labels = series["metric"]
            pairs = source_pairs(series, mem_stamps.get(ident(labels), {}))
            if not pairs: continue
            memory_rows.append({"attempt": label, "node": labels.get("node"),
                                "namespace": labels.get("namespace"), "pod": labels.get("pod"),
                                "container": labels.get("container"), "category": category(labels),
                                "source_samples": len(pairs),
                                "peak_observed_working_set_bytes": max(v for _, v in pairs),
                                "first_source_epoch": pairs[0][0], "last_source_epoch": pairs[-1][0]})
        write_csv(HERE / f"{label}_pod_memory_series.csv", memory_rows)
        windows = {}
        for node in sorted({r["node"] for r in node_rows}):
            times = sorted(__import__("datetime").datetime.fromisoformat(r["source_timestamp"].replace("Z", "+00:00")).timestamp()
                           for r in node_rows if r["node"] == node)
            unique = sorted(set(times))
            gaps = [b-a for a, b in zip(unique, unique[1:])]
            windows[node] = {"samples": len(times), "source_gap_min_s": min(gaps) if gaps else None,
                             "unique_source_timestamps": len(unique),
                             "repeated_source_timestamps": len(times)-len(unique),
                             "source_gap_median_s": statistics.median(gaps) if gaps else None,
                             "source_gap_max_s": max(gaps) if gaps else None}
        summary[label] = {"start": start, "end": end, "placement_pods": len(placement),
                          "node_metric_source_intervals": windows,
                          "cadvisor_cpu_series": len(cpu_rows),
                          "cadvisor_cpu_complete_bounds": sum(r["missing_reason"] is None for r in cpu_rows),
                          "cadvisor_memory_series": len(memory_rows),
                          "system_pod_cpu_series": sum(r["category"] == "other_pod_cgroup" for r in cpu_rows),
                          "host_process_cpu_measured": False,
                          "node_memory_attribution": "node total and pod cgroups have different source windows; no residual attribution"}
    (HERE / "node_analysis_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))


if __name__ == "__main__": main()
