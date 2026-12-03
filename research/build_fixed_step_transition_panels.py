#!/usr/bin/env python3
"""Build fixed-step D1 TRAIN panels without fitting a predictive model."""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
EVIDENCE_ROOT = ROOT / "research" / "transition_inflight_evidence"
DEFAULT_OUTPUT = ROOT / "research" / "fixed_step_d1_train_v3"
CONTROLLED_SERVICES = (
    "frontend", "cartservice", "currencyservice",
    "productcatalogservice", "recommendationservice",
)
INVENTORY_SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice",
    "currencyservice", "emailservice", "paymentservice",
    "productcatalogservice", "recommendationservice", "redis-cart",
    "shippingservice",
)
STEP_SEC = 10
DECISION_SEC = 30
MIN_CLIENT_P95_N = 20
CAPACITY_MAX_AGE_SEC = 10.0
NODE_MAX_AGE_SEC = 10.0
INFLIGHT_MAX_AGE_SEC = 2.0
RAW_FILES = (
    "meta.json",
    "driver_report.json",
    "capacity_events.jsonl",
    "arrival_trace.csv",
    "designed_rate.csv",
    "node_metrics.csv",
    "cpu_counter_10s.csv",
    "service_metrics.csv",
    "edge_metrics.csv",
    "locust_stats_history.csv",
    "collect_report.json",
    "client_requests.csv",
    "sessions.csv",
    "in_flight.csv",
    "client_windows_30s.csv",
    "node_windows_30s.csv",
    "service_windows_30s.csv",
)


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"refusing to write an empty panel: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def _as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def _at_or_before(
    series: list[tuple[float, dict[str, Any]]],
    timestamps: list[float],
    target: float,
    max_age: float,
) -> tuple[dict[str, Any] | None, float | None]:
    index = bisect.bisect_right(timestamps, target) - 1
    if index < 0:
        return None, None
    timestamp, value = series[index]
    age = target - timestamp
    if age < -1e-6 or age > max_age:
        return None, age
    return value, age


def _linear_quantile(values: list[float], q: float = 0.95) -> float | None:
    ordered = sorted(value for value in values if math.isfinite(value))
    if len(ordered) < MIN_CLIENT_P95_N:
        return None
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _load_commands() -> list[dict[str, Any]]:
    path = EVIDENCE_ROOT / "transition_commands.csv"
    rows = [
        row for row in _read_csv(path)
        if row.get("source") == "D1" and row.get("split", "").lower() == "train"
    ]
    for row in rows:
        row["command_epoch"] = _number(row.get("command_epoch"))
        row["action_index"] = int(row["action_index"])
        row["from_ready"] = int(row["from_ready"])
        row["delta_replicas"] = int(row["delta_replicas"])
        row["from_desired"] = int(row["from_desired"])
        row["to_desired"] = int(row["to_desired"])
        row["background_replicas_before"] = json.loads(row["background_replicas_before"])
    return rows


def _validate_train_manifest() -> tuple[list[dict[str, Any]], Path]:
    manifest_path = CAMPAIGN_ROOT / "campaign_order.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    train = [
        row for row in manifest.get("executions", [])
        if row.get("split") == "train" and row.get("role") == "study"
    ]
    ids = [row.get("cell_id") for row in train]
    if len(train) != 11 or len(set(ids)) != 11 or any(not item for item in ids):
        raise ValueError("expected exactly 11 unique D1 TRAIN study executions")
    return train, manifest_path


def _prepare_request_windows(
    rows: list[dict[str, str]], origin: float, duration: float
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ten_count = int(duration // STEP_SEC)
    thirty_count = int(duration // DECISION_SEC)
    ten = [{
        "client_starts": 0,
        "client_completions": 0,
        "client_http_errors": 0,
        "client_transport_errors": 0,
        "client_timeouts": 0,
        "client_unfinished_starts": 0,
    } for _ in range(ten_count)]
    thirty = [{
        "client_starts": 0,
        "client_completions": 0,
        "client_http_errors": 0,
        "client_transport_errors": 0,
        "client_timeouts": 0,
        "client_unfinished_starts": 0,
        "_completion_latencies": [],
        "_start_cohort_latencies": [],
    } for _ in range(thirty_count)]

    for row in rows:
        start = _number(row.get("t_start"))
        if start is None or not origin <= start < origin + duration:
            continue
        start_offset = start - origin
        ten_index = int(start_offset // STEP_SEC)
        thirty_index = int(start_offset // DECISION_SEC)
        if ten_index >= ten_count or thirty_index >= thirty_count:
            continue
        end = _number(row.get("t_end"))
        censored_at = _number(row.get("censored_at"))
        latency = _number(row.get("latency_ms"))
        status = _number(row.get("status"))
        error = str(row.get("error") or "").strip().lower()
        completed = end is not None and (censored_at is None or end < censored_at)
        is_http_error = status is not None and status >= 400
        is_timeout = "timeout" in error or "timed out" in error
        is_transport_error = bool(error) and not is_http_error
        for bucket in (ten[ten_index], thirty[thirty_index]):
            bucket["client_starts"] += 1
            bucket["client_http_errors"] += int(is_http_error)
            bucket["client_transport_errors"] += int(is_transport_error)
            bucket["client_timeouts"] += int(is_timeout)
            bucket["client_unfinished_starts"] += int(not completed)
        if completed:
            if end is not None and origin <= end < origin + duration:
                completion_index = min(ten_count - 1, int((end - origin) // STEP_SEC))
                ten[completion_index]["client_completions"] += 1
                completion_30_index = min(
                    thirty_count - 1, int((end - origin) // DECISION_SEC)
                )
                thirty[completion_30_index]["client_completions"] += 1
                if latency is not None:
                    thirty[completion_30_index]["_completion_latencies"].append(latency)
            if latency is not None:
                thirty[thirty_index]["_start_cohort_latencies"].append(latency)

    for row in thirty:
        completion_values = row.pop("_completion_latencies")
        cohort_values = row.pop("_start_cohort_latencies")
        row["completion_cohort_latency_n"] = len(completion_values)
        row["completion_cohort_p95_ms"] = _linear_quantile(completion_values)
        row["completion_cohort_p95_available"] = (
            len(completion_values) >= MIN_CLIENT_P95_N
        )
        row["start_cohort_latency_n"] = len(cohort_values)
        row["start_cohort_p95_ms"] = _linear_quantile(cohort_values)
        row["start_cohort_p95_available"] = len(cohort_values) >= MIN_CLIENT_P95_N
    return ten, thirty


def _prepare_counter_rates(rows: list[dict[str, str]]) -> dict[str, list[tuple[float, float]]]:
    series: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        try:
            labels = json.loads(row["series_id"])
        except (KeyError, json.JSONDecodeError):
            continue
        if labels.get("container") not in {"server", "redis"}:
            continue
        timestamp = _number(row.get("timestamp"))
        counter = _number(row.get("cpu_seconds_total"))
        if timestamp is not None and counter is not None:
            series[(row["service"], row["series_id"])].append((timestamp, counter))
    rates: dict[str, dict[float, float]] = defaultdict(lambda: defaultdict(float))
    for (service, _), samples in series.items():
        samples.sort()
        for (old_time, old_counter), (new_time, new_counter) in zip(samples, samples[1:]):
            elapsed = new_time - old_time
            delta = new_counter - old_counter
            if 0 < elapsed <= 20 and delta >= 0:
                rates[service][new_time] += delta / elapsed
    return {
        service: sorted((time, rate) for time, rate in values.items())
        for service, values in rates.items()
    }


def _snapshot_series(events: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any]]]:
    snapshots = []
    for event in events:
        if event.get("kind") != "snapshot":
            continue
        timestamp = _number(event.get("epoch"))
        state = event.get("state")
        if timestamp is not None and isinstance(state, dict):
            snapshots.append((timestamp, state))
    snapshots.sort(key=lambda item: item[0])
    return snapshots


def _node_series(
    rows: list[dict[str, str]]
) -> dict[str, list[tuple[float, dict[str, Any]]]]:
    result: dict[str, list[tuple[float, dict[str, Any]]]] = defaultdict(list)
    seen = set()
    for row in rows:
        timestamp = _number(row.get("timestamp"))
        service = row.get("service")
        if timestamp is None or not service:
            continue
        key = (service, timestamp)
        if key in seen:
            raise ValueError(f"duplicate node metric timestamp: {key}")
        seen.add(key)
        result[service].append((timestamp, row))
    for values in result.values():
        values.sort(key=lambda item: item[0])
    return result


def _inflight_series(rows: list[dict[str, str]]) -> list[tuple[float, dict[str, Any]]]:
    result = []
    for row in rows:
        timestamp = _number(row.get("timestamp"))
        if timestamp is not None:
            result.append((timestamp, row))
    return sorted(result, key=lambda item: item[0])


def _rate_mean(rates: list[dict[str, str]], begin: float, end: float) -> float | None:
    values = [
        value for row in rates
        if (time_value := _number(row.get("t"))) is not None
        and begin <= time_value < end
        and (value := _number(row.get("expected_rps"))) is not None
    ]
    return sum(values) / len(values) if values else None


def _action_for_interval(
    commands: list[dict[str, Any]], begin: float, end: float
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    action_services = set(CONTROLLED_SERVICES)
    for command in commands:
        action_services.update(command.get("background_replicas_before", {}))
        action_services.update(command.get("target_replicas_after", {}))
        action_services.add(command["service"])
    vector = {service: 0 for service in sorted(action_services)}
    events = []
    for command in commands:
        timestamp = command["command_epoch"]
        if timestamp is not None and begin <= timestamp < end:
            service = command["service"]
            if service not in vector:
                raise ValueError(f"unrecognized controlled action service: {service}")
            vector[service] += command["delta_replicas"]
            events.append({
                "epoch": timestamp,
                "action_index": command["action_index"],
                "service": service,
                "from_desired": command["from_desired"],
                "from_ready": command["from_ready"],
                "to_desired": command["to_desired"],
                "delta_replicas": command["delta_replicas"],
                "action_group_id": command.get("action_group_id"),
                "action_epoch": command.get("action_epoch"),
                "command_started_epoch": command.get("command_started_epoch"),
                "command_completed_epoch": command.get("command_completed_epoch"),
                "source_desired_vector_before": command["background_replicas_before"],
                "target_desired_vector_after": command.get("target_replicas_after"),
                "changed_services": command.get("changed_services"),
                "changed_service_count": command.get("changed_service_count"),
                "isolated_single_service_action": command.get(
                    "isolated_single_service_action"
                ),
            })
    return vector, events


def _capacity_observation(
    snapshots: list[tuple[float, dict[str, Any]]],
    snapshot_times: list[float],
    timestamp: float,
) -> tuple[dict[str, Any] | None, float | None]:
    return _at_or_before(
        snapshots, snapshot_times, timestamp, CAPACITY_MAX_AGE_SEC
    )


def _metric_observation(
    series: list[tuple[float, dict[str, Any]]] | None,
    timestamp: float,
    max_age: float,
) -> tuple[dict[str, Any] | None, float | None]:
    if not series:
        return None, None
    return _at_or_before(series, [item[0] for item in series], timestamp, max_age)


def _append_state(
    row: dict[str, Any],
    prefix: str,
    timestamp: float,
    snapshots: list[tuple[float, dict[str, Any]]],
    snapshot_times: list[float],
    node_series: dict[str, list[tuple[float, dict[str, Any]]]],
    counter_rates: dict[str, list[tuple[float, float]]],
) -> None:
    snapshot, snapshot_age = _capacity_observation(
        snapshots, snapshot_times, timestamp
    )
    row[f"{prefix}capacity_snapshot_age_sec"] = snapshot_age
    states = snapshot if isinstance(snapshot, dict) else {}
    row[f"{prefix}capacity_inventory_json"] = (
        json.dumps(states, separators=(",", ":"), sort_keys=True) if states else None
    )
    observed_totals = []
    desired_totals = []
    ready_totals = []
    pending_totals = []
    for service in INVENTORY_SERVICES:
        state = states.get(service)
        available = isinstance(state, dict)
        for field in ("desired", "ready", "pending", "available", "total"):
            value = _number(state.get(field)) if available else None
            row[f"{prefix}{field}_{service}"] = value
            if value is not None:
                if field == "desired":
                    desired_totals.append(value)
                elif field == "ready":
                    ready_totals.append(value)
                elif field == "pending":
                    pending_totals.append(value)
                elif field == "total":
                    observed_totals.append(value)
        row[f"{prefix}capacity_state_available_{service}"] = available
        row[f"{prefix}terminating_{service}"] = None
        row[f"{prefix}terminating_observable_{service}"] = False
        row[f"{prefix}pod_uids_{service}"] = None
        row[f"{prefix}pod_uids_observable_{service}"] = False
    inventory_complete = all(service in states for service in INVENTORY_SERVICES)
    observed_total = sum(observed_totals) if observed_totals else None
    row[f"{prefix}observed_snapshot_desired_total"] = (
        sum(desired_totals) if desired_totals else None
    )
    row[f"{prefix}observed_snapshot_ready_total"] = (
        sum(ready_totals) if ready_totals else None
    )
    row[f"{prefix}observed_snapshot_pending_total"] = (
        sum(pending_totals) if pending_totals else None
    )
    row[f"{prefix}observed_snapshot_total_sum"] = observed_total
    row[f"{prefix}physical_inventory_complete"] = inventory_complete
    row[f"{prefix}pod_budget_limit"] = 17
    row[f"{prefix}budget_status"] = (
        "lower_bound_violation"
        if observed_total is not None and observed_total > 17
        else "unknown_incomplete_inventory"
        if not inventory_complete
        else "within_observed_inventory"
    )

    for service, series in node_series.items():
        measured, age = _metric_observation(series, timestamp, NODE_MAX_AGE_SEC)
        row[f"{prefix}node_metric_age_sec_{service}"] = age
        row[f"{prefix}node_metric_available_{service}"] = measured is not None
        for field in (
            "cpu_cores", "cpu_sidecar_cores", "cpu_throttle_ratio",
            "mem_bytes", "net_rx_bps", "net_tx_bps", "cpu_request_cores",
            "cpu_limit_cores", "replicas", "replicas_desired",
        ):
            row[f"{prefix}{field}_{service}"] = (
                _number(measured.get(field)) if measured is not None else None
            )
        rates = counter_rates.get(service, [])
        rate, rate_age = _metric_observation(
            [(t, {"cpu_counter_rate_cores": value}) for t, value in rates],
            timestamp,
            NODE_MAX_AGE_SEC,
        )
        row[f"{prefix}cpu_counter_rate_cores_{service}"] = (
            _number(rate.get("cpu_counter_rate_cores")) if rate else None
        )
        row[f"{prefix}cpu_counter_rate_age_sec_{service}"] = rate_age
        row[f"{prefix}cpu_counter_rate_available_{service}"] = rate is not None


def _load_run(
    run: dict[str, Any],
    commands: list[dict[str, Any]],
    *,
    expected_split: str = "train",
    expected_role: str = "study",
    expected_command_count: int | None = 3,
) -> dict[str, Any]:
    run_id = run["cell_id"]
    folder = CAMPAIGN_ROOT / run_id
    missing = [name for name in RAW_FILES if not (folder / name).is_file()]
    if missing:
        raise FileNotFoundError(f"{run_id} missing TRAIN files: {missing}")
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    report = json.loads((folder / "driver_report.json").read_text(encoding="utf-8"))
    if (
        meta.get("run_id") != run_id
        or meta.get("profiling", {}).get("split") != expected_split
        or meta.get("profiling", {}).get("role") != expected_role
        or meta.get("scenario") != run.get("scenario")
    ):
        raise PermissionError(
            f"{expected_split}/{expected_role} metadata identity mismatch for {run_id}"
        )
    origin = _number(report.get("trace_start_epoch"))
    duration = _number(report.get("duration"))
    if origin is None or duration is None or duration <= 0:
        raise ValueError(f"invalid driver trace clock for {run_id}")
    if abs(duration - 2100) > 1e-6:
        raise ValueError(f"unexpected registered workload duration for {run_id}: {duration}")

    capacity_events = _read_jsonl(folder / "capacity_events.jsonl")
    snapshots = _snapshot_series(capacity_events)
    snapshot_times = [item[0] for item in snapshots]
    nodes = _node_series(_read_csv(folder / "node_metrics.csv"))
    counter_rates = _prepare_counter_rates(_read_csv(folder / "cpu_counter_10s.csv"))
    in_flight = _inflight_series(_read_csv(folder / "in_flight.csv"))
    inflight_times = [item[0] for item in in_flight]
    design_rates = _read_csv(folder / "designed_rate.csv")
    client_requests = _read_csv(folder / "client_requests.csv")
    ten_client, thirty_client = _prepare_request_windows(
        client_requests, origin, duration
    )
    client_windows = {
        round(float(row["timestamp"]), 3): row
        for row in _read_csv(folder / "client_windows_30s.csv")
    }
    run_commands = sorted(
        [row for row in commands if row["run_id"] == run_id],
        key=lambda row: row["command_epoch"] or 0.0,
    )
    if expected_command_count is not None and len(run_commands) != expected_command_count:
        raise ValueError(
            f"{run_id} expected {expected_command_count} service command records, "
            f"got {len(run_commands)}"
        )
    if not run_commands:
        raise ValueError(f"{run_id} has no eligible service command records")

    panel_10s = []
    for step in range(int(duration // STEP_SEC)):
        begin = origin + step * STEP_SEC
        end = begin + STEP_SEC
        row: dict[str, Any] = {
            "execution_id": run_id,
            "scenario": run["scenario"],
            "seed": run.get("seed"),
            "load_multiplier": meta.get("profiling", {}).get("load_multiplier"),
            "trace_origin_epoch": origin,
            "timestamp_epoch": begin,
            "next_timestamp_epoch": end,
            "elapsed_sec": step * STEP_SEC,
            "step_sec": STEP_SEC,
            "decision_boundary_30s": step % (DECISION_SEC // STEP_SEC) == 0,
            "decision_window_index": int(step * STEP_SEC // DECISION_SEC),
        }
        _append_state(
            row, "current_", begin, snapshots, snapshot_times, nodes, counter_rates
        )
        _append_state(
            row, "next_", end, snapshots, snapshot_times, nodes, counter_rates
        )
        inflight, inflight_age = _at_or_before(
            in_flight, inflight_times, begin, INFLIGHT_MAX_AGE_SEC
        )
        row["pre_decision_inflight_age_sec"] = inflight_age
        row["pre_decision_inflight_available"] = inflight is not None
        for field in (
            "sessions_in_flight", "requests_in_flight",
            "sessions_started", "sessions_completed",
            "requests_started", "requests_completed",
        ):
            row[f"pre_decision_{field}"] = (
                _number(inflight.get(field)) if inflight is not None else None
            )
        row["oracle_future_designed_rps_10s"] = _rate_mean(
            design_rates, step * STEP_SEC, (step + 1) * STEP_SEC
        )
        row["oracle_future_designed_rps_available"] = (
            row["oracle_future_designed_rps_10s"] is not None
        )
        row["designed_rps_previous_10s"] = _rate_mean(
            design_rates, max(0, step * STEP_SEC - STEP_SEC), step * STEP_SEC
        ) if step else None
        row["target_client_starts_interval_10s"] = ten_client[step]["client_starts"]
        row["target_client_completions_interval_10s"] = ten_client[step]["client_completions"]
        row["target_client_http_errors_interval_10s"] = ten_client[step]["client_http_errors"]
        row["target_client_transport_errors_interval_10s"] = ten_client[step]["client_transport_errors"]
        row["target_client_timeouts_interval_10s"] = ten_client[step]["client_timeouts"]
        row["target_client_unfinished_starts_interval_10s"] = ten_client[step]["client_unfinished_starts"]
        previous_ten = ten_client[step - 1] if step else None
        row["previous_10s_client_starts"] = (
            previous_ten["client_starts"] if previous_ten else None
        )
        row["previous_10s_client_completions"] = (
            previous_ten["client_completions"] if previous_ten else None
        )
        previous_thirty = thirty_client[step // 3 - 1] if step // 3 else None
        row["previous_30s_client_starts"] = (
            previous_thirty["client_starts"] if previous_thirty else None
        )
        row["previous_30s_client_completions"] = (
            previous_thirty["client_completions"] if previous_thirty else None
        )
        row["previous_30s_client_p95_ms"] = (
            previous_thirty["completion_cohort_p95_ms"] if previous_thirty else None
        )
        row["previous_30s_client_p95_available"] = (
            previous_thirty["completion_cohort_p95_available"]
            if previous_thirty else False
        )
        vector, action_events = _action_for_interval(run_commands, begin, end)
        for service, delta in vector.items():
            row[f"action_delta_{service}"] = delta
        row["action_count"] = len(action_events)
        row["action_group_count"] = len({
            event.get("action_group_id", event.get("action_index"))
            for event in action_events
        })
        row["action_events_json"] = json.dumps(action_events, separators=(",", ":"), sort_keys=True)
        panel_10s.append(row)

    panel_30s = []
    previous_window: dict[str, Any] | None = None
    for index, observed in enumerate(thirty_client):
        begin = origin + index * DECISION_SEC
        end = begin + DECISION_SEC
        row = {
            "execution_id": run_id,
            "scenario": run["scenario"],
            "seed": run.get("seed"),
            "load_multiplier": meta.get("profiling", {}).get("load_multiplier"),
            "trace_origin_epoch": origin,
            "timestamp_epoch": begin,
            "window_end_epoch": end,
            "elapsed_sec": index * DECISION_SEC,
            "window_sec": DECISION_SEC,
            "independent_unit": "execution_id",
            "client_operation_starts": observed["client_starts"],
            "client_completions_by_end_time": observed["client_completions"],
            "client_http_errors": observed["client_http_errors"],
            "client_transport_errors": observed["client_transport_errors"],
            "client_timeouts": observed["client_timeouts"],
            "client_unfinished_start_cohort": observed["client_unfinished_starts"],
            "client_completion_cohort_p95_ms": observed["completion_cohort_p95_ms"],
            "client_completion_cohort_latency_n": observed["completion_cohort_latency_n"],
            "client_completion_cohort_p95_available": observed["completion_cohort_p95_available"],
            "client_start_cohort_p95_ms": observed["start_cohort_p95_ms"],
            "client_start_cohort_latency_n": observed["start_cohort_latency_n"],
            "client_start_cohort_p95_available": observed["start_cohort_p95_available"],
            "minimum_p95_sample_rule": f"at least {MIN_CLIENT_P95_N} observed latencies; otherwise missing",
            "oracle_future_designed_rps_30s": _rate_mean(
                design_rates, index * DECISION_SEC, (index + 1) * DECISION_SEC
            ),
            "previous_30s_client_starts": (
                previous_window["client_starts"] if previous_window else None
            ),
            "previous_30s_client_completions": (
                previous_window["client_completions"] if previous_window else None
            ),
            "previous_30s_client_p95_ms": (
                previous_window["completion_cohort_p95_ms"] if previous_window else None
            ),
            "previous_30s_client_p95_available": (
                previous_window["completion_cohort_p95_available"]
                if previous_window else False
            ),
        }
        persisted = client_windows.get(round(begin, 3))
        if persisted is not None:
            row["collector_arrival_count_30s"] = _number(persisted.get("arrival_count"))
            row["collector_completion_count_30s"] = _number(persisted.get("completion_count"))
            row["collector_p95_completion_cohort_ms"] = _number(
                persisted.get("latency_p95_ms")
            )
            row["collector_conservation_residual"] = _number(
                persisted.get("conservation_residual")
            )
        else:
            row["collector_arrival_count_30s"] = None
            row["collector_completion_count_30s"] = None
            row["collector_p95_completion_cohort_ms"] = None
            row["collector_conservation_residual"] = None
        _append_state(
            row, "current_", begin, snapshots, snapshot_times, nodes, counter_rates
        )
        _append_state(
            row, "next_", end, snapshots, snapshot_times, nodes, counter_rates
        )
        inflight, age = _at_or_before(in_flight, inflight_times, begin, INFLIGHT_MAX_AGE_SEC)
        row["pre_decision_inflight_age_sec"] = age
        row["pre_decision_inflight_available"] = inflight is not None
        for field in ("sessions_in_flight", "requests_in_flight"):
            row[f"pre_decision_{field}"] = (
                _number(inflight.get(field)) if inflight else None
            )
        vector, action_events = _action_for_interval(
            run_commands, begin, end
        )
        for service, delta in vector.items():
            row[f"action_delta_{service}"] = delta
        row["action_count"] = len(action_events)
        row["action_group_count"] = len({
            event.get("action_group_id", event.get("action_index"))
            for event in action_events
        })
        row["action_events_json"] = json.dumps(action_events, separators=(",", ":"), sort_keys=True)
        row["deployable_inputs_exclude_oracle_future_rate"] = True
        panel_30s.append(row)
        previous_window = observed
    return {
        "state_action_10s": panel_10s,
        "client_performance_30s": panel_30s,
        "origin": origin,
        "duration": duration,
        "commands": run_commands,
        "raw_hashes": {name: _sha256(folder / name) for name in RAW_FILES},
        "driver_report": report,
        "capacity_snapshot_count": len(snapshots),
    }


def build(output: Path) -> dict[str, Any]:
    executions, manifest_path = _validate_train_manifest()
    command_rows = _load_commands()
    run_ids = {row["cell_id"] for row in executions}
    if {row["run_id"] for row in command_rows} != run_ids or len(command_rows) != 33:
        raise ValueError("transition evidence must match the 11 D1 TRAIN executions and 33 commands")
    output.mkdir(parents=True, exist_ok=False)
    rows_10s: list[dict[str, Any]] = []
    rows_30s: list[dict[str, Any]] = []
    provenance = []
    run_summaries = []
    actions = []
    for execution in executions:
        result = _load_run(execution, command_rows)
        rows_10s.extend(result["state_action_10s"])
        rows_30s.extend(result["client_performance_30s"])
        provenance.append({
            "execution_id": execution["cell_id"],
            "scenario": execution["scenario"],
            "split": "TRAIN",
            "role": "study",
            "raw_sha256": result["raw_hashes"],
        })
        report = result["driver_report"]
        run_summaries.append({
            "execution_id": execution["cell_id"],
            "scenario": execution["scenario"],
            "trace_origin_epoch": result["origin"],
            "duration_sec": result["duration"],
            "ten_second_transitions": len(result["state_action_10s"]),
            "thirty_second_windows": len(result["client_performance_30s"]),
            "commands": len(result["commands"]),
            "sessions_planned": report.get("planned"),
            "sessions_started": report.get("sessions_started"),
            "sessions_completed": report.get("sessions_completed"),
            "sessions_dropped": report.get("dropped"),
            "sessions_unfinished": report.get("unfinished"),
            "capacity_snapshots": result["capacity_snapshot_count"],
        })
        for command in result["commands"]:
            actions.append({
                "execution_id": command["run_id"],
                "scenario": command["scenario"],
                "service": command["service"],
                "from_desired": command["from_desired"],
                "to_desired": command["to_desired"],
                "delta_replicas": command["delta_replicas"],
                "command_epoch": command["command_epoch"],
                "action_index": command["action_index"],
            })
    _write_csv(output / "state_action_10s.csv", rows_10s)
    _write_csv(output / "client_performance_30s.csv", rows_30s)
    _write_csv(output / "execution_summary.csv", run_summaries)
    _write_csv(output / "action_support.csv", _action_support(actions))
    cpu_valid = sum(
        row.get("next_node_metric_available_frontend", False)
        and row.get("next_cpu_cores_frontend") is not None
        for row in rows_10s
    )
    p95_valid = sum(
        row["client_completion_cohort_p95_available"]
        for row in rows_30s
    )
    report = {
        "schema": "d1-train-fixed-step-panels-v2",
        "data_policy": {
            "source": "D1 TRAIN study executions only",
            "execution_count": len(executions),
            "execution_ids": sorted(run_ids),
            "test_or_validation_payloads_loaded": False,
            "model_fitting_performed": False,
            "p2_registry_modified": False,
        },
        "time_contract": {
            "trace_clock": "driver_report.trace_start_epoch",
            "resource_lifecycle_step_sec": STEP_SEC,
            "client_performance_window_sec": DECISION_SEC,
            "duration_sec": 2100,
            "ten_second_rows": len(rows_10s),
            "ten_second_transitions_with_frontend_cpu_label": cpu_valid,
            "thirty_second_rows": len(rows_30s),
            "thirty_second_completion_cohort_p95_available": p95_valid,
            "independent_sample_unit": "execution_id, not panel row",
        },
        "feature_policy": {
            "causal_state": "current_* columns are nearest observations at or before the timestamp; missing/stale values remain null with availability flags",
            "next_state": "next_* columns are outcomes only and must never be used as same-row inputs",
            "client_concurrency": "pre-decision requests/sessions in flight from latest in_flight.csv sample at or before the decision time",
            "oracle_workload": "oracle_future_designed_rps_* is registered future designed load; exclude from deployable-input models",
            "client_starts": "target_client_* columns refer to the current interval and are outcomes; previous_* columns are causal lagged features. Top-level HTTP operation starts are not completed service throughput",
            "latency": "client p95 is missing unless at least 20 observed completion latencies exist; 20 matches the existing 30s minimum-request safety guard, not a claim of statistical sufficiency",
            "terminating_and_pod_identity": "D1 capacity snapshots do not contain terminating Pods or Pod UIDs; columns are null with availability=false",
            "terminating_observable": False,
            "pod_uids_observable": False,
        },
        "files": {
            "state_action_10s.csv": len(rows_10s),
            "client_performance_30s.csv": len(rows_30s),
            "execution_summary.csv": len(run_summaries),
            "action_support.csv": len(_action_support(actions)),
        },
        "source_hashes": {
            "campaign_order.json": _sha256(manifest_path),
            "transition_commands.csv": _sha256(EVIDENCE_ROOT / "transition_commands.csv"),
            "inflight_windows_d1_d2.csv": _sha256(EVIDENCE_ROOT / "inflight_windows_d1_d2.csv"),
        },
        "execution_provenance": provenance,
    }
    (output / "panel_manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return report


def _action_support(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int, int], list[dict[str, Any]]] = defaultdict(list)
    for action in actions:
        groups[
            (action["service"], int(action["from_desired"]), int(action["to_desired"]))
        ].append(action)
    rows = []
    for (service, initial, target), selected in sorted(groups.items()):
        rows.append({
            "service": service,
            "from_replicas": initial,
            "to_replicas": target,
            "command_count": len(selected),
            "execution_count": len({row["execution_id"] for row in selected}),
            "scenarios": ",".join(sorted({row["scenario"] for row in selected})),
        })
    return rows


def _capacity_event_commands(
    execution: dict[str, Any],
    origin: float,
    duration: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    run_id = execution["cell_id"]
    event_path = CAMPAIGN_ROOT / run_id / "capacity_events.jsonl"
    events = _read_jsonl(event_path)
    starts = {
        int(event["index"]): event
        for event in events
        if event.get("kind") == "action_start" and event.get("index") is not None
    }
    command_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    unpaired_command_count = 0
    for event in events:
        if event.get("kind") != "command":
            continue
        try:
            index = int(event["index"])
        except (KeyError, TypeError, ValueError):
            unpaired_command_count += 1
            continue
        if index not in starts:
            unpaired_command_count += 1
            continue
        command_groups[index].append(event)

    commands = []
    exclusions: dict[str, int] = defaultdict(int)
    usable_groups = 0
    for action_index, action in sorted(starts.items()):
        group_commands = command_groups.get(action_index, [])
        action_epoch = _number(action.get("epoch"))
        if action_epoch is None or not origin <= action_epoch < origin + duration:
            exclusions["action_start_outside_trace"] += 1
            continue
        if not group_commands:
            exclusions["action_without_command_records"] += 1
            continue
        before = action.get("before")
        target = action.get("target")
        if not isinstance(before, dict) or not isinstance(target, dict):
            exclusions["missing_before_or_target_vector"] += 1
            continue
        changed_services = {
            service
            for service, desired in target.items()
            if service in before
            and _number(before[service].get("desired")) is not None
            and _number(desired) is not None
            and int(float(before[service]["desired"])) != int(float(desired))
        }
        command_services = [str(event.get("service", "")) for event in group_commands]
        command_times = [_number(event.get("epoch")) for event in group_commands]
        if (
            len(command_services) != len(set(command_services))
            or set(command_services) != changed_services
            or any(not service for service in command_services)
        ):
            exclusions["command_service_vector_mismatch"] += 1
            continue
        if any(
            timestamp is None or not origin <= timestamp < origin + duration
            for timestamp in command_times
        ):
            exclusions["command_outside_trace"] += 1
            continue
        before_desired = {
            service: int(float(state["desired"]))
            for service, state in before.items()
            if isinstance(state, dict) and _number(state.get("desired")) is not None
        }
        target_desired = {
            service: int(float(value))
            for service, value in target.items()
            if _number(value) is not None
        }
        if set(before_desired) != set(target_desired):
            exclusions["incomplete_replica_vector"] += 1
            continue

        group_rows = []
        valid = True
        for event in group_commands:
            service = str(event["service"])
            desired = _number(event.get("desired"))
            before_state = before.get(service)
            timestamp = _number(event.get("epoch"))
            if (
                desired is None
                or not isinstance(before_state, dict)
                or _number(before_state.get("desired")) is None
                or int(desired) != target_desired[service]
                or timestamp is None
            ):
                valid = False
                break
            old_desired = before_desired[service]
            delta = int(desired) - old_desired
            group_rows.append({
                "source": "D1",
                "split": execution["split"],
                "role": execution["role"],
                "run_id": run_id,
                "scenario": execution["scenario"],
                "seed": execution.get("seed"),
                "load_multiplier": execution.get("load_multiplier"),
                "action_index": action_index,
                "action_group_id": f"{run_id}:{action_index}",
                "action_epoch": action_epoch,
                "command_epoch": timestamp,
                "command_started_epoch": _number(event.get("started_epoch")),
                "command_completed_epoch": _number(event.get("completed_epoch")),
                "elapsed_at_command_sec": timestamp - origin,
                "service": service,
                "from_desired": old_desired,
                "from_ready": _number(before_state.get("ready")),
                "to_desired": int(desired),
                "delta_replicas": delta,
                "action_kind": (
                    "scale_up" if delta > 0 else "scale_down" if delta < 0 else "no_change"
                ),
                "transition_is_one_step": abs(delta) == 1,
                "reset_or_multi_step": abs(delta) != 1,
                "changed_services": ",".join(sorted(changed_services)),
                "changed_service_count": len(changed_services),
                "isolated_single_service_action": len(changed_services) == 1,
                "background_replicas_before": before_desired,
                "other_controlled_replicas_before": {
                    name: before_desired[name]
                    for name in CONTROLLED_SERVICES
                    if name in before_desired and name != service
                },
                "target_replicas_after": target_desired,
                "source_inventory_before": before,
                "target_desired_total": sum(target_desired.values()),
                "source_observed_total_sum": sum(
                    int(float(state["total"]))
                    for state in before.values()
                    if isinstance(state, dict) and _number(state.get("total")) is not None
                ),
                "source_inventory_complete_for_budget": (
                    set(before_desired) == set(INVENTORY_SERVICES)
                ),
                "readiness_observed": None,
                "ready_epoch": None,
                "ready_delay_lower_sec": None,
                "ready_delay_upper_sec": None,
                "ready_interval_censored": None,
                "terminating_pods_measured": False,
                "pod_uids_measured": False,
                "raw_command_stdout": event.get("stdout"),
            })
        if not valid:
            exclusions["invalid_command_target"] += 1
            continue
        commands.extend(group_rows)
        usable_groups += 1

    return commands, {
        "action_groups_recorded": len(starts),
        "action_groups_usable": usable_groups,
        "command_events_recorded": sum(len(values) for values in command_groups.values())
        + unpaired_command_count,
        "command_events_usable": len(commands),
        "unpaired_command_events_excluded": unpaired_command_count,
        "excluded_action_groups_by_reason": dict(sorted(exclusions.items())),
    }


def build_expanded(output: Path) -> dict[str, Any]:
    """Build versioned TRAIN+historical-VALIDATION panels; TEST is never opened."""
    manifest_path = CAMPAIGN_ROOT / "campaign_order.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    split_roles = {
        "train": "study",
        "validation": "study",
        "control": "drift_control",
    }
    executions = [
        row for row in manifest.get("executions", [])
        if row.get("split") in split_roles
        and row.get("role") == split_roles[row["split"]]
    ]
    expected_counts = {"train": 11, "validation": 8, "control": 3}
    actual_counts = {
        split: sum(row.get("split") == split for row in executions)
        for split in expected_counts
    }
    if actual_counts != expected_counts:
        raise ValueError(f"expanded-development execution counts mismatch: {actual_counts}")

    output.mkdir(parents=True, exist_ok=False)
    rows_10s: list[dict[str, Any]] = []
    rows_30s: list[dict[str, Any]] = []
    summaries = []
    actions = []
    trace_members: dict[str, list[str]] = defaultdict(list)
    raw_provenance = []
    all_action_audits = []
    for execution in executions:
        split = execution["split"]
        role = execution["role"]
        folder = CAMPAIGN_ROOT / execution["cell_id"]
        driver = json.loads((folder / "driver_report.json").read_text(encoding="utf-8"))
        origin = _number(driver.get("trace_start_epoch"))
        duration = _number(driver.get("duration"))
        if origin is None or duration is None or duration <= 0:
            raise ValueError(f"invalid driver clock: {execution['cell_id']}")
        if abs(duration - 2100) > 1e-6:
            raise ValueError(f"unexpected D1 duration for {execution['cell_id']}: {duration}")
        command_rows, action_audit = _capacity_event_commands(
            execution, origin, duration
        )
        if action_audit["command_events_usable"] != action_audit["command_events_recorded"]:
            raise ValueError(
                f"unaccounted action records for {execution['cell_id']}: {action_audit}"
            )
        result = _load_run(
            execution,
            command_rows,
            expected_split=split,
            expected_role=role,
            expected_command_count=None,
        )
        trace_hashes = {
            name: _sha256(folder / name)
            for name in ("arrival_trace.csv", "designed_rate.csv")
        }
        trace_group = hashlib.sha256(
            (trace_hashes["arrival_trace.csv"] + trace_hashes["designed_rate.csv"]).encode()
        ).hexdigest()
        trace_members[trace_group].append(execution["cell_id"])
        initial_replicas = result["driver_report"].get("initial_replicas")
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        initial_replicas = (
            meta.get("profiling", {}).get("replicas")
            if not isinstance(initial_replicas, dict)
            else initial_replicas
        )
        for row in result["state_action_10s"] + result["client_performance_30s"]:
            row["source_split"] = split
            row["source_role"] = role
            row["fit_population"] = split in {"train", "validation"} and role == "study"
            row["workload_trace_group"] = trace_group
            row["initial_replicas_json"] = json.dumps(
                initial_replicas, separators=(",", ":"), sort_keys=True
            )
        rows_10s.extend(result["state_action_10s"])
        rows_30s.extend(result["client_performance_30s"])
        action_audits = {
            **action_audit,
            "execution_id": execution["cell_id"],
            "split": split,
            "role": role,
        }
        all_action_audits.append(action_audits)
        for command in result["commands"]:
            actions.append({
                "execution_id": execution["cell_id"],
                "workload_trace_group": trace_group,
                "split": split,
                "role": role,
                "action_group_id": command["action_group_id"],
                "action_index": command["action_index"],
                "scenario": execution["scenario"],
                "service": command["service"],
                "from_replicas": command["from_desired"],
                "to_replicas": command["to_desired"],
                "delta_replicas": command["delta_replicas"],
                "changed_service_count": command["changed_service_count"],
                "command_epoch": command["command_epoch"],
                "source_observed_total_sum": command["source_observed_total_sum"],
                "source_inventory_complete_for_budget": command[
                    "source_inventory_complete_for_budget"
                ],
            })
        raw_provenance.append({
            "execution_id": execution["cell_id"],
            "split": split,
            "role": role,
            "scenario": execution["scenario"],
            "seed": execution.get("seed"),
            "load_multiplier": execution.get("load_multiplier"),
            "workload_trace_group": trace_group,
            "trace_file_sha256": trace_hashes,
            "raw_sha256": result["raw_hashes"],
        })
        summaries.append({
            "execution_id": execution["cell_id"],
            "split": split,
            "role": role,
            "scenario": execution["scenario"],
            "seed": execution.get("seed"),
            "load_multiplier": execution.get("load_multiplier"),
            "workload_trace_group": trace_group,
            "duration_sec": result["duration"],
            "state_action_10s_rows": len(result["state_action_10s"]),
            "client_performance_30s_rows": len(result["client_performance_30s"]),
            "service_command_events": action_audit["command_events_usable"],
            "action_groups": action_audit["action_groups_usable"],
            "capacity_snapshots": result["capacity_snapshot_count"],
            "fit_population": split in {"train", "validation"} and role == "study",
            "terminating_and_pod_uids_observable": False,
        })

    _write_csv(output / "expanded_state_action_10s.csv", rows_10s)
    _write_csv(output / "expanded_client_performance_30s.csv", rows_30s)
    _write_csv(output / "execution_summary.csv", summaries)
    _write_csv(output / "action_event_audit.csv", all_action_audits)
    _write_csv(output / "expanded_action_support.csv", _expanded_action_support(actions))
    panel_file_hashes = {
        name: _sha256(output / name)
        for name in (
            "expanded_state_action_10s.csv",
            "expanded_client_performance_30s.csv",
            "execution_summary.csv",
            "action_event_audit.csv",
            "expanded_action_support.csv",
        )
    }
    primary = [row for row in raw_provenance if row["split"] in {"train", "validation"}]
    primary_trace_groups = {
        row["workload_trace_group"] for row in primary
    }
    group_split_members = {
        group: sorted(ids) for group, ids in sorted(trace_members.items())
    }
    lower_bound_violations = sum(
        row.get("current_observed_snapshot_total_sum") is not None
        and float(row["current_observed_snapshot_total_sum"]) > 17
        for row in rows_10s
    )
    report = {
        "schema": "expanded-fixed-step-development-v1",
        "protocol": {
            "primary_fit_population": "D1 TRAIN study + historical D1 VALIDATION study",
            "historical_validation_role": (
                "eligible for fitting after repeated development use; not independent confirmation"
            ),
            "control_population": "D1 CONTROL drift_control; separate descriptive diagnostics only",
            "D2_and_smoke_role": "separate compatibility/support diagnostics; not concatenated into primary fit",
            "sealed_TEST_opened": False,
            "p2_registry_modified": False,
            "PPO_modified_or_trained": False,
            "model_fitting_performed": False,
        },
        "data_policy": {
            "execution_counts_by_split": actual_counts,
            "primary_execution_count": len(primary),
            "primary_execution_ids": sorted(
                row["execution_id"] for row in primary
            ),
            "primary_trace_group_count": len(primary_trace_groups),
            "grouping_unit": (
                "SHA-256 of exact arrival_trace.csv + designed_rate.csv; "
                "all repeated executions sharing a trace stay in one fold"
            ),
            "fold_count": 5,
            "control_execution_count": actual_counts["control"],
            "test_raw_payloads_opened": False,
            "validation_is_independent_confirmation": False,
        },
        "command_accounting": {
            "service_command_events_usable": sum(
                item["command_events_usable"] for item in all_action_audits
            ),
            "action_groups_usable": sum(
                item["action_groups_usable"] for item in all_action_audits
            ),
            "by_population": {
                population: {
                    "execution_count": sum(
                        item["split"] in splits for item in all_action_audits
                    ),
                    "service_command_events": sum(
                        item["command_events_usable"]
                        for item in all_action_audits
                        if item["split"] in splits
                    ),
                    "action_groups": sum(
                        item["action_groups_usable"]
                        for item in all_action_audits
                        if item["split"] in splits
                    ),
                }
                for population, splits in (
                    ("primary_fit", {"train", "validation"}),
                    ("control_reference", {"control"}),
                )
            },
            "action_group_audit": all_action_audits,
            "these_counts_are_not_independent_intervention_counts": True,
        },
        "action_trace_overlap": {
            "trace_group_count_all_splits": len(group_split_members),
            "trace_group_execution_ids": group_split_members,
            "groups_shared_across_train_and_validation": [
                {"trace_group": group, "execution_ids": ids}
                for group, ids in group_split_members.items()
                if (
                    any(item["execution_id"] in ids and item["split"] == "train"
                        for item in raw_provenance)
                    and any(item["execution_id"] in ids and item["split"] == "validation"
                            for item in raw_provenance)
                )
            ],
        },
        "time_contract": {
            "resource_lifecycle_step_sec": STEP_SEC,
            "client_performance_window_sec": DECISION_SEC,
            "trace_clock": "driver_report.trace_start_epoch",
            "duration_sec": 2100,
            "state_action_10s_rows": len(rows_10s),
            "client_performance_30s_rows": len(rows_30s),
            "client_completion_cohort_p95_available": sum(
                _as_bool(row["client_completion_cohort_p95_available"])
                for row in rows_30s
            ),
            "client_p95_minimum_sample_rule": MIN_CLIENT_P95_N,
            "measurement_rows_are_not_independent_units": True,
        },
        "action_and_budget_contract": {
            "complete_10_deployment_vectors_preserved": True,
            "joint_actions_preserved_as_grouped_service_commands": True,
            "command_timestamps_preserved": [
                "action_epoch",
                "command_epoch",
                "command_started_epoch",
                "command_completed_epoch",
            ],
            "pod_budget": 17,
            "snapshot_inventory_missing_redis_cart_and_terminating_pods": True,
            "inventory_source_json_preserved_per_panel_row": True,
            "definite_observed_lower_bound_budget_violations": lower_bound_violations,
            "budget_eligibility_policy": (
                "historical transitions remain factual evidence; missing Redis/terminating "
                "inventory prevents claiming policy-valid support"
            ),
        },
        "feature_policy": {
            "next_state_columns_are_outcomes_only": True,
            "future_oracle_workload_excluded_from_deployable_features": True,
            "client_starts_are_not_service_throughput": True,
            "client_p95_missing_below_sample_rule": True,
            "terminating_and_pod_uids_observable": False,
        },
        "files": {
            "expanded_state_action_10s.csv": len(rows_10s),
            "expanded_client_performance_30s.csv": len(rows_30s),
            "execution_summary.csv": len(summaries),
            "action_event_audit.csv": len(all_action_audits),
            "expanded_action_support.csv": len(_expanded_action_support(actions)),
        },
        "generated_file_sha256": panel_file_hashes,
        "campaign_order_sha256": _sha256(manifest_path),
        "execution_provenance": raw_provenance,
    }
    (output / "expanded_panel_manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return report


def _expanded_action_support(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int, int], list[dict[str, Any]]] = defaultdict(list)
    for action in actions:
        groups[
            (
                action["service"],
                int(action["from_replicas"]),
                int(action["to_replicas"]),
            )
        ].append(action)
    result = []
    for (service, before, after), rows in sorted(groups.items()):
        result.append({
            "service": service,
            "from_replicas": before,
            "to_replicas": after,
            "direction": "up" if after > before else "down" if after < before else "no_change",
            "service_command_events": len(rows),
            "action_group_count": len({
                row["action_group_id"] for row in rows
            }),
            "execution_count": len({row["execution_id"] for row in rows}),
            "workload_trace_group_count": len({
                row["workload_trace_group"] for row in rows
            }),
            "joint_action_group_count": len({
                row["action_group_id"] for row in rows
                if int(row["changed_service_count"]) > 1
            }),
            "split_counts": {
                split: len({row["execution_id"] for row in rows if row["split"] == split})
                for split in ("train", "validation", "control")
            },
            "definitive_budget_violation_observable": any(
                row["source_observed_total_sum"] is not None
                and float(row["source_observed_total_sum"]) > 17
                for row in rows
            ),
            "budget_validity": "unknown_incomplete_inventory",
        })
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--expanded-output",
        type=Path,
        help="build TRAIN+historical-VALIDATION+separate-CONTROL versioned panels",
    )
    args = parser.parse_args(argv)
    report = (
        build_expanded(args.expanded_output)
        if args.expanded_output is not None else build(args.output)
    )
    if args.expanded_output is not None:
        payload = {
            "output": str(args.expanded_output.resolve()),
            "executions_by_split": report["data_policy"]["execution_counts_by_split"],
            "state_action_10s_rows": report["time_contract"]["state_action_10s_rows"],
            "client_performance_30s_rows": report["time_contract"]["client_performance_30s_rows"],
            "completion_cohort_p95_windows": (
                report["time_contract"]["client_completion_cohort_p95_available"]
            ),
        }
    else:
        payload = {
            "output": str(args.output.resolve()),
            "executions": report["data_policy"]["execution_count"],
            "state_action_10s_rows": report["time_contract"]["ten_second_rows"],
            "client_performance_30s_rows": report["time_contract"]["thirty_second_rows"],
            "front_cpu_valid_transitions": report["time_contract"]["ten_second_transitions_with_frontend_cpu_label"],
            "completion_cohort_p95_windows": report["time_contract"]["thirty_second_completion_cohort_p95_available"],
        }
    payload["fitted_model"] = False
    print(json.dumps(payload, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
