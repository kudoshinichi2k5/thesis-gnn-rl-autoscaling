#!/usr/bin/env python3
"""Reconstruct non-TEST scale transitions and client concurrency evidence.

Reads D1 TRAIN/VALIDATION/control, D2 development archives, and smoke-v1 only.
It does not access D1 TEST, fit a model, contact a cluster, or run a workload.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
D1_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
D2_CLIENT = ROOT / "artifacts/handoffs/measurement-pilot/pilot_v2_client_raw.zip"
D2_ANALYSIS = ROOT / "artifacts/handoffs/measurement-pilot/system_id_pilot_v2_analysis.zip"
D2_TRACES = ROOT / "artifacts/handoffs/measurement-pilot/pilot_v2_tracing_raw.zip"
SMOKE_ROOT = ROOT / "dataset" / "digital-twin-smoke-v1"
CONTROLLED = (
    "frontend", "cartservice", "currencyservice",
    "productcatalogservice", "recommendationservice",
)
WINDOW_SEC = 30


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def finite(value) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_csv_bytes(value: bytes) -> list[dict[str, str]]:
    import io
    return list(csv.DictReader(io.StringIO(value.decode("utf-8-sig"))))


def read_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def nearest_rank(values: list[float], quantile: float = 0.95) -> float | None:
    clean = sorted(value for value in values if math.isfinite(value))
    if not clean:
        return None
    return clean[max(0, math.ceil(quantile * len(clean)) - 1)]


def average(values: list[float]) -> float | None:
    clean = [value for value in values if math.isfinite(value)]
    return statistics.fmean(clean) if clean else None


def interval_counts(
    intervals: list[tuple[float, float]], timestamps: list[float]
) -> list[int]:
    """Count half-open [start,end) intervals at sorted observation times."""
    events = []
    for start, end in intervals:
        if end < start:
            continue
        events.append((start, 1))
        events.append((end, -1))
    events.sort()
    result = []
    position = active = 0
    for timestamp in timestamps:
        while position < len(events) and events[position][0] <= timestamp:
            active += events[position][1]
            position += 1
        result.append(active)
    return result


def operation_records(rows: list[dict[str, str]]) -> tuple[list[dict], dict]:
    operations = []
    completed = censored = unresolved = starts = 0
    for row in rows:
        start = finite(row.get("t_start"))
        end = finite(row.get("t_end"))
        censor = finite(row.get("censored_at"))
        if start is None:
            continue
        starts += 1
        if end is not None and censor is not None:
            end = min(end, censor)
        elif end is None:
            end = censor
        if end is None:
            unresolved += 1
        else:
            completed += int(finite(row.get("t_end")) is not None)
            censored += int(censor is not None)
        operations.append({
            "start": start,
            "end": end,
            "latency": finite(row.get("latency_ms")),
            "status": finite(row.get("status")),
            "error": (row.get("error") or "").strip(),
            "censored": censor is not None,
        })
    return operations, {
        "rows_with_start": starts,
        "completed_rows": completed,
        "censored_rows": censored,
        "unresolved_rows": unresolved,
    }


def session_intervals(rows: list[dict[str, str]]) -> tuple[list[tuple[float, float]], dict]:
    intervals = []
    dropped = unresolved = 0
    for row in rows:
        if str(row.get("dropped", "0")) == "1":
            dropped += 1
            continue
        start = finite(row.get("actual_start_ts"))
        if start is None:
            unresolved += 1
            continue
        end = finite(row.get("end_ts"))
        censor = finite(row.get("censored_at"))
        if end is not None and censor is not None:
            end = min(end, censor)
        elif end is None:
            end = censor
        if end is None:
            unresolved += 1
            continue
        intervals.append((start, end))
    return intervals, {
        "started_sessions": len(intervals),
        "dropped_sessions": dropped,
        "unresolved_sessions": unresolved,
    }


def operation_mean_concurrency(
    operations: list[dict], start: float, end: float
) -> float | None:
    duration = end - start
    if duration <= 0:
        return None
    occupied_seconds = 0.0
    for operation in operations:
        op_start, op_end = operation["start"], operation["end"]
        if op_end is None:
            continue
        occupied_seconds += max(0.0, min(op_end, end) - max(op_start, start))
    return occupied_seconds / duration


def rank_values(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        rank = (i + 1 + j) / 2.0
        for position in range(i, j):
            ranks[order[position]] = rank
        i = j
    return ranks


def spearman(left: list[float], right: list[float]) -> float | None:
    pairs = [(x, y) for x, y in zip(left, right) if math.isfinite(x) and math.isfinite(y)]
    if len(pairs) < 3:
        return None
    x = rank_values([pair[0] for pair in pairs])
    y = rank_values([pair[1] for pair in pairs])
    mx, my = statistics.fmean(x), statistics.fmean(y)
    numerator = sum((a - mx) * (b - my) for a, b in zip(x, y))
    denominator = math.sqrt(
        sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)
    )
    return numerator / denominator if denominator else None


def summarize(values: list[float]) -> dict:
    clean = [value for value in values if math.isfinite(value)]
    if not clean:
        return {"n_executions": 0}
    return {
        "n_executions": len(clean),
        "mean": statistics.fmean(clean),
        "sd_between_executions": statistics.stdev(clean) if len(clean) > 1 else None,
        "median": statistics.median(clean),
        "min": min(clean),
        "max": max(clean),
    }


def span_windows(
    rows: list[dict[str, str]], origin: float, duration: float
) -> tuple[dict[int, float], dict]:
    span_seconds = defaultdict(float)
    span_starts = Counter()
    traces = set()
    span_count = invalid = 0
    window_count = math.ceil(duration / WINDOW_SEC)
    for row in rows:
        if row.get("service") != "frontend":
            continue
        start = finite(row.get("timestamp"))
        end = finite(row.get("end_timestamp"))
        if start is None or end is None or end < start:
            invalid += 1
            continue
        span_count += 1
        if row.get("trace_id"):
            traces.add(row["trace_id"])
        if not (origin <= start < origin + duration):
            continue
        first = max(0, int((start - origin) // WINDOW_SEC))
        last = min(window_count - 1, int(max(start, end - 1e-9) - origin) // WINDOW_SEC)
        for window_index in range(first, last + 1):
            left = origin + window_index * WINDOW_SEC
            right = min(origin + duration, left + WINDOW_SEC)
            span_seconds[window_index] += max(0.0, min(end, right) - max(start, left))
        span_starts[first] += 1
    return (
        {index: value / min(WINDOW_SEC, duration - index * WINDOW_SEC)
         for index, value in span_seconds.items()},
        {
            "frontend_sampled_span_rows": span_count,
            "unique_trace_ids_with_frontend_span": len(traces),
            "invalid_span_intervals": invalid,
            "sampling_note": "Chỉ gồm server span được lấy mẫu; không phải concurrency client hay độ sâu hàng đợi",
        },
    )


def node_values(rows: list[dict[str, str]], service: str, field: str, start: float, end: float):
    return [
        value for row in rows
        if row.get("service") == service
        and (timestamp := finite(row.get("timestamp"))) is not None
        and start <= timestamp < end
        and (value := finite(row.get(field))) is not None
    ]


def phase_metrics(
    start: float,
    end: float,
    operations: list[dict],
    nodes: list[dict[str, str]],
    service_rows: list[dict[str, str]],
    designed: list[tuple[float, float]],
    service: str,
) -> dict:
    if end <= start:
        return {"duration_sec": 0, "client_operation_starts": 0}
    cohort = [op for op in operations if start <= op["start"] < end]
    observed_latencies = [
        op["latency"] for op in cohort
        if op["latency"] is not None and not op["censored"]
    ]
    http_errors = sum(
        op["status"] is not None and op["status"] >= 400 for op in cohort
    )
    transport_errors = sum(bool(op["error"]) and not (
        op["status"] is not None and op["status"] >= 400
    ) for op in cohort)
    result = {
        "duration_sec": end - start,
        "client_operation_starts": len(cohort),
        "client_starts_per_sec": len(cohort) / (end - start),
        "client_interval_mean_concurrency": operation_mean_concurrency(
            operations, start, end
        ),
        "client_observed_latency_n": len(observed_latencies),
        "client_start_cohort_p95_ms": nearest_rank(observed_latencies),
        "http_error_operations": http_errors,
        "transport_error_operations": transport_errors,
        "client_error_fraction": (
            (http_errors + transport_errors) / len(cohort) if cohort else None
        ),
        "right_censored_or_unmeasured": sum(
            op["censored"] or op["end"] is None for op in cohort
        ),
        "starts_completing_at_or_after_phase_end": sum(
            op["end"] is not None and op["end"] >= end for op in cohort
        ),
    }
    for name, service_name in (("target", service), ("frontend", "frontend")):
        for field, output in (
            ("cpu_cores", "cpu_cores_mean"),
            ("cpu_throttle_ratio", "cpu_throttle_ratio_mean"),
        ):
            result[f"{name}_{output}"] = average(
                node_values(nodes, service_name, field, start, end)
            )
    result["designed_frontend_rps_mean"] = average([
        value for timestamp, value in designed if start <= timestamp < end
    ])
    for service_name, prefix in ((service, "target"), ("frontend", "frontend")):
        matching = [
            row for row in service_rows
            if row.get("service") == service_name
            and (timestamp := finite(row.get("timestamp"))) is not None
            and start <= timestamp < end
        ]
        result[f"{prefix}_sampled_span_metric_rows"] = len(matching)
        result[f"{prefix}_sampled_span_count"] = sum(
            finite(row.get("request_count")) or 0 for row in matching
        )
        result[f"{prefix}_sampled_server_p95_ms_mean"] = average([
            value for row in matching
            if (value := finite(row.get("latency_p95_ms"))) is not None
        ])
    return result


def extract_action_rows(
    source: str,
    split: str,
    run_id: str,
    profile: dict,
    journal: list[dict],
    operations: list[dict],
    nodes: list[dict[str, str]],
    service_rows: list[dict[str, str]],
    designed: list[tuple[float, float]],
    duration: float,
) -> tuple[list[dict], list[dict]]:
    starts = sorted(
        [event for event in journal if event.get("kind") == "action_start"],
        key=lambda event: float(event["epoch"]),
    )
    commands = defaultdict(list)
    for event in journal:
        if event.get("kind") == "command":
            commands[int(event["index"])].append(event)
    snapshots = sorted(
        [event for event in journal if event.get("kind") == "snapshot"],
        key=lambda event: float(event["epoch"]),
    )
    command_rows, phase_rows = [], []
    for action_position, action in enumerate(starts):
        before, target = action.get("before", {}), action.get("target", {})
        changed = [
            service for service in CONTROLLED
            if service in before and service in target
            and int(before[service]["desired"]) != int(target[service])
        ]
        if not changed:
            continue
        action_index = int(action["index"])
        next_action = (
            float(starts[action_position + 1]["epoch"])
            if action_position + 1 < len(starts)
            else float(action["epoch"]) + duration
        )
        for service in changed:
            matching_commands = [
                event for event in commands[action_index]
                if event.get("service") == service
            ]
            if len(matching_commands) != 1:
                raise ValueError(f"{run_id}: expected one command for {action_index}/{service}")
            command = matching_commands[0]
            command_epoch = float(command["epoch"])
            from_desired = int(before[service]["desired"])
            from_ready = int(before[service].get("ready", from_desired))
            to_desired = int(command["desired"])
            relevant = [
                snapshot for snapshot in snapshots
                if command_epoch <= float(snapshot["epoch"]) < next_action
            ]
            attained = next((
                snapshot for snapshot in relevant
                if all(int(snapshot["state"][service].get(key, -999)) == to_desired
                       for key in ("desired", "ready", "available"))
                and int(snapshot["state"][service].get("pending", 0)) == 0
            ), None)
            delay_lower = delay_upper = None
            if attained is not None:
                ready_epoch = float(attained["epoch"])
                previous = [
                    snapshot for snapshot in relevant
                    if float(snapshot["epoch"]) < ready_epoch
                ]
                delay_lower = max(0.0, float(previous[-1]["epoch"]) - command_epoch) if previous else 0.0
                delay_upper = ready_epoch - command_epoch
            else:
                ready_epoch = None
            phase_bounds = [
                ("pre_action_30s", command_epoch - 30.0, command_epoch),
                ("action_to_ready", command_epoch, ready_epoch or min(next_action, command_epoch + duration)),
            ]
            if ready_epoch is not None:
                phase_bounds.extend([
                    ("post_ready_0_30s", ready_epoch, ready_epoch + 30.0),
                    ("post_ready_steady_30_120s", ready_epoch + 30.0, ready_epoch + 120.0),
                ])
            phase_values = {}
            for phase_name, phase_start, phase_end in phase_bounds:
                phase_start = max(phase_start, float(action["epoch"]) - 120.0, command_epoch - duration)
                phase_end = min(phase_end, next_action - 1e-6)
                phase = phase_metrics(
                    phase_start, phase_end, operations, nodes, service_rows,
                    designed, service,
                )
                phase_rows.append({
                    "source": source, "split": split, "run_id": run_id,
                    "scenario": profile.get("scenario"), "service": service,
                    "from_desired": from_desired, "to_desired": to_desired,
                    "action_index": action_index, "phase": phase_name,
                    "changed_services": ";".join(changed),
                    "isolated_single_service_action": len(changed) == 1,
                    "phase_start_epoch": phase_start, "phase_end_epoch": phase_end,
                    **phase,
                })
                phase_values[phase_name] = phase
            before_vector = {
                name: int(before[name]["desired"])
                for name in CONTROLLED if name in before
            }
            command_rows.append({
                "source": source,
                "split": split,
                "run_id": run_id,
                "scenario": profile.get("scenario"),
                "seed": profile.get("seed"),
                "load_multiplier": finite(profile.get("load_multiplier")),
                "focus_service": profile.get("focus_service"),
                "action_index": action_index,
                "action_epoch": float(action["epoch"]),
                "command_epoch": command_epoch,
                "elapsed_at_command_sec": command_epoch - float(
                    journal[0].get("origin", journal[0].get("epoch", command_epoch))
                ),
                "service": service,
                "from_desired": from_desired,
                "from_ready": from_ready,
                "to_desired": to_desired,
                "delta_replicas": to_desired - from_desired,
                "action_kind": (
                    "scale_up" if to_desired > from_desired else "scale_down"
                ),
                "transition_is_one_step": abs(to_desired - from_desired) == 1,
                "reset_or_multi_step": abs(to_desired - from_desired) > 1,
                "changed_services": ";".join(changed),
                "changed_service_count": len(changed),
                "isolated_single_service_action": len(changed) == 1,
                "background_replicas_before": json.dumps(
                    before_vector, sort_keys=True, separators=(",", ":")
                ),
                "other_controlled_replicas_before": json.dumps(
                    {name: count for name, count in before_vector.items() if name != service},
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "readiness_observed": attained is not None,
                "ready_epoch": ready_epoch,
                "ready_delay_lower_sec": delay_lower,
                "ready_delay_upper_sec": delay_upper,
                "ready_interval_censored": attained is not None,
                "terminating_pods_measured": False,
                "pod_uids_measured": False,
                "pre_client_p95_ms": phase_values.get(
                    "pre_action_30s", {}
                ).get("client_start_cohort_p95_ms"),
                "steady_client_p95_ms": phase_values.get(
                    "post_ready_steady_30_120s", {}
                ).get("client_start_cohort_p95_ms"),
            })
    return command_rows, phase_rows


def load_cpu_counter_rates(
    counter_rows: list[dict[str, str]], node_rows: list[dict[str, str]]
) -> tuple[list[float], list[float], Counter]:
    series = defaultdict(list)
    containers = Counter()
    for row in counter_rows:
        labels = json.loads(row["series_id"])
        container = labels.get("container", "")
        containers[container] += 1
        if container not in {"server", "redis"}:
            continue
        timestamp = finite(row.get("timestamp"))
        counter = finite(row.get("cpu_seconds_total"))
        if timestamp is not None and counter is not None:
            series[(row["service"], row["series_id"])].append((timestamp, counter))
    rates = defaultdict(float)
    for (service, _), samples in series.items():
        samples.sort()
        for (old_t, old_v), (new_t, new_v) in zip(samples, samples[1:]):
            elapsed = new_t - old_t
            delta = new_v - old_v
            if 0 < elapsed <= 20 and delta >= 0:
                rates[(service, new_t)] += delta / elapsed
    node_by_key = {
        (row["service"], finite(row.get("timestamp"))): finite(row.get("cpu_cores"))
        for row in node_rows
    }
    x, y = [], []
    for key, raw_rate in rates.items():
        node_rate = node_by_key.get(key)
        if node_rate is not None:
            x.append(raw_rate)
            y.append(node_rate)
    return x, y, containers


def interval_comparison(
    intervals: list[tuple[float, float]],
    observations: list[dict[str, str]],
    field: str,
) -> dict:
    ordered = sorted(
        enumerate(observations),
        key=lambda item: float(item[1]["timestamp"]),
    )
    ordered_counts = interval_counts(
        intervals, [float(row["timestamp"]) for _, row in ordered]
    )
    reconstructed_by_index = {
        original_index: count
        for (original_index, _), count in zip(ordered, ordered_counts)
    }
    differences = [
        reconstructed_by_index[index] - int(float(row[field]))
        for index, row in enumerate(observations)
    ]
    absolute = [abs(value) for value in differences]
    return {
        "sample_count": len(differences),
        "exact_match_fraction": (
            sum(value == 0 for value in differences) / len(differences)
            if differences else None
        ),
        "bias_reconstructed_minus_driver": average(differences),
        "mae_operations": average(absolute),
        "rmse_operations": (
            math.sqrt(average([value * value for value in differences]))
            if differences else None
        ),
        "p95_absolute_error_operations": nearest_rank(absolute),
        "max_absolute_error_operations": max(absolute) if absolute else None,
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def process_d1(output: dict, phase_rows: list, command_rows: list, window_rows: list):
    manifest_path = D1_ROOT / "campaign_order.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    allowed = [
        row for row in manifest["executions"]
        if row.get("split") in {"train", "validation", "control"}
        and row.get("role") in {"study", "drift_control"}
    ]
    if Counter(row.get("split") for row in allowed) != Counter(
        {"train": 11, "validation": 8, "control": 3}
    ):
        raise ValueError("D1 non-TEST manifest counts differ from expected 11/8/3")
    test_ids = {row["cell_id"] for row in manifest["executions"] if row.get("split") == "test"}
    opened_ids = set()
    run_summaries = []
    cpu_x, cpu_y = [], []
    collector_hashes = Counter()
    all_input_hashes = {str(manifest_path.relative_to(ROOT)): sha256_path(manifest_path)}
    current_collector_hash = sha256_path(ROOT / "load-testing" / "collect_metrics.py")
    for execution in allowed:
        run_id = execution["cell_id"]
        if run_id in test_ids or run_id in opened_ids:
            raise PermissionError("D1 TEST/duplicate execution access guard failed")
        opened_ids.add(run_id)
        folder = D1_ROOT / run_id
        journal_path = folder / "capacity_events.jsonl"
        journal = read_jsonl(journal_path)
        start_event = next(event for event in journal if event.get("kind") == "start")
        profile = start_event["profile"]
        for key in ("cell_id", "scenario", "split", "seed"):
            if str(profile.get(key)) != str(execution.get(key)):
                raise ValueError(f"{run_id}: manifest/journal mismatch in {key}")
        if profile.get("split") == "test":
            raise PermissionError("D1 TEST journal unexpectedly selected")
        origin = float(start_event["origin"])
        duration = float(profile.get("duration_sec", 2100))
        client_path = folder / "client_requests.csv"
        sessions_path = folder / "sessions.csv"
        in_flight_path = folder / "in_flight.csv"
        driver_path = folder / "driver_report.json"
        meta_path = folder / "meta.json"
        node_path = folder / "node_metrics.csv"
        service_path = folder / "service_metrics.csv"
        span_path = folder / "jaeger_server_spans.csv"
        counter_path = folder / "cpu_counter_10s.csv"
        design_path = folder / "designed_rate.csv"
        for path in (
            journal_path, client_path, sessions_path, in_flight_path,
            driver_path, meta_path, node_path, service_path, span_path, counter_path,
            design_path,
        ):
            if not path.is_file():
                raise FileNotFoundError(f"{run_id}: missing {path.name}")
            all_input_hashes[str(path.relative_to(ROOT))] = sha256_path(path)
        requests, request_counts = operation_records(read_csv(client_path))
        session_rows = read_csv(sessions_path)
        session_intervals_list, session_counts = session_intervals(session_rows)
        inflight_rows = read_csv(in_flight_path)
        driver = json.loads(driver_path.read_text(encoding="utf-8"))
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        collector_hash = meta.get("code_sha256", {}).get("collect_metrics.py")
        if collector_hash:
            collector_hashes[collector_hash] += 1
        nodes = read_csv(node_path)
        services = read_csv(service_path)
        designed = [
            (origin + value, rps)
            for row in read_csv(design_path)
            if (value := finite(row.get("t"))) is not None
            and (rps := finite(row.get("expected_rps"))) is not None
        ]
        spans = read_csv(span_path)
        request_intervals = [
            (row["start"], row["end"])
            for row in requests if row["end"] is not None
        ]
        request_check = interval_comparison(
            request_intervals, inflight_rows, "requests_in_flight"
        )
        session_check = interval_comparison(
            session_intervals_list, inflight_rows, "sessions_in_flight"
        )
        span_concurrency, span_info = span_windows(spans, origin, duration)
        commands, phases = extract_action_rows(
            "D1", execution["split"], run_id, profile, journal,
            requests, nodes, services, designed, duration,
        )
        command_rows.extend(commands)
        phase_rows.extend(phases)

        if execution["split"] == "train":
            by_window_driver = defaultdict(list)
            by_window_cpu = defaultdict(list)
            by_window_throttle = defaultdict(list)
            by_window_starts = defaultdict(list)
            by_window_latencies = defaultdict(list)
            by_window_spans = span_concurrency
            for row in inflight_rows:
                timestamp = finite(row.get("timestamp"))
                if timestamp is not None and origin <= timestamp < origin + duration:
                    index = int((timestamp - origin) // WINDOW_SEC)
                    by_window_driver[index].append(float(row["requests_in_flight"]))
            for row in requests:
                index = int((row["start"] - origin) // WINDOW_SEC)
                if 0 <= index < math.ceil(duration / WINDOW_SEC):
                    by_window_starts[index].append(row)
                    if row["latency"] is not None and not row["censored"]:
                        by_window_latencies[index].append(row["latency"])
            for row in nodes:
                timestamp = finite(row.get("timestamp"))
                if timestamp is None or not origin <= timestamp < origin + duration:
                    continue
                index = int((timestamp - origin) // WINDOW_SEC)
                if row.get("service") == "frontend":
                    if (value := finite(row.get("cpu_cores"))) is not None:
                        by_window_cpu[index].append(value)
                    if (value := finite(row.get("cpu_throttle_ratio"))) is not None:
                        by_window_throttle[index].append(value)
            for index in range(math.ceil(duration / WINDOW_SEC)):
                left = origin + index * WINDOW_SEC
                right = min(origin + duration, left + WINDOW_SEC)
                starts = by_window_starts[index]
                mean_concurrency = operation_mean_concurrency(requests, left, right)
                window_rows.append({
                    "source": "D1",
                    "split": "train",
                    "run_id": run_id,
                    "scenario": profile.get("scenario"),
                    "window_index": index,
                    "window_start_epoch": left,
                    "window_duration_sec": right - left,
                    "client_operation_starts": len(starts),
                    "client_starts_per_sec": len(starts) / (right - left),
                    "client_start_cohort_p95_ms": nearest_rank(by_window_latencies[index]),
                    "client_interval_mean_concurrency": mean_concurrency,
                    "driver_requests_in_flight_mean": average(by_window_driver[index]),
                    "frontend_cpu_cores_mean": average(by_window_cpu[index]),
                    "frontend_cpu_throttle_ratio_mean": average(by_window_throttle[index]),
                    "sampled_frontend_span_mean_concurrency": by_window_spans.get(index),
                    "in_flight_source": "Mẫu driver và tái dựng từ thời điểm bắt đầu/kết thúc của client",
                })
        counter_rows = read_csv(counter_path)
        x, y, container_counts = load_cpu_counter_rates(counter_rows, nodes)
        cpu_x.extend(x)
        cpu_y.extend(y)
        report_counts = {
            "driver_requests_started": int(driver.get("requests_started", -1)),
            "client_request_rows_with_start": request_counts["rows_with_start"],
            "driver_sessions_started": int(driver.get("sessions_started", -1)),
            "session_rows_started": session_counts["started_sessions"],
            "driver_requests_completed": int(driver.get("requests_completed", -1)),
            "client_rows_completed": request_counts["completed_rows"],
            "driver_dropped_sessions": int(driver.get("dropped", -1)),
            "session_rows_dropped": session_counts["dropped_sessions"],
        }
        run_summaries.append({
            "source": "D1",
            "split": execution["split"],
            "run_id": run_id,
            "scenario": profile.get("scenario"),
            "load_multiplier": finite(profile.get("load_multiplier")),
            "focus_service": profile.get("focus_service"),
            "historical_collect_metrics_sha256": collector_hash,
            "request_interval_conservation": request_counts,
            "session_interval_conservation": session_counts,
            "driver_counter_conservation": report_counts,
            "driver_counter_equalities": {
                "requests_started_matches_rows": report_counts["driver_requests_started"] == report_counts["client_request_rows_with_start"],
                "sessions_started_matches_intervals": report_counts["driver_sessions_started"] == report_counts["session_rows_started"],
                "requests_completed_matches_rows": report_counts["driver_requests_completed"] == report_counts["client_rows_completed"],
                "dropped_sessions_match": report_counts["driver_dropped_sessions"] == report_counts["session_rows_dropped"],
            },
            "driver_inflight_vs_client_interval_reconstruction": request_check,
            "driver_session_inflight_vs_session_intervals": session_check,
            "frontend_sampled_spans": span_info,
            "cpu_counter_container_rows": dict(container_counts),
            "action_command_count": len(commands),
            "action_stage_count": len({
                row["action_index"] for row in commands
            }),
        })
    cpu_pairs = list(zip(cpu_x, cpu_y))
    residuals = [measured - raw for raw, measured in cpu_pairs]
    output["d1"] = {
        "manifest_non_test_counts": dict(Counter(row["split"] for row in allowed)),
        "opened_execution_count": len(opened_ids),
        "test_execution_count": len(test_ids),
        "test_raw_opened": False,
        "raw_run_summaries": run_summaries,
        "cpu_counter_10s_vs_prometheus_rate": {
            "paired_service_timestamp_count": len(cpu_pairs),
            "counter_delta_unit": "Hiệu cpu_seconds_total chia thời gian = số core CPU",
            "node_metric_unit": "CPU core từ Prometheus rate(); cửa sổ lịch sử không được lưu trong meta",
            "historical_collect_metrics_sha256_counts": dict(collector_hashes),
            "current_collect_metrics_sha256": current_collector_hash,
            "historical_collector_matches_current": (
                len(collector_hashes) == 1
                and next(iter(collector_hashes)) == current_collector_hash
            ),
            "historical_rate_window_verified": False,
            "counter_series_population": "Chỉ container ứng dụng server/redis; không gồm sidecar",
            "mae_cores": average([abs(value) for value in residuals]),
            "bias_metric_minus_counter_cores": average(residuals),
            "spearman": spearman(cpu_x, cpu_y),
            "interpretation": "Hai chuỗi có độ làm trơn thời gian khác nhau; đây là kiểm tra tương hợp đơn vị/quần thể, không phải đẳng thức",
        },
        "input_sha256": all_input_hashes,
    }
    return run_summaries


def process_d2(
    output: dict, phase_rows: list, command_rows: list, window_rows: list
) -> list[dict]:
    for path in (D2_CLIENT, D2_ANALYSIS, D2_TRACES):
        if not path.is_file():
            raise FileNotFoundError(path)
    summaries = []
    input_hashes = {
        str(path.relative_to(ROOT)): sha256_path(path)
        for path in (D2_CLIENT, D2_ANALYSIS, D2_TRACES)
    }
    with zipfile.ZipFile(D2_CLIENT) as clients, zipfile.ZipFile(D2_ANALYSIS) as analysis, zipfile.ZipFile(D2_TRACES) as traces:
        prefixes = sorted({
            name.split("/")[0] for name in clients.namelist()
            if name.endswith("/client_requests.csv")
        })
        if len(prefixes) != 6:
            raise ValueError(f"Expected 6 D2 development runs, found {len(prefixes)}")
        for run_id in prefixes:
            journal = [
                json.loads(line)
                for line in analysis.read(f"{run_id}/capacity_events.jsonl").decode().splitlines()
                if line.strip()
            ]
            start_event = next(event for event in journal if event.get("kind") == "start")
            profile = start_event["profile"]
            if profile.get("split") != "pilot_development":
                raise PermissionError(f"{run_id} is not D2 development evidence")
            origin = float(start_event["origin"])
            duration = float(profile.get("duration_sec", 1260))
            requests, request_counts = operation_records(
                read_csv_bytes(clients.read(f"{run_id}/client_requests.csv"))
            )
            nodes = read_csv_bytes(analysis.read(f"{run_id}/node_metrics.csv"))
            services = read_csv_bytes(analysis.read(f"{run_id}/service_metrics.csv"))
            report = json.loads(analysis.read(f"{run_id}/collect_report.json").decode())
            design_name = f"{run_id}/designed_rate.csv"
            designed = []
            if design_name in analysis.namelist():
                designed = [
                    (origin + value, rate)
                    for row in read_csv_bytes(analysis.read(design_name))
                    if (value := finite(row.get("t"))) is not None
                    and (rate := finite(row.get("expected_rps"))) is not None
                ]
            span_name = f"{run_id}/jaeger_server_spans.csv"
            span_rows = read_csv_bytes(traces.read(span_name)) if span_name in traces.namelist() else []
            span_concurrency, span_info = span_windows(span_rows, origin, duration)
            commands, phases = extract_action_rows(
                "D2", "pilot_development", run_id, profile, journal,
                requests, nodes, services, designed, duration,
            )
            command_rows.extend(commands)
            phase_rows.extend(phases)
            if not commands:
                summaries.append({
                    "source": "D2",
                    "split": "pilot_development",
                    "run_id": run_id,
                    "scenario": profile.get("scenario"),
                    "command_count": 0,
                    "action_start_count": sum(e.get("kind") == "action_start" for e in journal),
                    "client_request_interval_rows": request_counts,
                    "driver_inflight_file_available": False,
                    "frontend_sampled_spans": span_info,
                })
            else:
                summaries.append({
                    "source": "D2",
                    "split": "pilot_development",
                    "run_id": run_id,
                    "scenario": profile.get("scenario"),
                    "focus_service": profile.get("focus_service"),
                    "command_count": len(commands),
                    "action_start_count": sum(e.get("kind") == "action_start" for e in journal),
                    "client_request_interval_rows": request_counts,
                    "driver_inflight_file_available": False,
                    "frontend_sampled_spans": span_info,
                    "measurement_summary_keys": list(
                        json.loads(analysis.read(f"{run_id}/pilot_measurement_summary.json").decode())
                    ),
                    "collect_report_clock": {
                        "start": report.get("start"),
                        "end": report.get("end"),
                        "step": report.get("step"),
                    },
                })
            for window_index in range(math.ceil(duration / WINDOW_SEC)):
                left = origin + window_index * WINDOW_SEC
                right = min(origin + duration, left + WINDOW_SEC)
                cohort = [
                    op for op in requests
                    if left <= op["start"] < right
                ]
                latencies = [
                    op["latency"] for op in cohort
                    if op["latency"] is not None and not op["censored"]
                ]
                target = profile.get("focus_service")
                window_rows.append({
                    "source": "D2",
                    "split": "pilot_development",
                    "run_id": run_id,
                    "scenario": profile.get("scenario"),
                    "window_index": window_index,
                    "window_start_epoch": left,
                    "window_duration_sec": right - left,
                    "client_operation_starts": len(cohort),
                    "client_starts_per_sec": len(cohort) / (right - left),
                    "client_start_cohort_p95_ms": nearest_rank(latencies),
                    "client_interval_mean_concurrency": operation_mean_concurrency(requests, left, right),
                    "driver_requests_in_flight_mean": None,
                    "frontend_cpu_cores_mean": average(node_values(nodes, "frontend", "cpu_cores", left, right)),
                    "frontend_cpu_throttle_ratio_mean": average(node_values(nodes, "frontend", "cpu_throttle_ratio", left, right)),
                    "target_service": target,
                    "target_cpu_cores_mean": average(node_values(nodes, target, "cpu_cores", left, right)) if target else None,
                    "sampled_frontend_span_mean_concurrency": span_concurrency.get(window_index),
                    "in_flight_source": "Tái dựng từ start/end request client; D2 không có in_flight.csv",
                })
    output["d2"] = {
        "run_count": len(summaries),
        "evidence_role": "development only; not independent holdout",
        "runs": summaries,
        "driver_inflight_file_available": False,
        "input_sha256": input_hashes,
    }
    return summaries


def process_smoke(command_rows: list[dict], phase_rows: list[dict]) -> dict:
    summaries = []
    input_hashes = {}
    for folder in sorted(path for path in SMOKE_ROOT.iterdir() if path.is_dir()):
        journal_path = folder / "capacity_events.jsonl"
        journal = read_jsonl(journal_path)
        start_event = next(event for event in journal if event.get("kind") == "start")
        profile = start_event["profile"]
        origin = float(start_event["origin"])
        duration = float(profile.get("duration_sec", 2100))
        for name in (
            "capacity_events.jsonl", "node_metrics.csv", "service_metrics.csv",
            "locust_stats.csv", "locust_stats_history.csv", "jaeger_server_spans.csv",
        ):
            path = folder / name
            if path.exists():
                input_hashes[str(path.relative_to(ROOT))] = sha256_path(path)
        nodes = read_csv(folder / "node_metrics.csv")
        services = read_csv(folder / "service_metrics.csv")
        spans = read_csv(folder / "jaeger_server_spans.csv")
        locust = read_csv(folder / "locust_stats.csv")
        history = read_csv(folder / "locust_stats_history.csv")
        commands, phases = extract_action_rows(
            "smoke_v1", "smoke_development", folder.name, profile, journal,
            [], nodes, services, [], duration,
        )
        command_rows.extend(commands)
        phase_rows.extend(phases)
        homepage = next(
            (row for row in locust if row.get("Type") == "GET" and row.get("Name") == "GET /"),
            None,
        )
        valid_history = [
            finite(row.get("95%")) for row in history
            if row.get("Name") == "Aggregated"
        ]
        valid_history = [value for value in valid_history if value is not None]
        span_concurrency, span_info = span_windows(spans, origin, duration)
        target = profile.get("focus_service", "recommendationservice")
        run_commands = [row for row in commands]
        summaries.append({
            "source": "smoke_v1",
            "run_id": folder.name,
            "scenario": profile.get("scenario"),
            "focus_service": target,
            "command_count": len(run_commands),
            "commands": [
                {
                    "from": row["from_desired"],
                    "to": row["to_desired"],
                    "ready_delay_upper_sec": row["ready_delay_upper_sec"],
                    "isolated": row["isolated_single_service_action"],
                }
                for row in run_commands
            ],
            "locust_get_homepage_aggregate_p95_ms": (
                finite(homepage.get("95%")) if homepage else None
            ),
            "locust_get_homepage_request_count": (
                finite(homepage.get("Request Count")) if homepage else None
            ),
            "locust_history_aggregated_1s_p95_median_ms": statistics.median(valid_history) if valid_history else None,
            "locust_history_valid_1s_percentile_rows": len(valid_history),
            "client_requests_available": (folder / "client_requests.csv").is_file(),
            "in_flight_available": (folder / "in_flight.csv").is_file(),
            "exact_client_operation_start_cohort_p95_available": False,
            "sampled_frontend_spans": span_info,
            "sampled_frontend_span_mean_concurrency_median": statistics.median(span_concurrency.values()) if span_concurrency else None,
            "target_cpu_cores_mean": average([
                value for row in nodes
                if row.get("service") == target
                and (value := finite(row.get("cpu_cores"))) is not None
            ]),
            "target_cpu_throttle_ratio_max": max([
                value for row in nodes
                if row.get("service") == target
                and (value := finite(row.get("cpu_throttle_ratio"))) is not None
            ], default=None),
            "latency_semantics": "Thống kê/history Locust theo route; không phải p95 chính xác của cohort operation theo thời điểm bắt đầu",
        })
    return {
        "run_count": len(summaries),
        "runs": summaries,
        "input_sha256": input_hashes,
    }


def summarize_action_support(command_rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for row in command_rows:
        key = (
            row["source"], row["split"], row.get("scenario"), row["service"],
            row["from_desired"], row["to_desired"],
        )
        groups[key].append(row)
    result = []
    for key, rows in sorted(groups.items(), key=lambda item: tuple(map(str, item[0]))):
        result.append({
            "source": key[0],
            "split": key[1],
            "scenario": key[2],
            "service": key[3],
            "from_desired": key[4],
            "to_desired": key[5],
            "command_count": len(rows),
            "execution_count": len({row["run_id"] for row in rows}),
            "isolated_command_count": sum(row["isolated_single_service_action"] for row in rows),
            "isolated_execution_count": len({
                row["run_id"] for row in rows if row["isolated_single_service_action"]
            }),
            "observed_ready_count": sum(row["readiness_observed"] for row in rows),
            "mean_ready_delay_upper_sec": average([
                row["ready_delay_upper_sec"] for row in rows
                if row["ready_delay_upper_sec"] is not None
            ]),
            "mean_pre_to_steady_client_p95_change_ms": average([
                row["steady_client_p95_ms"] - row["pre_client_p95_ms"]
                for row in rows
                if row["steady_client_p95_ms"] is not None
                and row["pre_client_p95_ms"] is not None
            ]),
            "causal_action_effect_identified": False,
        })
    return result


def summarize_inflight(window_rows: list[dict]) -> dict:
    by_run = defaultdict(list)
    for row in window_rows:
        if row.get("source") == "D1" and row.get("split") == "train":
            by_run[row["run_id"]].append(row)
    run_results = []
    for run_id, rows in sorted(by_run.items()):
        ordered = sorted(rows, key=lambda row: row["window_index"])
        valid = [
            row for row in ordered
            if row["client_interval_mean_concurrency"] is not None
            and row["client_start_cohort_p95_ms"] is not None
        ]
        ranked = sorted(valid, key=lambda row: row["client_interval_mean_concurrency"])
        q = max(1, len(ranked) // 4)
        low, high = ranked[:q], ranked[-q:]
        def diff(field):
            left = average([row[field] for row in low if row.get(field) is not None])
            right = average([row[field] for row in high if row.get(field) is not None])
            return right - left if left is not None and right is not None else None
        run_results.append({
            "run_id": run_id,
            "windows": len(ordered),
            "spearman_client_concurrency_vs_p95": spearman(
                [row["client_interval_mean_concurrency"] for row in valid],
                [row["client_start_cohort_p95_ms"] for row in valid],
            ),
            "spearman_client_concurrency_vs_frontend_cpu": spearman(
                [row["client_interval_mean_concurrency"] for row in valid
                 if row.get("frontend_cpu_cores_mean") is not None],
                [row["frontend_cpu_cores_mean"] for row in valid
                 if row.get("frontend_cpu_cores_mean") is not None],
            ),
                "spearman_client_concurrency_vs_frontend_cpu_throttle": spearman(
                    [row["client_interval_mean_concurrency"] for row in valid
                     if row.get("frontend_cpu_throttle_ratio_mean") is not None],
                    [row["frontend_cpu_throttle_ratio_mean"] for row in valid
                     if row.get("frontend_cpu_throttle_ratio_mean") is not None],
                ),
            "top_vs_bottom_quartile_p95_delta_ms": diff("client_start_cohort_p95_ms"),
            "top_vs_bottom_quartile_frontend_cpu_delta_cores": diff("frontend_cpu_cores_mean"),
                "top_vs_bottom_quartile_frontend_throttle_delta": diff("frontend_cpu_throttle_ratio_mean"),
            "top_vs_bottom_quartile_starts_per_sec_delta": diff("client_starts_per_sec"),
        })
    fields = (
        "spearman_client_concurrency_vs_p95",
        "spearman_client_concurrency_vs_frontend_cpu",
        "spearman_client_concurrency_vs_frontend_cpu_throttle",
        "top_vs_bottom_quartile_p95_delta_ms",
        "top_vs_bottom_quartile_frontend_cpu_delta_cores",
        "top_vs_bottom_quartile_frontend_throttle_delta",
        "top_vs_bottom_quartile_starts_per_sec_delta",
    )
    return {
        "execution_level_results": run_results,
        "execution_level_summary": {
            field: summarize([
                row[field] for row in run_results if row[field] is not None
            ])
            for field in fields
        },
        "interpretation": "Liên hệ mô tả trong từng execution; concurrency không phải độ sâu queue nội bộ và không nhận dạng hiệu ứng nhân quả của scale",
    }


def summarize_action_responses(command_rows: list[dict]) -> list[dict]:
    grouped = defaultdict(lambda: defaultdict(list))
    for row in command_rows:
        before, after = row.get("pre_client_p95_ms"), row.get("steady_client_p95_ms")
        if before is None or after is None:
            continue
        key = (
            row["source"], row["split"], row.get("scenario"), row["service"],
            row["from_desired"], row["to_desired"],
        )
        grouped[key][row["run_id"]].append({
            "pre": float(before),
            "steady": float(after),
            "isolated": bool(row["isolated_single_service_action"]),
        })
    output = []
    for key, by_run in sorted(grouped.items(), key=lambda item: tuple(map(str, item[0]))):
        run_deltas = []
        run_pre = []
        run_steady = []
        isolated_runs = 0
        for values in by_run.values():
            run_pre.append(statistics.fmean(value["pre"] for value in values))
            run_steady.append(statistics.fmean(value["steady"] for value in values))
            run_deltas.append(statistics.fmean(value["steady"] - value["pre"] for value in values))
            isolated_runs += int(all(value["isolated"] for value in values))
        output.append({
            "source": key[0],
            "split": key[1],
            "scenario": key[2],
            "service": key[3],
            "from_desired": key[4],
            "to_desired": key[5],
            "event_count": sum(len(values) for values in by_run.values()),
            "execution_count": len(by_run),
            "isolated_execution_count": isolated_runs,
            "pre_client_p95_ms_mean_by_execution": statistics.fmean(run_pre),
            "steady_client_p95_ms_mean_by_execution": statistics.fmean(run_steady),
            "steady_minus_pre_p95_ms_by_execution": summarize(run_deltas),
            "effect_identified": False,
            "interpretation": "So sánh trước/sau mang tính mô tả; workload và thời điểm không được ngẫu nhiên hóa",
        })
    return output


def summarize_background_vectors(command_rows: list[dict]) -> list[dict]:
    vectors = defaultdict(lambda: defaultdict(set))
    for row in command_rows:
        if not row.get("isolated_single_service_action"):
            continue
        key = (row["source"], row["split"], row.get("scenario"), row["service"])
        vectors[key][row["run_id"]].add(row["other_controlled_replicas_before"])
    return [
        {
            "source": key[0],
            "split": key[1],
            "scenario": key[2],
            "service": key[3],
            "execution_count": len(by_run),
            "distinct_background_vectors_across_executions": len(
                {vector for values in by_run.values() for vector in values}
            ),
            "executions_with_one_fixed_background_vector": sum(
                len(values) == 1 for values in by_run.values()
            ),
            "within_execution_background_changed": any(
                len(values) > 1 for values in by_run.values()
            ),
            "vectors": sorted(
                {vector for values in by_run.values() for vector in values}
            ),
        }
        for key, by_run in sorted(vectors.items(), key=lambda item: tuple(map(str, item[0])))
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "research" / "transition_inflight_evidence")
    args = parser.parse_args()
    output = {
        "schema": "transition_inflight_evidence_v1",
        "data_policy": {
            "d1_test_raw_opened": False,
            "d1_validation_role": "Chỉ là bằng chứng phát triển; không dùng để fit",
            "d1_control_role": "Chỉ là bằng chứng drift-control",
            "d2_role": "Chỉ là dữ liệu phát triển",
            "smoke_role": "Smoke kỹ thuật, không phải xác nhận độc lập",
            "model_fit_performed": False,
            "ppo_training": False,
            "kubernetes_mutation": False,
            "network_access": False,
        },
    }
    command_rows, phase_rows, window_rows = [], [], []
    d1_runs = process_d1(output, phase_rows, command_rows, window_rows)
    d2_runs = process_d2(output, phase_rows, command_rows, window_rows)
    output["smoke_v1"] = process_smoke(command_rows, phase_rows)
    output["action_support_matrix"] = summarize_action_support(command_rows)
    output["action_response_summary"] = summarize_action_responses(command_rows)
    output["isolated_action_background_vectors"] = summarize_background_vectors(command_rows)
    output["inflight_analysis"] = summarize_inflight(window_rows)
    output["execution_level_counts"] = {
        "d1_train_runs": sum(row["split"] == "train" for row in d1_runs),
        "d1_validation_runs": sum(row["split"] == "validation" for row in d1_runs),
        "d1_control_runs": sum(row["split"] == "control" for row in d1_runs),
        "d2_development_runs": len(d2_runs),
        "smoke_runs": output["smoke_v1"]["run_count"],
        "transition_commands_all_sources": len(command_rows),
        "transition_phase_rows": len(phase_rows),
        "d1_train_window_rows": sum(row["source"] == "D1" for row in window_rows),
        "test_raw_opened": False,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "transition_commands.csv", command_rows)
    write_csv(args.out / "transition_phase_panel.csv", phase_rows)
    write_csv(args.out / "inflight_windows_d1_d2.csv", window_rows)
    write_csv(args.out / "action_support_matrix.csv", output["action_support_matrix"])
    write_csv(
        args.out / "d1_execution_integrity.csv",
        output["d1"]["raw_run_summaries"],
    )
    report_path = args.out / "transition_inflight_evidence.json"
    report_path.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    output_hashes = {
        name: sha256_path(args.out / name)
        for name in (
            "transition_commands.csv",
            "transition_phase_panel.csv",
            "inflight_windows_d1_d2.csv",
            "action_support_matrix.csv",
            "d1_execution_integrity.csv",
        )
    }
    output["output_sha256"] = output_hashes
    report_path.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "out": str(args.out.resolve()),
        "counts": output["execution_level_counts"],
        "d1_inflight": output["inflight_analysis"]["execution_level_summary"],
        "report_sha256": sha256_path(report_path),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
