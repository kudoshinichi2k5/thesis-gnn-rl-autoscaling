"""Lossless raw tables plus conservative 30-second aligned development panels."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import integrated_pipeline as r30
from full_pod_accounting import occupancy_from_state_journal


measurement = r30.load_module("r30_measurement", r30.E24 / "measurement.py")


def write_csv(path, rows, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def cpu_delta(telemetry, service, lo, hi, tolerance=15, kind="app"):
    series = [s for s in telemetry.get("series", {}).get("cpu_seconds_raw", [])
              if (s.get("metric", {}).get("container") == "istio-proxy") == (kind == "sidecar")
              and s.get("metric", {}).get("container") not in ("POD", "")
              and s.get("metric", {}).get("pod", "").startswith(service + "-")]
    if not series:
        return None, "app_cpu_series_missing"
    total = 0.0
    for s in series:
        source = s.get("source_values")
        if not source: return None, "source_timestamps_missing"
        values = [(float(t), float(v)) for t, v in source]
        before = min(values, key=lambda x: abs(x[0] - lo), default=None)
        after = min(values, key=lambda x: abs(x[0] - hi), default=None)
        if (before is None or after is None or abs(before[0] - lo) > tolerance or
            abs(after[0] - hi) > tolerance or after[0] <= before[0] or after[1] < before[1]):
            return None, "cpu_endpoint_or_counter_incomplete"
        total += after[1] - before[1]
    return total, None


def cpu_delta_bounds(telemetry, service, lo, hi, kind="app"):
    """Counter bounds over an exact window; no nearest-grid point estimate."""
    series = [s for s in telemetry.get("series", {}).get("cpu_seconds_raw", [])
              if (s.get("metric", {}).get("container") == "istio-proxy") == (kind == "sidecar")
              and s.get("metric", {}).get("container") not in ("POD", "")
              and s.get("metric", {}).get("pod", "").startswith(service + "-")]
    if not series: return None, None, "cpu_series_missing"
    lower = upper = 0.0
    for s in series:
        source = sorted({float(t): float(v) for t, v in s.get("source_values", [])}.items())
        if len(source) < 2 or any(source[i][1] < source[i-1][1] for i in range(1, len(source))):
            return None, None, "counter_missing_or_reset"
        left_before = [x for x in source if x[0] <= lo]
        left_after = [x for x in source if x[0] >= lo]
        right_before = [x for x in source if x[0] <= hi]
        right_after = [x for x in source if x[0] >= hi]
        if not (left_before and left_after and right_before and right_after):
            return None, None, "boundary_not_bracketed"
        inner_start, inner_end = left_after[0], right_before[-1]
        outer_start, outer_end = left_before[-1], right_after[0]
        if inner_end[0] < inner_start[0]:
            inner = 0.0
        else:
            inner = inner_end[1] - inner_start[1]
        outer = outer_end[1] - outer_start[1]
        if inner < -1e-9 or outer < inner - 1e-9:
            return None, None, "counter_order_invalid"
        lower += max(0.0, inner)
        upper += outer
    return lower, upper, None


def request_bounds(journal, lo, hi):
    empty = {"full_cpu_lower": None, "full_cpu_upper": None,
             "app_cpu_lower": None, "app_cpu_upper": None,
             "full_memory_lower": None, "full_memory_upper": None,
             "app_memory_lower": None, "app_memory_upper": None}
    if not Path(journal).is_file(): return empty, "pod_state_journal_missing"
    try:
        observed = occupancy_from_state_journal(journal, lo, hi)
    except (ValueError, KeyError, TypeError) as exc:
        return empty, "pod_occupancy_invalid:" + str(exc)
    mapping = {"full_cpu": "full_pod_cpu_core_seconds",
               "app_cpu": "app_cpu_core_seconds",
               "full_memory": "full_pod_memory_byte_seconds",
               "app_memory": "app_memory_byte_seconds"}
    bounds = {f"{name}_{edge}": observed["lower" if edge == "lower" else "upper"][source]
              for name, source in mapping.items() for edge in ("lower", "upper")}
    return bounds, "boundary_pod_lifetime_unobserved" if observed["boundary_unobserved"] else None


def export(run_dir, out_dir, bin_seconds=30, journal_path=None):
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt = json.loads((run_dir / "receipt.json").read_text(encoding="utf-8"))
    operations = measurement.rows(run_dir / "client_requests.csv")
    sessions = measurement.rows(run_dir / "sessions.csv")
    flights = measurement.rows(run_dir / "in_flight.csv")
    telemetry = json.loads((run_dir / "telemetry_raw.json").read_text(encoding="utf-8"))
    start, end = float(receipt["start_epoch"]), float(receipt["end_epoch"])
    drain = float(receipt["drain_seconds"])
    if not start < end or drain < 0 or not operations or not sessions:
        raise ValueError("invalid receipt or empty raw population")
    # Reuse E24 ingestion for IDs, conservation, windows and censor checks.
    checked = measurement.ingest(run_dir, start, end + drain,
                                 max_concurrency=10**12, measurement_start=start,
                                 measurement_end=end, arrival_stop=end,
                                 drain_end=end + drain)
    # Raw rows remain untouched and separately hashable; class and aggregate
    # panels are projections from exactly the same operation population.
    write_csv(out_dir / "operations_raw.csv", operations, list(operations[0]))
    write_csv(out_dir / "sessions_raw.csv", sessions, list(sessions[0]))
    write_csv(out_dir / "in_flight_raw.csv", flights, list(flights[0]))
    bins = []
    samples = [(float(f["timestamp"]), float(f["requests_in_flight"]))
               for f in flights if f.get("timestamp") and f.get("requests_in_flight")]
    count = math.ceil((end - start) / bin_seconds)
    for i in range(count):
        lo, hi = start + i * bin_seconds, min(end, start + (i + 1) * bin_seconds)
        cohort = r30.accounting.evaluate(operations, lo, hi, "request_id", 500.0)
        starts = [op for op in operations if lo <= float(op["t_start"]) < hi]
        endpoints = sorted({op.get("endpoint") or "UNKNOWN" for op in operations
                            if lo <= float(op["t_start"]) < hi or
                            (op.get("t_end") and lo <= float(op["t_end"]) < hi)})
        offered_sessions = sum(lo <= float(s["scheduled_ts"]) < hi for s in sessions if s.get("scheduled_ts"))
        actual_sessions = sum(lo <= float(s["actual_start_ts"]) < hi for s in sessions if s.get("actual_start_ts"))
        completed = sum(bool(op.get("t_end")) and lo <= float(op["t_end"]) < hi and
                        not r30.accounting.flagged(op.get("censored_at")) for op in operations)
        for endpoint in [None, *endpoints]:
            subset = starts if endpoint is None else [op for op in starts if (op.get("endpoint") or "UNKNOWN") == endpoint]
            scoped = r30.accounting.evaluate(subset, lo, hi, "request_id", 500.0)
            class_completed = sum(bool(op.get("t_end")) and lo <= float(op["t_end"]) < hi and
                                  not r30.accounting.flagged(op.get("censored_at")) and
                                  (endpoint is None or (op.get("endpoint") or "UNKNOWN") == endpoint)
                                  for op in operations)
            cost, cost_reason = request_bounds(
                Path(journal_path) if journal_path else run_dir.parent.parent / "journal.jsonl", lo, hi)
            row = {"bin_index": i, "window_start_epoch": lo, "window_end_epoch": hi,
                   "endpoint": endpoint or "ALL", "offered_session_events": offered_sessions if endpoint is None else None,
                   "actual_session_starts": actual_sessions if endpoint is None else None,
                   "operation_starts": scoped["starts"], "operation_completions_in_window": class_completed,
                   "errors": scoped["errors"], "unresolved": scoped["unresolved"],
                   "known_late_or_error": scoped["known_late_or_error"],
                   "observed_p95_ms": scoped["completed_latency_p95_ms"],
                   "modeled_p95_ms": None,
                   "cpu_request_core_seconds_lower": cost["full_cpu_lower"] if endpoint is None else None,
                   "cpu_request_core_seconds_upper": cost["full_cpu_upper"] if endpoint is None else None,
                   "legacy_app_only_core_seconds_lower": cost["app_cpu_lower"] if endpoint is None else None,
                   "legacy_app_only_core_seconds_upper": cost["app_cpu_upper"] if endpoint is None else None,
                   "memory_request_byte_seconds_lower": cost["full_memory_lower"] if endpoint is None else None,
                   "memory_request_byte_seconds_upper": cost["full_memory_upper"] if endpoint is None else None,
                   "legacy_app_only_memory_byte_seconds_lower": cost["app_memory_lower"] if endpoint is None else None,
                   "legacy_app_only_memory_byte_seconds_upper": cost["app_memory_upper"] if endpoint is None else None,
                   "cpu_request_missing_reason": cost_reason if endpoint is None else "global_only",
                   "client_in_flight": None, "client_in_flight_missing_reason": "boundary_sample_missing"}
            past = [sample for sample in samples if sample[0] <= lo]
            nearest = max(past, key=lambda x: x[0], default=None)
            if endpoint is None and nearest is not None and lo - nearest[0] <= 15:
                row["client_in_flight"] = nearest[1]
                row["client_in_flight_missing_reason"] = None
            bins.append(row)
        if cohort["starts"] != sum(x["operation_starts"] for x in bins if x["bin_index"] == i and x["endpoint"] != "ALL"):
            raise AssertionError("endpoint start conservation")
        if completed != sum(x["operation_completions_in_window"] for x in bins
                            if x["bin_index"] == i and x["endpoint"] != "ALL"):
            raise AssertionError("endpoint completion conservation")
    write_csv(out_dir / "aligned_operation_bins.csv", bins, list(bins[0]))
    cpu = []
    for i in range(count):
        lo, hi = start + i * bin_seconds, min(end, start + (i + 1) * bin_seconds)
        for service in (*r30.SERVICES, "redis-cart"):
            value, reason = cpu_delta(telemetry, service, lo, hi)
            proxy, proxy_reason = cpu_delta(telemetry, service, lo, hi, kind="sidecar")
            app_lower, app_upper, app_bound_reason = cpu_delta_bounds(telemetry, service, lo, hi)
            proxy_lower, proxy_upper, proxy_bound_reason = cpu_delta_bounds(telemetry, service, lo, hi, kind="sidecar")
            cpu.append({"bin_index": i, "service": service, "window_start_epoch": lo,
                        "window_end_epoch": hi, "app_cpu_core_seconds": value,
                        "app_cpu_missing_reason": reason,
                        "app_cpu_core_seconds_lower": app_lower,
                        "app_cpu_core_seconds_upper": app_upper,
                        "app_cpu_bound_missing_reason": app_bound_reason,
                        "sidecar_cpu_core_seconds": proxy,
                        "sidecar_cpu_missing_reason": proxy_reason,
                        "sidecar_cpu_core_seconds_lower": proxy_lower,
                        "sidecar_cpu_core_seconds_upper": proxy_upper,
                        "sidecar_cpu_bound_missing_reason": proxy_bound_reason,
                        "request_missing_reason": "see_aligned_operation_bins_cost_bounds"})
    write_csv(out_dir / "aligned_service_cpu_bins.csv", cpu, list(cpu[0]))
    (out_dir / "export_manifest.json").write_text(json.dumps({
        "receipt": receipt, "e24_ingest": checked, "bins": count,
        "operation_rows": len(operations), "session_rows": len(sessions),
        "note": "Observed Pod UID samples produce lower/upper CPU and memory request occupancy bounds; Pods born and deleted entirely between samples are unobservable"},
        indent=2, allow_nan=False), encoding="utf-8")
    return {"bins": count, "operation_rows": len(operations), "session_rows": len(sessions)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--journal")
    a = p.parse_args()
    print(json.dumps(export(a.run_dir, a.out, journal_path=a.journal)))
