#!/usr/bin/env python3
"""Compare descriptive response surfaces using D1 TRAIN and D2 development only."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import zipfile

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from control_oriented_simulator import SERVICES  # noqa: E402
from gatgru_measurement_adapter import MeasurementBridgeConfig  # noqa: E402


D1_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
D2_CLIENT_ARCHIVE = ROOT / "artifacts/handoffs/measurement-pilot/pilot_v2_client_raw.zip"
D2_ANALYSIS_ARCHIVE = ROOT / "artifacts/handoffs/measurement-pilot/system_id_pilot_v2_analysis.zip"
NODE_METRICS = (
    "cpu_cores", "cpu_sidecar_cores", "cpu_throttle_ratio", "mem_bytes",
    "net_rx_bps", "net_tx_bps", "cpu_request_cores", "cpu_limit_cores",
    "restarts_total", "replicas", "replicas_desired",
)
WINDOW_SEC = 30
NODE_SCRAPE_SEC = 10


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv_bytes(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline="")))


def read_csv(path: Path) -> list[dict[str, str]]:
    return read_csv_bytes(path.read_bytes())


def finite_number(value: str | float | int | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def nearest_rank(values: list[float], fraction: float = 0.95) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def request_chain_length(row: dict[str, str]) -> int | None:
    raw = row.get("redirect_chain", "")
    if not raw:
        return None
    try:
        chain = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return len(chain) if isinstance(chain, list) else None


def summarize_request_population(
    requests: list[dict[str, str]], start: float, end: float,
) -> dict:
    cohort = [
        row for row in requests
        if (time := finite_number(row.get("t_start"))) is not None
        and start <= time < end
    ]
    latencies = [
        latency for row in cohort
        if not row.get("censored_at")
        and (latency := finite_number(row.get("latency_ms"))) is not None
    ]
    http_errors = 0
    transport_errors = 0
    timeouts = 0
    for row in cohort:
        status = finite_number(row.get("status"))
        http_errors += int(status is not None and 400 <= status < 600)
        error = row.get("error", "").strip()
        transport_errors += int(bool(error))
        timeouts += int("timeout" in error.lower())
    censored = sum(bool(row.get("censored_at")) for row in cohort)
    missing_latency = len(cohort) - censored - len(latencies)
    if not cohort:
        status = "NO_TRAFFIC"
    elif not latencies and censored == len(cohort):
        status = "CENSORED_NO_LATENCY"
    elif len(latencies) != len(cohort):
        status = "MISSING_TELEMETRY"
    else:
        status = "COMPLETE"
    p95 = nearest_rank(latencies)
    thresholds = {}
    for threshold in (300.0, 500.0, 10000.0):
        thresholds[str(int(threshold))] = {
            "exceedances": sum(value > threshold for value in latencies),
            "denominator_observed_latencies": len(latencies),
            "fraction": (
                sum(value > threshold for value in latencies) / len(latencies)
                if latencies else None
            ),
            "p95_exceeds": p95 > threshold if p95 is not None else None,
        }
    return {
        "status": status,
        "operation_starts": len(cohort),
        "observed_latencies": len(latencies),
        "censored": censored,
        "missing_latency": missing_latency,
        "http_error_operations": http_errors,
        "transport_error_operations": transport_errors,
        "timeout_operations": timeouts,
        "p95_ms_nearest_rank": p95,
        "thresholds_ms": thresholds,
    }


def compare_trace_schedule(
    trace_rows: list[dict[str, str]],
    session_rows: list[dict[str, str]],
    trace_origin: float,
) -> dict:
    expected: dict[tuple[str, str, int], list[float]] = defaultdict(list)
    scheduled: dict[tuple[str, str, int], list[float]] = defaultdict(list)
    for row in trace_rows:
        expected[(row["kind"], row["source"], int(row["size"]))].append(
            float(row["t"])
        )
    for row in session_rows:
        if row.get("scheduled_ts") not in (None, ""):
            scheduled[(row["kind"], row["source"], int(row["planned_size"]))].append(
                float(row["scheduled_ts"]) - trace_origin
            )
    matched = 0
    max_abs_error = 0.0
    tolerance_sec = 0.000051
    for identity in set(expected) | set(scheduled):
        expected_times = sorted(expected.get(identity, []))
        scheduled_times = sorted(scheduled.get(identity, []))
        for expected_time, scheduled_time in zip(expected_times, scheduled_times):
            error = abs(expected_time - scheduled_time)
            max_abs_error = max(max_abs_error, error)
            matched += int(error <= tolerance_sec)
    expected_count = sum(map(len, expected.values()))
    scheduled_count = sum(map(len, scheduled.values()))
    return {
        "expected_session_events": expected_count,
        "scheduled_session_records": len(session_rows),
        "matched_scheduled_events": matched,
        "event_parity_fraction": matched / expected_count if expected_count else None,
        "max_scheduled_time_error_sec": max_abs_error,
        "serialization_tolerance_sec": tolerance_sec,
        "full_event_parity": (
            expected_count == scheduled_count == len(session_rows) == matched
        ),
    }


def _exact_counter(actual: int | float | None, expected: int | float) -> bool:
    return actual is not None and actual == expected


def node_panel(node_rows: list[dict[str, str]]) -> tuple[dict, dict[float, dict]]:
    keys = set()
    values_by_time: dict[float, dict] = defaultdict(dict)
    timestamps = set()
    duplicate_rows = 0
    for row in node_rows:
        timestamp = finite_number(row.get("timestamp"))
        service = row.get("service", "")
        if timestamp is None or service not in SERVICES:
            raise ValueError("node_metrics contains an invalid timestamp or service")
        key = (timestamp, service)
        if key in keys:
            duplicate_rows += 1
        keys.add(key)
        timestamps.add(timestamp)
        for metric in NODE_METRICS:
            value = finite_number(row.get(metric))
            values_by_time[timestamp].setdefault(service, {})[metric] = value
    expected_cells = len(timestamps) * len(SERVICES) * len(NODE_METRICS)
    observed_cells = sum(
        value is not None
        for timestamp_rows in values_by_time.values()
        for service_values in timestamp_rows.values()
        for value in service_values.values()
    )
    coverage = {
        "unique_timestamps": len(timestamps),
        "expected_service_timestamp_metric_keys": expected_cells,
        "observed_finite_keys": observed_cells,
        "coverage_fraction": observed_cells / expected_cells if expected_cells else None,
        "duplicate_service_timestamp_rows": duplicate_rows,
        "metrics": list(NODE_METRICS),
    }
    if duplicate_rows:
        raise ValueError("node_metrics contains duplicate service/timestamp rows")
    return coverage, values_by_time


def latest_frontend_metrics(
    panel: dict[float, dict], timestamp: float,
) -> dict[str, float | None]:
    candidates = [point for point in panel if point <= timestamp]
    if not candidates:
        return {"replicas": None, "cpu_cores": None, "age_sec": None}
    observed_at = max(candidates)
    values = panel[observed_at].get("frontend", {})
    return {
        "replicas": finite_number(values.get("replicas")),
        "cpu_cores": finite_number(values.get("cpu_cores")),
        "age_sec": timestamp - observed_at,
    }


def lagged_frontend_cpu(
    panel: dict[float, dict], start: float, window_sec: int,
) -> tuple[float | None, int]:
    samples = []
    for timestamp, services in panel.items():
        if start - window_sec <= timestamp < start:
            value = finite_number(services.get("frontend", {}).get("cpu_cores"))
            if value is not None:
                samples.append(value)
    expected_samples = window_sec // NODE_SCRAPE_SEC
    mean = sum(samples) / len(samples) if len(samples) == expected_samples else None
    return mean, len(samples)


def build_windows(
    requests: list[dict[str, str]],
    panel: dict[float, dict],
    trace_origin: float,
    duration_sec: int,
    run_id: str,
    source: str,
    pilot_stability: dict[int, dict] | None = None,
) -> list[dict]:
    if duration_sec <= 0 or duration_sec % WINDOW_SEC:
        raise ValueError(f"{run_id} duration must be a positive multiple of {WINDOW_SEC}")
    if any(finite_number(row.get("t_start")) is None for row in requests):
        raise ValueError(f"{run_id} client_requests.csv has a missing/invalid t_start")
    output = []
    for window_index in range(duration_sec // WINDOW_SEC):
        start = trace_origin + window_index * WINDOW_SEC
        end = start + WINDOW_SEC
        population = summarize_request_population(requests, start, end)
        previous_population = (
            summarize_request_population(requests, start - WINDOW_SEC, start)
            if window_index > 0 else None
        )
        metrics = latest_frontend_metrics(panel, start)
        stable = None
        phase = None
        steady_exclusion = None
        if pilot_stability is not None:
            pilot = pilot_stability.get(window_index)
            if pilot is not None:
                stable = pilot.get("stable")
                phase = pilot.get("phase_level")
                steady_exclusion = pilot.get("steady_exclusion_sec")
        rate = population["operation_starts"] / WINDOW_SEC
        replicas = metrics["replicas"]
        cpu_lag, cpu_lag_samples = lagged_frontend_cpu(panel, start, WINDOW_SEC)
        output.append({
            "run_id": run_id,
            "source": source,
            "window_index": window_index,
            "start_epoch": start,
            "end_epoch": end,
            "population": population,
            "operation_starts_per_sec": rate,
            "previous_operation_starts_per_sec": (
                previous_population["operation_starts"] / WINDOW_SEC
                if previous_population is not None else None
            ),
            "frontend_replicas_asof": replicas,
            "frontend_metric_age_sec": metrics["age_sec"],
            "frontend_cpu_cores_previous_window": cpu_lag,
            "frontend_cpu_previous_window_sample_count": cpu_lag_samples,
            "pilot_stable": stable,
            "pilot_phase_level": phase,
            "pilot_steady_exclusion_sec": steady_exclusion,
        })
    return output


def valid_model_window(row: dict) -> bool:
    return (
        row["population"]["status"] == "COMPLETE"
        and row["population"]["operation_starts"] > 0
        and row["population"]["p95_ms_nearest_rank"] is not None
        and row["frontend_replicas_asof"] is not None
        and row["frontend_replicas_asof"] > 0
        and row["frontend_metric_age_sec"] is not None
        and 0 <= row["frontend_metric_age_sec"] <= NODE_SCRAPE_SEC
        and row["frontend_cpu_cores_previous_window"] is not None
        and row["frontend_cpu_previous_window_sample_count"]
        == WINDOW_SEC // NODE_SCRAPE_SEC
        and row["previous_operation_starts_per_sec"] is not None
    )


def summarize_model_window_eligibility(windows: list[dict]) -> dict:
    eligible = [row for row in windows if valid_model_window(row)]
    return {
        "window_count": len(windows),
        "complete_nonempty_client_outcomes": sum(
            row["population"]["status"] == "COMPLETE"
            and row["population"]["operation_starts"] > 0
            for row in windows
        ),
        "eligible_common_population_windows": len(eligible),
        "missing_previous_window_client_load": sum(
            row["previous_operation_starts_per_sec"] is None for row in windows
        ),
        "missing_or_stale_replica_observations": sum(
            row["frontend_replicas_asof"] is None
            or row["frontend_metric_age_sec"] is None
            or not 0 <= row["frontend_metric_age_sec"] <= NODE_SCRAPE_SEC
            for row in windows
        ),
        "incomplete_previous_window_cpu_samples": sum(
            row["frontend_cpu_cores_previous_window"] is None
            or row["frontend_cpu_previous_window_sample_count"]
            != WINDOW_SEC // NODE_SCRAPE_SEC
            for row in windows
        ),
        "maximum_eligible_replica_sample_age_sec": max(
            (row["frontend_metric_age_sec"] for row in eligible),
            default=None,
        ),
        "required_previous_cpu_samples": WINDOW_SEC // NODE_SCRAPE_SEC,
        "maximum_replica_sample_age_sec": NODE_SCRAPE_SEC,
    }


MODEL_SPECS = {
    "load_only": ("log1p_top_level_operation_starts_per_sec",),
    "load_per_frontend_replica": ("log1p_top_level_operation_starts_per_sec_per_replica",),
    "replica_load_plus_lagged_cpu": (
        "log1p_top_level_operation_starts_per_sec_per_replica",
        "log1p_frontend_cpu_cores_previous_30s",
    ),
    "available_at_window_start_lagged_load_per_replica": (
        "log1p_previous_window_top_level_operation_starts_per_sec_per_replica",
    ),
}


def model_features(row: dict, model: str) -> list[float]:
    load = row["operation_starts_per_sec"]
    replicas = row["frontend_replicas_asof"]
    features = {
        "load_only": [math.log1p(load)],
        "load_per_frontend_replica": [math.log1p(load / replicas)],
        "replica_load_plus_lagged_cpu": [
            math.log1p(load / replicas),
            math.log1p(row["frontend_cpu_cores_previous_window"]),
        ],
        "available_at_window_start_lagged_load_per_replica": [
            math.log1p(row["previous_operation_starts_per_sec"] / replicas),
        ],
    }
    return features[model]


def fit_predict(train: list[dict], test: list[dict], model: str) -> tuple[list[float], int]:
    if not train:
        raise ValueError("no valid training windows")
    x_train = np.asarray([model_features(row, model) for row in train], dtype=np.float64)
    y_train = np.asarray(
        [math.log1p(row["population"]["p95_ms_nearest_rank"]) for row in train],
        dtype=np.float64,
    )
    design = np.column_stack((np.ones(len(x_train)), x_train))
    coefficients, _, rank, _ = np.linalg.lstsq(design, y_train, rcond=None)
    x_test = np.asarray([model_features(row, model) for row in test], dtype=np.float64)
    test_design = np.column_stack((np.ones(len(x_test)), x_test))
    predicted_log = test_design @ coefficients
    predictions = [max(0.0, math.expm1(min(float(value), 700.0))) for value in predicted_log]
    return predictions, int(rank)


def model_evaluation(
    train_windows: list[dict],
    test_windows: list[dict],
    group_key: str,
    leave_one_group_out: bool = False,
) -> dict:
    train = [row for row in train_windows if valid_model_window(row)]
    test = [row for row in test_windows if valid_model_window(row)]
    groups = sorted({row[group_key] for row in test})
    result = {}
    for model in MODEL_SPECS:
        errors_by_group = {}
        ranks = []
        for group in groups:
            held_out = [row for row in test if row[group_key] == group]
            fitting = [row for row in train if row[group_key] != group] \
                if leave_one_group_out else train
            predicted, rank = fit_predict(fitting, held_out, model)
            ranks.append(rank)
            errors = [
                abs(prediction - row["population"]["p95_ms_nearest_rank"])
                for prediction, row in zip(predicted, held_out)
            ]
            errors_by_group[group] = {
                "window_count": len(errors),
                "mae_ms": sum(errors) / len(errors) if errors else None,
            }
        values = [
            row["mae_ms"] for row in errors_by_group.values()
            if row["mae_ms"] is not None
        ]
        result[model] = {
            "features": list(MODEL_SPECS[model]),
            "fit_target": "log1p(start-cohort client operation p95_ms)",
            "group_macro_mae_ms": sum(values) / len(values) if values else None,
            "per_group": errors_by_group,
            "design_matrix_rank_by_group": ranks,
        }
    return result


def analyze_d1_execution(execution: dict) -> tuple[dict, list[dict]]:
    run_id = execution["cell_id"]
    folder = D1_ROOT / run_id
    paths = {
        name: folder / name for name in (
            "meta.json", "driver_report.json", "arrival_trace.csv", "sessions.csv",
            "client_requests.csv", "jaeger_server_spans.csv", "node_metrics.csv",
            "collect_report.json",
        )
    }
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("missing D1 TRAIN raw files: " + ", ".join(missing))
    raw_hashes = {name: sha256_file(path) for name, path in paths.items()}
    meta = read_json(paths["meta.json"])
    driver = read_json(paths["driver_report.json"])
    report = read_json(paths["collect_report.json"])
    if meta.get("run_id") != run_id or meta.get("profiling", {}).get("split") != "train":
        raise PermissionError(f"{run_id} is not the registered TRAIN execution")
    if meta.get("profiling", {}).get("role") != "study":
        raise PermissionError(f"{run_id} is not a D1 study execution")
    if meta.get("scenario") != execution.get("scenario"):
        raise ValueError(f"{run_id} scenario differs from campaign_order.json")
    trace_origin = finite_number(driver.get("trace_start_epoch"))
    duration = int(meta["duration_sec"])
    if trace_origin is None or duration != int(meta["profiling"]["duration_sec"]):
        raise ValueError(f"{run_id} has invalid actual trace clock/duration")

    trace_rows = read_csv(paths["arrival_trace.csv"])
    sessions = read_csv(paths["sessions.csv"])
    requests = read_csv(paths["client_requests.csv"])
    spans = read_csv(paths["jaeger_server_spans.csv"])
    node_rows = read_csv(paths["node_metrics.csv"])
    if sha256_file(paths["arrival_trace.csv"]) != meta.get("trace_sha256"):
        raise ValueError(f"{run_id} arrival_trace.csv does not match meta trace_sha256")
    trace_parity = {
        "registered_file_hash_matches_meta": True,
        **compare_trace_schedule(trace_rows, sessions, trace_origin),
    }
    operation_rows = len(requests)
    planned_operations = sum(
        int(row["planned_requests"]) for row in sessions
        if row.get("planned_requests") not in (None, "")
    )
    session_censored = sum(bool(row.get("censored_at")) for row in sessions)
    request_censored = sum(bool(row.get("censored_at")) for row in requests)
    driver_counters = {
        "planned_sessions": int(driver["planned"]),
        "started_sessions": int(driver["started"]),
        "dropped_sessions": int(driver["dropped"]),
        "completed_sessions": int(driver["completed"]),
        "unfinished_sessions": int(driver["unfinished"]),
        "started_top_level_operations": int(driver["requests_started"]),
        "completed_top_level_operations": int(driver["requests_completed"]),
        "session_censored": int(driver["session_censored"]),
        "request_censored": int(driver["request_censored"]),
    }
    session_checks = {
        "planned_matches_trace_events": _exact_counter(
            driver_counters["planned_sessions"],
            trace_parity["expected_session_events"],
        ),
        "planned_matches_session_records": _exact_counter(
            driver_counters["planned_sessions"], len(sessions)
        ),
        "started_matches_actual_start_records": _exact_counter(
            driver_counters["started_sessions"],
            sum(bool(row.get("actual_start_ts")) for row in sessions),
        ),
        "dropped_matches_session_rows": _exact_counter(
            driver_counters["dropped_sessions"],
            sum(int(row["dropped"]) for row in sessions),
        ),
        "completed_matches_completed_session_rows": _exact_counter(
            driver_counters["completed_sessions"],
            sum(row.get("outcome") == "completed" for row in sessions),
        ),
        "planned_operations_match_session_plan": _exact_counter(
            planned_operations, driver_counters["started_top_level_operations"]
        ),
        "started_operations_match_client_rows": _exact_counter(
            driver_counters["started_top_level_operations"], operation_rows
        ),
        "completed_operations_match_client_rows": _exact_counter(
            driver_counters["completed_top_level_operations"],
            sum(bool(row.get("t_end")) for row in requests),
        ),
        "session_censor_counter_matches_rows": _exact_counter(
            driver_counters["session_censored"], session_censored
        ),
        "request_censor_counter_matches_rows": _exact_counter(
            driver_counters["request_censored"], request_censored
        ),
    }
    if not trace_parity["full_event_parity"]:
        raise ValueError(f"{run_id} executed session schedule differs from arrival trace")
    if not all(session_checks.values()):
        raise ValueError(f"{run_id} raw driver/session/client counters do not conserve")

    period = summarize_request_population(
        requests, trace_origin, trace_origin + duration
    )
    node_coverage, node_panel_values = node_panel(node_rows)
    frontend_spans = [
        row for row in spans
        if row.get("service") == "frontend"
        and (timestamp := finite_number(row.get("timestamp"))) is not None
        and trace_origin <= timestamp < trace_origin + duration
    ]
    unique_span_ids = {
        (row.get("trace_id"), row.get("span_id")) for row in frontend_spans
    }
    if any(
        finite_number(row.get("latency_ms")) is None
        or not row.get("trace_id")
        or not row.get("span_id")
        for row in frontend_spans
    ):
        raise ValueError(f"{run_id} frontend spans have missing identity/latency")
    if not period["operation_starts"]:
        raise ValueError(f"{run_id} has no client operation starts in registered period")
    chain_lengths = [request_chain_length(row) for row in requests if (
        (timestamp := finite_number(row.get("t_start"))) is not None
        and trace_origin <= timestamp < trace_origin + duration
    )]
    valid_chain_lengths = [value for value in chain_lengths if value is not None]
    sampling_probability = float(meta["trace_sampling_percentage"]) / 100.0
    windows = build_windows(
        requests, node_panel_values, trace_origin, duration, run_id, "D1_TRAIN"
    )
    complete_windows = sum(
        row["population"]["status"] == "COMPLETE" for row in windows
    )
    unique_frontend_spans = {}
    for row in frontend_spans:
        identity = (row["trace_id"], row["span_id"])
        unique_frontend_spans.setdefault(identity, row)
    spans_by_window = Counter(
        int((float(row["timestamp"]) - trace_origin) // WINDOW_SEC)
        for row in unique_frontend_spans.values()
    )
    frontend_trace_window_counts = [
        spans_by_window[index] for index in range(duration // WINDOW_SEC)
    ]
    span_latency_by_window: dict[int, list[float]] = defaultdict(list)
    for row in unique_frontend_spans.values():
        index = int((float(row["timestamp"]) - trace_origin) // WINDOW_SEC)
        latency = finite_number(row["latency_ms"])
        if latency is not None:
            span_latency_by_window[index].append(latency)
    sampled_span_window_p95 = [
        nearest_rank(span_latency_by_window.get(index, []))
        for index in range(duration // WINDOW_SEC)
    ]
    output = {
        "run_id": run_id,
        "scenario": meta["scenario"],
        "split": "TRAIN",
        "load_multiplier": meta["load_multiplier"],
        "actual_trace_start_epoch": trace_origin,
        "duration_sec": duration,
        "registered_window_sec": int(meta["profiling"]["window_sec"]),
        "window_count": len(windows),
        "trace_parity": trace_parity,
        "driver_counters": driver_counters,
        "raw_conservation_checks": session_checks,
        "session_emission": {
            "actual_start_records": sum(bool(row.get("actual_start_ts")) for row in sessions),
            "dropped": driver_counters["dropped_sessions"],
            "unfinished": driver_counters["unfinished_sessions"],
            "session_censored": session_censored,
            "request_censored_in_artifact": request_censored,
            "scheduled_to_actual_lag_ms": {
                "count": sum(
                    finite_number(row.get("lag_ms")) is not None for row in sessions
                ),
                "max": max(
                    (finite_number(row.get("lag_ms")) for row in sessions
                     if finite_number(row.get("lag_ms")) is not None),
                    default=None,
                ),
            },
        },
        "client_operation_population": {
            "unit": meta["request_count_unit"],
            "all_recorded_top_level_operations": operation_rows,
            "operations_in_registered_start_cohort": period["operation_starts"],
            "redirect_chain_http_attempts_in_start_cohort": (
                sum(valid_chain_lengths) if valid_chain_lengths else None
            ),
            "period_start_cohort": period,
            "window_start_cohort": {
                "expected_windows": len(windows),
                "complete_windows": complete_windows,
                "no_traffic_windows": sum(
                    row["population"]["status"] == "NO_TRAFFIC" for row in windows
                ),
                "missing_telemetry_windows": sum(
                    row["population"]["status"] in {
                        "MISSING_TELEMETRY", "CENSORED_NO_LATENCY",
                    } for row in windows
                ),
                "p95_ms_per_window": [
                    row["population"]["p95_ms_nearest_rank"] for row in windows
                ],
                "window_p95_summary_ms": {
                    "min": min(
                        value for row in windows
                        if (value := row["population"]["p95_ms_nearest_rank"]) is not None
                    ),
                    "median": float(np.median([
                        value for row in windows
                        if (value := row["population"]["p95_ms_nearest_rank"]) is not None
                    ])),
                    "max": max(
                        value for row in windows
                        if (value := row["population"]["p95_ms_nearest_rank"]) is not None
                    ),
                    "windows_p95_over_300_ms": sum(
                        (row["population"]["p95_ms_nearest_rank"] or 0) > 300
                        for row in windows
                    ),
                    "windows_p95_over_500_ms": sum(
                        (row["population"]["p95_ms_nearest_rank"] or 0) > 500
                        for row in windows
                    ),
                },
            },
        },
        "trace_measurement": {
            "sampling_probability_from_meta": sampling_probability,
            "frontend_raw_span_rows_in_period": len(frontend_spans),
            "frontend_unique_spans_in_period": len(unique_span_ids),
            "frontend_duplicate_span_rows": len(frontend_spans) - len(unique_span_ids),
            "frontend_trace_available_windows": sum(
                count > 0 for count in frontend_trace_window_counts
            ),
            "frontend_trace_windows_expected": len(frontend_trace_window_counts),
            "frontend_spans_per_window_min": min(frontend_trace_window_counts),
            "frontend_spans_per_window_median": float(np.median(frontend_trace_window_counts)),
            "frontend_windows_at_least_registered_minimum": sum(
                count >= int(meta["profiling"]["min_frontend_spans"])
                for count in frontend_trace_window_counts
            ),
            "registered_min_frontend_spans_per_window": int(
                meta["profiling"]["min_frontend_spans"]
            ),
            "reported_jaeger_query_failures": len(report.get("jaeger_failed_queries", [])),
            "reported_jaeger_truncated_windows": report.get("jaeger_truncated_windows"),
            "frontend_sampled_server_span_period_p95_ms": nearest_rank([
                float(row["latency_ms"]) for row in unique_frontend_spans.values()
            ]),
            "frontend_sampled_server_span_window_p95_ms": sampled_span_window_p95,
            "frontend_windows_without_sampled_spans": sum(
                value is None for value in sampled_span_window_p95
            ),
            "span_to_top_level_operation_ratio": len(unique_span_ids) / period["operation_starts"],
            "uniform_per_hop_sampling_expected_ratio": (
                sampling_probability * sum(valid_chain_lengths)
                / (len(valid_chain_lengths) or 1)
            ),
            "sample_adequacy_claim": (
                "descriptive counts only; spans are 10% sampled and do not establish "
                "client-operation p95 precision"
            ),
        },
        "node_metric_coverage": node_coverage,
        "frontend_replica_support": dict(Counter(
            str(int(row["frontend_replicas_asof"]))
            for row in windows if row["frontend_replicas_asof"] is not None
        )),
        "raw_input_sha256": raw_hashes,
        "registered_code_sha256": meta.get("code_sha256", {}),
    }
    return output, windows


def load_d2_runs() -> tuple[list[dict], dict]:
    for path in (D2_CLIENT_ARCHIVE, D2_ANALYSIS_ARCHIVE):
        if not path.is_file():
            raise FileNotFoundError(path)
    client_archive_hash = sha256_file(D2_CLIENT_ARCHIVE)
    analysis_archive_hash = sha256_file(D2_ANALYSIS_ARCHIVE)
    output = []
    member_hashes = {}
    with zipfile.ZipFile(D2_CLIENT_ARCHIVE) as client_zip, zipfile.ZipFile(
        D2_ANALYSIS_ARCHIVE
    ) as analysis_zip:
        client_names = set(client_zip.namelist())
        analysis_names = set(analysis_zip.namelist())
        prefixes = sorted({
            name.split("/", 1)[0] for name in client_names
            if name.endswith("/client_requests.csv")
        })
        if len(prefixes) != 6:
            raise ValueError(f"expected six D2 pilot development runs, got {len(prefixes)}")
        for prefix in prefixes:
            client_name = f"{prefix}/client_requests.csv"
            events_name = f"{prefix}/capacity_events.jsonl"
            node_name = f"{prefix}/node_metrics.csv"
            windows_name = f"{prefix}/pilot_client_windows_30s.csv"
            required = (
                (client_name, client_names),
                (events_name, analysis_names),
                (node_name, analysis_names),
                (windows_name, analysis_names),
            )
            missing = [name for name, names in required if name not in names]
            if missing:
                raise FileNotFoundError("D2 development artifacts missing: " + ", ".join(missing))
            client_bytes = client_zip.read(client_name)
            event_bytes = analysis_zip.read(events_name)
            node_bytes = analysis_zip.read(node_name)
            windows_bytes = analysis_zip.read(windows_name)
            events = [
                json.loads(line) for line in event_bytes.decode("utf-8-sig").splitlines()
                if line.strip()
            ]
            starts = [event for event in events if event.get("kind") == "start"]
            if len(starts) != 1:
                raise ValueError(f"{prefix} must contain exactly one actual trace start event")
            profile = starts[0].get("profile", {})
            if profile.get("role") != "pilot_development" or profile.get("split") != "pilot_development":
                raise PermissionError(f"{prefix} is not D2 development evidence")
            if profile.get("scenario") != "mmpp":
                raise ValueError(f"{prefix} D2 scenario differs from the declared pilot")
            origin = finite_number(starts[0].get("origin"))
            duration = int(profile["duration_sec"])
            window_sec = int(profile["window_sec"])
            if origin is None or window_sec != WINDOW_SEC:
                raise ValueError(f"{prefix} has invalid D2 clock/window contract")
            action_starts = {
                int(event["index"]): event for event in events
                if event.get("kind") == "action_start"
            }
            snapshots = [
                event for event in events if event.get("kind") == "snapshot"
            ]
            scale_transitions = []
            commands = [
                event for event in events if event.get("kind") == "command"
            ]
            for command in commands:
                action = action_starts.get(int(command["index"]), {})
                service = command["service"]
                target = int(command["desired"])
                before = action.get("before", {}).get(service, {})
                previous = int(before.get("desired", target))
                completed = finite_number(command.get("completed_epoch"))
                ready_snapshot = next((
                    snapshot for snapshot in snapshots
                    if completed is not None
                    and float(snapshot["epoch"]) >= completed
                    and snapshot.get("state", {}).get(service, {}).get("desired") == target
                    and snapshot["state"][service].get("ready") == target
                    and snapshot["state"][service].get("available") == target
                    and snapshot["state"][service].get("pending") == 0
                ), None)
                scale_transitions.append({
                    "service": service,
                    "from_desired": previous,
                    "to_desired": target,
                    "direction": "up" if target > previous else "down",
                    "command_completed_epoch": completed,
                    "first_desired_ready_available_snapshot_epoch": (
                        float(ready_snapshot["epoch"]) if ready_snapshot else None
                    ),
                    "completion_to_snapshot_upper_bound_sec": (
                        float(ready_snapshot["epoch"]) - completed
                        if ready_snapshot and completed is not None else None
                    ),
                    "terminating_pods_measured": False,
                    "evidence_role": "D2_DEVELOPMENT_NOT_TRAIN",
                })
            if not commands and any(
                int(action["target"][service])
                != int(action["before"][service]["desired"])
                for action in action_starts.values()
                for service in action.get("target", {})
                if service in action.get("before", {})
            ):
                raise ValueError(f"{prefix} changed its target without a recorded command")
            requests = read_csv_bytes(client_bytes)
            node_rows = read_csv_bytes(node_bytes)
            pilot_rows = read_csv_bytes(windows_bytes)
            steady_exclusions = {
                int(row["steady_exclusion_sec"]) for row in pilot_rows
            }
            stability = {}
            for row in pilot_rows:
                index = round((float(row["window_start_epoch"]) - origin) / WINDOW_SEC)
                if 0 <= index < duration // WINDOW_SEC:
                    stability[index] = {
                        "stable": row["stable"].strip().lower() == "true",
                        "phase_level": row["phase_level"],
                        "steady_exclusion_sec": int(row["steady_exclusion_sec"]),
                    }
            coverage, panel = node_panel(node_rows)
            windows = build_windows(
                requests, panel, origin, duration, prefix, "D2_DEVELOPMENT",
                pilot_stability=stability,
            )
            period = summarize_request_population(requests, origin, origin + duration)
            output.append({
                "run_id": prefix,
                "scenario": profile["scenario"],
                "focus_service": profile.get("focus_service"),
                "sequence": profile.get("sequence"),
                "duration_sec": duration,
                "actual_trace_start_epoch": origin,
                "steady_exclusion_sec_by_window_sec": sorted(steady_exclusions),
                "window_count": len(windows),
                "client_start_cohort_period": period,
                "client_start_cohort_window_p95_ms": [
                    row["population"]["p95_ms_nearest_rank"] for row in windows
                ],
                "complete_windows": sum(
                    row["population"]["status"] == "COMPLETE" for row in windows
                ),
                "stable_windows": sum(row["pilot_stable"] is True for row in windows),
                "transition_or_unstable_windows": sum(row["pilot_stable"] is False for row in windows),
                "scale_transition_evidence": {
                    "commands_recorded": len(commands),
                    "action_starts_without_scale_command": (
                        len(action_starts) - len(commands)
                    ),
                    "transitions": scale_transitions,
                    "drain_claim": "unsupported; the D2 snapshots do not measure terminating Pods or in-flight drain completion",
                },
                "node_metric_coverage": coverage,
                "raw_input_sha256": {
                    client_name: sha256_bytes(client_bytes),
                    events_name: sha256_bytes(event_bytes),
                    node_name: sha256_bytes(node_bytes),
                    windows_name: sha256_bytes(windows_bytes),
                },
            })
            member_hashes.update(output[-1]["raw_input_sha256"])
            output[-1]["model_windows"] = windows
    provenance = {
        "client_archive_sha256": client_archive_hash,
        "analysis_archive_sha256": analysis_archive_hash,
        "member_sha256": member_hashes,
    }
    return output, provenance


def _strip_model_windows(run: dict) -> dict:
    return {key: value for key, value in run.items() if key != "model_windows"}


def evaluate(campaign_root: Path = D1_ROOT) -> dict:
    manifest_path = campaign_root / "campaign_order.json"
    manifest = read_json(manifest_path)
    executions = [
        entry for entry in manifest.get("executions", [])
        if entry.get("split") == "train" and entry.get("role") == "study"
    ]
    if len(executions) != 11 or len({entry.get("cell_id") for entry in executions}) != 11:
        raise ValueError("expected exactly 11 unique D1 TRAIN study executions")
    d1_runs = []
    d1_windows = []
    for execution in executions:
        summary, windows = analyze_d1_execution(execution)
        d1_runs.append(summary)
        d1_windows.extend(windows)
    if any(row["population"]["status"] != "COMPLETE" for row in d1_windows):
        raise ValueError("D1 TRAIN has empty/censored/missing start-cohort windows")
    d1_cv = model_evaluation(
        d1_windows, d1_windows, "run_id", leave_one_group_out=True
    )
    d2_runs, d2_provenance = load_d2_runs()
    d2_windows = [
        window for run in d2_runs for window in run["model_windows"]
        if window["population"]["status"] == "COMPLETE"
    ]
    d1_support = {
        "operation_starts_per_sec": {
            "min": min(row["operation_starts_per_sec"] for row in d1_windows),
            "max": max(row["operation_starts_per_sec"] for row in d1_windows),
        },
        "frontend_replicas": sorted({
            int(row["frontend_replicas_asof"]) for row in d1_windows
            if row["frontend_replicas_asof"] is not None
        }),
    }
    d2_support = {
        "operation_starts_per_sec": {
            "min": min(row["operation_starts_per_sec"] for row in d2_windows),
            "max": max(row["operation_starts_per_sec"] for row in d2_windows),
        },
        "frontend_replicas": sorted({
            int(row["frontend_replicas_asof"]) for row in d2_windows
            if row["frontend_replicas_asof"] is not None
        }),
    }
    d2_evaluation = model_evaluation(d1_windows, d2_windows, "run_id")
    startup_reference = read_json(
        ROOT / "research" / "control_simulator_defaults_v1.json"
    )["startup_support"]
    for run in d2_runs:
        for transition in run["scale_transition_evidence"]["transitions"]:
            support = startup_reference.get(transition["service"])
            transition["d1_train_startup_upper_bound_sec"] = (
                support["observed_upper_bound_sec"]
                if transition["direction"] == "up" and support is not None
                else None
            )
    bridge_by_scenario = defaultdict(list)
    for row in d1_runs:
        trace = row["trace_measurement"]
        bridge_by_scenario[row["scenario"]].append(
            trace["span_to_top_level_operation_ratio"]
        )
    bridge = {}
    pooled_operations = sum(
        row["client_operation_population"]["operations_in_registered_start_cohort"]
        for row in d1_runs
    )
    pooled_spans = sum(
        row["trace_measurement"]["frontend_unique_spans_in_period"]
        for row in d1_runs
    )
    for scenario, ratios in sorted(bridge_by_scenario.items()):
        bridge[scenario] = {
            "execution_count": len(ratios),
            "mean_execution_span_per_operation_ratio": sum(ratios) / len(ratios),
            "min_execution_ratio": min(ratios),
            "max_execution_ratio": max(ratios),
        }
    existing_bridge = MeasurementBridgeConfig().c_op_global
    return {
        "schema": "control-response-comparison-train-v3",
        "data_policy": {
            "d1_used": "registered D1 TRAIN study executions only",
            "d1_train_execution_count": len(d1_runs),
            "d2_used": "D2 MMPP pilot_development raw outputs; held out from fitting",
            "d2_development_execution_count": len(d2_runs),
            "validation_used_for_fit": False,
            "sealed_test_read": False,
            "p2_outcomes_read": False,
            "ppo_training": False,
            "kubernetes_mutation": False,
        },
        "measurement_contract": {
            "period_estimand": (
                "nearest-rank p95 of all non-censored top-level client operations "
                "whose t_start lies in [actual_trace_start, actual_trace_start+duration)"
            ),
            "window_estimand": (
                "the same start-cohort population independently within each fixed "
                "30-second interval on the actual driver clock; no pooling of window p95s"
            ),
            "p95_definition": (
                "nearest-rank, all recorded latencies including observed HTTP/transport "
                "errors and timeouts; right-censored operations excluded and counted"
            ),
            "p95_slo_context": {
                "300_ms": "forecast_data.py sampled frontend server-span label threshold",
                "500_ms": "P2 v3 registered client-operation start-cohort p95 threshold",
                "10000_ms": "D1/P2 safety abort threshold, not an SLO",
            },
            "trace_sampling": (
                "Trace availability, reported Jaeger query failures/truncation, and "
                "sample counts are separate; sampled frontend spans are not client p95."
            ),
        },
        "executed_trace_and_session_accounting": d1_runs,
        "measurement_bridge_diagnostic": {
            "pooled_d1_train_frontend_spans_per_client_operation": (
                pooled_spans / pooled_operations
            ),
            "per_workload_execution_summary": bridge,
            "current_adapter_c_op_global": existing_bridge,
            "interpretation": (
                "Descriptive TRAIN ratio; it depends on executed redirect-hop mix and "
                "10% span sampling. It is not a validated universal conversion coefficient."
            ),
            "uniform_per_hop_sampling_expected_ratio_is_reported_per_run": True,
        },
        "resource_and_lifecycle_support": {
            "d1_node_metric_coverage_is_unique_service_timestamp_metric_keyed": True,
            "d1_frontend_replica_support_by_run": {
                row["run_id"]: row["frontend_replica_support"] for row in d1_runs
            },
            "d1_operating_support": d1_support,
            "d2_development_support": d2_support,
            "d2_lies_outside_d1_load_support": (
                d2_support["operation_starts_per_sec"]["max"]
                < d1_support["operation_starts_per_sec"]["min"]
            ),
        },
        "d2_lifecycle_development_evidence": {
            run["run_id"]: run["scale_transition_evidence"]
            for run in d2_runs
        },
        "d1_train_startup_upper_bounds_sec": {
            service: support["observed_upper_bound_sec"]
            for service, support in startup_reference.items()
        },
        "response_surface_comparison": {
            "common_evaluation_population": (
                "Only complete windows with previous-window client load, a current "
                "replica sample no older than one 10s scrape interval, and all three "
                "prior-window CPU samples available; every model is evaluated on this "
                "identical population."
            ),
            "window_eligibility": {
                "d1_train": summarize_model_window_eligibility(d1_windows),
                "d2_development": summarize_model_window_eligibility([
                    window for run in d2_runs for window in run["model_windows"]
                ]),
            },
            "same_window_load_models": (
                "Retrospective explanatory diagnostics: current-window operation starts "
                "overlap the current-window p95 target and are unavailable at its start."
            ),
            "lagged_model": (
                "One lightweight decision-time diagnostic uses previous-window operation "
                "starts divided by replicas observed at current-window start. It is still "
                "observational and does not estimate an action-conditioned outcome."
            ),
            "uncertainty_unit": (
                "Report per-execution errors and execution-macro MAE; overlapping windows "
                "are not independent replicates."
            ),
            "d1_leave_one_execution_out": d1_cv,
            "d2_development_transfer_no_refit": d2_evaluation,
            "d2_run_summaries": [
                _strip_model_windows(run) for run in d2_runs
            ],
            "unsupported_estimands": [
                "action-conditioned CPU consumption",
                "counterfactual HTTP error response",
                "PPO transition-policy value",
                "causal service-specific replica effect",
            ],
        },
        "provenance": {
            "campaign_order_sha256": sha256_file(manifest_path),
            "d2_archives": d2_provenance,
            "adapter_source_sha256": sha256_file(
                ROOT / "modeling-common" / "gatgru_measurement_adapter.py"
            ),
            "forecast_data_source_sha256": sha256_file(
                ROOT / "modeling-common" / "forecast_data.py"
            ),
            "predictive_sizing_source_sha256": sha256_file(
                ROOT / "modeling-common" / "predictive_sizing.py"
            ),
        },
        "baseline_readiness": {
            "static": {
                "status": "ORIGINAL_SNAPSHOT_AVAILABLE",
                "definition": (
                    "Authoritative pre-mutation inventory recorded per pair; it anchors "
                    "the initial state but is not a measured static-comparator outcome."
                ),
                "comparative_effect_result": "NOT_AVAILABLE",
            },
            "hpa": {
                "status": "NOT_COMPARED",
                "reason": (
                    "P2 requires competing HPA absence; a real HPA comparator requires "
                    "a separate approved campaign, not concurrent ownership."
                ),
            },
            "predictive_heuristic": {
                "status": "CODE_AVAILABLE_SHADOW_ONLY",
                "source": "modeling-common/predictive_sizing.py",
                "forecast_horizon_sec": 60,
                "target_cpu_utilization": 0.70,
                "default_cpu_population_mapping_verified": False,
                "fail_closed_when_mapping_unverified": True,
                "cluster_mutation": False,
                "comparative_effect_result": "NOT_AVAILABLE",
            },
        },
        "research_limits": [
            "D1 TRAIN uses fixed scheduled interventions and a reused seed across workloads.",
            "LOEO holds out executions; 30-second windows are not independent replicates.",
            (
                "D2 is development-only and MMPP-only. Its univariate operation-rate "
                "range overlaps D1 TRAIN, but conditional support by workload, replica "
                "state, and background state is not established."
            ),
            "P2 primarily identifies steady-state frontend 1-to-2 replica effects after readiness.",
            "P2 does not identify transient PPO policy dynamics, queue recovery, or general joint-service effects.",
            "No P2 outcome was used to fit this response surface or freeze the candidate.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research" / "control_response_comparison_train_v3.json",
    )
    args = parser.parse_args(argv)
    payload = evaluate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(json.dumps({
        "output": str(args.output),
        "d1_train_runs": payload["data_policy"]["d1_train_execution_count"],
        "d2_development_runs": payload["data_policy"]["d2_development_execution_count"],
        "d1_period_p95_ms": {
            row["run_id"]: row["client_operation_population"]["period_start_cohort"]["p95_ms_nearest_rank"]
            for row in payload["executed_trace_and_session_accounting"]
        },
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
