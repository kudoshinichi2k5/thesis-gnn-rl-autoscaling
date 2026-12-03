#!/usr/bin/env python3
"""Fit small execution-grouped empirical response models from D1 TRAIN only."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
sys.path.insert(0, str(ROOT / "research"))

from control_oriented_simulator import (  # noqa: E402
    CONTROLLED_SERVICES,
    SERVICES,
    SERVICE_HOP_RATE_UNIT,
)
from run_control_simulator import build_simulator, verify_provenance  # noqa: E402
from task2_offline_train_eval import designed_ticks, graph_contract  # noqa: E402


CAMPAIGN_ROOT = ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync"
EVIDENCE_ROOT = ROOT / "research" / "transition_inflight_evidence"
PHASE_PATH = EVIDENCE_ROOT / "transition_phase_panel.csv"
COMMAND_PATH = EVIDENCE_ROOT / "transition_commands.csv"
ORDER_PATH = CAMPAIGN_ROOT / "campaign_order.json"
TWIN_PATH = ROOT / "artifacts/handoffs/digital-twin/results (8).zip"
CONFIG_PATH = ROOT / "research" / "control_simulator_defaults_v1.json"
SCENARIOS = ("nhpp", "mmpp", "onoff", "pareto")
PHASES = (
    "pre_action_30s",
    "action_to_ready",
    "post_ready_0_30s",
    "post_ready_steady_30_120s",
)
TARGETS = (
    "target_cpu_cores_mean",
    "target_cpu_throttle_ratio_mean",
    "client_starts_per_sec",
    "client_start_cohort_p95_ms",
    "client_interval_mean_concurrency",
    "frontend_cpu_cores_mean",
    "frontend_cpu_throttle_ratio_mean",
    "target_sampled_server_p95_ms_mean",
)
MODEL_NAMES = ("persistence", "ridge_load_history", "ridge_action_conditioned")
ALPHA = 10.0
TICK_SECONDS = 10


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def number(row: dict[str, Any], key: str) -> float:
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError):
        return math.nan
    return value if math.isfinite(value) else math.nan


def as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes"}


def close(left: float, right: float, tolerance: float = 1.0) -> bool:
    return abs(left - right) <= tolerance


def read_d1_train() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    manifest = json.loads(ORDER_PATH.read_text(encoding="utf-8"))
    executions = [
        item for item in manifest["executions"]
        if item.get("split") == "train" and item.get("role") == "study"
    ]
    run_ids = {item["cell_id"] for item in executions}
    if len(run_ids) != 11 or len(executions) != 11:
        raise ValueError("D1 TRAIN must contain exactly 11 distinct study executions")

    phase_rows = [
        row for row in read_csv(PHASE_PATH)
        if row["source"] == "D1" and row["split"].lower() == "train"
    ]
    command_rows = [
        row for row in read_csv(COMMAND_PATH)
        if row["source"] == "D1" and row["split"].lower() == "train"
    ]
    if {row["run_id"] for row in phase_rows} != run_ids:
        raise ValueError("phase-panel execution IDs differ from the D1 TRAIN manifest")
    if {row["run_id"] for row in command_rows} != run_ids:
        raise ValueError("transition-command execution IDs differ from the D1 TRAIN manifest")
    if len(command_rows) != 33 or len(phase_rows) != 132:
        raise ValueError("expected 33 TRAIN commands and four phase rows per command")
    if any(not as_bool(row["isolated_single_service_action"]) for row in command_rows):
        raise ValueError("D1 TRAIN action model requires the documented isolated-action rows")
    if any(int(row["changed_service_count"]) != 1 for row in command_rows):
        raise ValueError("joint-action rows must not be duplicated as service-level outcomes")

    for row in phase_rows:
        for key in ("phase_start_epoch", "phase_end_epoch", "duration_sec"):
            row[key] = number(row, key)
        for key in TARGETS + (
            "designed_frontend_rps_mean",
            "client_operation_starts",
            "client_observed_latency_n",
            "http_error_operations",
            "transport_error_operations",
            "target_sampled_span_count",
            "target_sampled_span_metric_rows",
        ):
            row[key] = number(row, key)
        if row["phase_end_epoch"] <= row["phase_start_epoch"]:
            raise ValueError(f"non-positive phase interval: {row['run_id']} {row['phase']}")
    for row in command_rows:
        for key in (
            "action_index", "seed", "from_desired", "from_ready", "to_desired",
            "delta_replicas", "changed_service_count", "command_epoch",
            "action_epoch", "elapsed_at_command_sec", "ready_epoch",
            "ready_delay_lower_sec", "ready_delay_upper_sec",
        ):
            row[key] = number(row, key)
        row["background_replicas_before"] = json.loads(row["background_replicas_before"])
        row["other_controlled_replicas_before"] = json.loads(row["other_controlled_replicas_before"])

    return phase_rows, command_rows, manifest


def validate_phase_boundaries(
    phase_rows: list[dict[str, Any]],
    command_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    grouped_phases: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    grouped_commands: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in phase_rows:
        key = (row["run_id"], int(row["action_index"]))
        if row["phase"] in grouped_phases[key]:
            raise ValueError(f"duplicate phase row: {key} {row['phase']}")
        grouped_phases[key][row["phase"]] = row
    for command in command_rows:
        grouped_commands[command["run_id"]].append(command)

    violations: list[str] = []
    checked_phase_groups = 0
    workload_phase_count = 0
    workload_panel_comparison_count = 0
    workload_panel_mismatch_count = 0
    workload_panel_max_abs_delta = 0.0
    trace_bounds: dict[str, tuple[float, float]] = {}
    for run_id in sorted(grouped_commands):
        folder = CAMPAIGN_ROOT / run_id
        driver = json.loads((folder / "driver_report.json").read_text(encoding="utf-8"))
        start = float(driver["trace_start_epoch"])
        duration = int(float(driver["duration"]))
        end = start + duration
        trace_bounds[run_id] = (start, end)
        rate_rows = read_csv(folder / "designed_rate.csv")
        ticks = [int(float(row["t"])) for row in rate_rows]
        if ticks != list(range(duration)):
            violations.append(
                f"{run_id}: designed_rate.csv does not cover every 1s trace tick"
            )
            continue
        trace_rates = [
            (start + tick, start + tick + 1.0, float(rate_rows[tick]["expected_rps"]))
            for tick in range(duration)
        ]
        run_commands = sorted(grouped_commands[run_id], key=lambda item: item["action_index"])
        if len(run_commands) != 3:
            violations.append(f"{run_id}: expected 3 actions, found {len(run_commands)}")
        previous_end = start
        for command in run_commands:
            action_index = int(command["action_index"])
            key = (run_id, action_index)
            phases = grouped_phases.get(key, {})
            if set(phases) != set(PHASES):
                violations.append(f"{run_id}/{action_index}: phase set mismatch")
                continue
            checked_phase_groups += 1
            pre = phases["pre_action_30s"]
            to_ready = phases["action_to_ready"]
            post = phases["post_ready_0_30s"]
            steady = phases["post_ready_steady_30_120s"]
            cmd_epoch = command["command_epoch"]
            ready_epoch = command["ready_epoch"]
            comparisons = (
                (pre["phase_end_epoch"], cmd_epoch, "pre-action end/command"),
                (to_ready["phase_start_epoch"], cmd_epoch, "transition start/command"),
                (to_ready["phase_end_epoch"], ready_epoch, "transition end/READY"),
                (post["phase_start_epoch"], ready_epoch, "post-ready start/READY"),
                (steady["phase_start_epoch"], ready_epoch + 30.0, "steady start/READY+30"),
            )
            for left, right, label in comparisons:
                if not close(left, right, 1.0):
                    violations.append(f"{run_id}/{action_index}: {label} differs ({left}, {right})")
            if not close(pre["phase_start_epoch"], cmd_epoch - 30.0, 1.0):
                violations.append(f"{run_id}/{action_index}: pre-action window is not 30s")
            if not close(post["phase_end_epoch"] - post["phase_start_epoch"], 30.0, 1.0):
                violations.append(f"{run_id}/{action_index}: post-ready window is not 30s")
            if steady["phase_end_epoch"] > ready_epoch + 120.0 + 1.0:
                violations.append(f"{run_id}/{action_index}: steady window exceeds 120s after READY")
            for phase in phases.values():
                if phase["phase_start_epoch"] < start - 1.0 or phase["phase_end_epoch"] > end + 1.0:
                    violations.append(f"{run_id}/{action_index}: phase outside actual driver trace")
                weighted_rate = 0.0
                covered_sec = 0.0
                for tick_start, tick_end, expected_rps in trace_rates:
                    overlap = max(
                        0.0,
                        min(phase["phase_end_epoch"], tick_end)
                        - max(phase["phase_start_epoch"], tick_start),
                    )
                    weighted_rate += overlap * expected_rps
                    covered_sec += overlap
                if not close(covered_sec, phase["duration_sec"], 0.01):
                    violations.append(
                        f"{run_id}/{action_index}/{phase['phase']}: designed trace "
                        f"covers {covered_sec:.4f}s of {phase['duration_sec']:.4f}s"
                    )
                phase["trace_designed_frontend_rps_mean"] = (
                    weighted_rate / covered_sec if covered_sec > 0 else math.nan
                )
                workload_phase_count += 1
                panel_rate = number(phase, "designed_frontend_rps_mean")
                if math.isfinite(panel_rate):
                    delta = abs(phase["trace_designed_frontend_rps_mean"] - panel_rate)
                    workload_panel_comparison_count += 1
                    workload_panel_max_abs_delta = max(workload_panel_max_abs_delta, delta)
                    if delta > 0.1:
                        workload_panel_mismatch_count += 1
            elapsed = command["elapsed_at_command_sec"]
            if not close(elapsed, cmd_epoch - start, 2.0):
                violations.append(f"{run_id}/{action_index}: command offset differs from trace clock")
            if pre["phase_start_epoch"] < previous_end - 1.0:
                violations.append(f"{run_id}/{action_index}: action phase overlaps prior action")
            previous_end = steady["phase_end_epoch"]
        if previous_end > end + 1.0:
            violations.append(f"{run_id}: last action phase exceeds driver trace end")

    if violations:
        raise ValueError("phase-boundary validation failed: " + "; ".join(violations[:12]))
    return {
        "status": "PASS",
        "phase_groups_checked": checked_phase_groups,
        "executions_checked": len(grouped_commands),
        "phase_bounds_source": "driver_report.json trace_start_epoch + duration",
        "workload_trace_validation": {
            "phase_intervals_covered": workload_phase_count,
            "source": "per-second designed_rate.csv expected_rps weighted by exact phase overlap",
            "used_for_model_features": "trace_designed_frontend_rps_mean",
            "nonmissing_phase_panel_comparisons": workload_panel_comparison_count,
            "panel_rate_differences_over_0_1_rps": workload_panel_mismatch_count,
            "maximum_panel_rate_difference_rps": workload_panel_max_abs_delta,
            "panel_values_used_as_features": False,
        },
        "boundaries_checked": [
            "pre-action -> command",
            "command -> observed READY",
            "post-ready 0-30s",
            "steady 30-120s",
            "actual workload trace bounds",
            "non-overlap between consecutive actions",
        ],
    }


def make_transitions(
    phase_rows: list[dict[str, Any]],
    command_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    phase_map = {
        (row["run_id"], int(row["action_index"]), row["phase"]): row
        for row in phase_rows
    }
    commands = {
        (row["run_id"], int(row["action_index"])): row for row in command_rows
    }
    transitions: list[dict[str, Any]] = []
    for run_id, action_index in sorted(commands):
        command = commands[(run_id, action_index)]
        for step, (source_phase, target_phase) in enumerate(zip(PHASES, PHASES[1:])):
            transitions.append({
                "sample_id": f"{run_id}:{action_index}:{step}",
                "run_id": run_id,
                "action_index": action_index,
                "step": step,
                "scenario": command["scenario"],
                "service": command["service"],
                "command": command,
                "source": phase_map[(run_id, action_index, source_phase)],
                "target": phase_map[(run_id, action_index, target_phase)],
                "source_phase": source_phase,
                "target_phase": target_phase,
            })
    return transitions


def _source_replica_vector(
    sample: dict[str, Any],
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    command = sample["command"]
    phase = sample["source_phase"]
    background = command["background_replicas_before"]
    desired = {service: float(background[service]) for service in CONTROLLED_SERVICES}
    ready = dict(desired)
    pending = {service: 0.0 for service in CONTROLLED_SERVICES}
    service = command["service"]
    if phase == "pre_action_30s":
        desired[service] = float(command["from_desired"])
        ready[service] = float(command["from_ready"])
    else:
        desired[service] = float(command["to_desired"])
        if command["delta_replicas"] > 0 and as_bool(command["readiness_observed"]):
            ready[service] = float(command["to_desired"])
        elif command["delta_replicas"] < 0:
            ready[service] = math.nan
            pending[service] = math.nan
    return desired, ready, pending


def _simulated_source_replica_vector(
    sample: dict[str, Any],
    run_commands: list[dict[str, Any]],
    initial_replicas: dict[str, int],
    startup_support: dict[str, dict[str, Any]],
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    source_time = float(sample["source"]["phase_end_epoch"])
    desired = {service: float(initial_replicas[service]) for service in CONTROLLED_SERVICES}
    ready = dict(desired)
    pending = {service: 0.0 for service in CONTROLLED_SERVICES}
    unknown_ready: set[str] = set()
    scheduled: list[tuple[float, str]] = []

    for command in sorted(run_commands, key=lambda item: item["command_epoch"]):
        command_epoch = float(command["command_epoch"])
        if command_epoch >= source_time - 1e-6:
            break
        matured = [item for item in scheduled if item[0] <= command_epoch]
        for _, service in matured:
            if service not in unknown_ready:
                ready[service] += 1.0
                pending[service] = max(0.0, pending[service] - 1.0)
        scheduled = [item for item in scheduled if item[0] > command_epoch]

        service = command["service"]
        delta = int(command["delta_replicas"])
        desired[service] = float(command["to_desired"])
        if delta > 0:
            support = startup_support.get(service)
            if support and int(support["execution_count"]) >= 3:
                pending[service] += 1.0
                scheduled.append((
                    command_epoch + float(support["observed_upper_bound_sec"]),
                    service,
                ))
            else:
                unknown_ready.add(service)
                ready[service] = math.nan
                pending[service] = math.nan
        elif delta < 0:
            unknown_ready.add(service)
            ready[service] = math.nan
            pending[service] = math.nan

    for ready_epoch, service in scheduled:
        if ready_epoch <= source_time and service not in unknown_ready:
            ready[service] += 1.0
            pending[service] = max(0.0, pending[service] - 1.0)
        elif ready_epoch > source_time and service not in unknown_ready:
            pending[service] += 0.0
    return desired, ready, pending


def feature_row(
    sample: dict[str, Any],
    *,
    action_conditioned: bool,
    lag_override: dict[str, float] | None = None,
    replica_state_override: tuple[
        dict[str, float], dict[str, float], dict[str, float]
    ] | None = None,
) -> dict[str, float]:
    source = sample["source"]
    target = sample["target"]
    command = sample["command"]
    values: dict[str, float] = {}
    for scenario in SCENARIOS:
        values[f"scenario_{scenario}"] = float(sample["scenario"] == scenario)
    for service in CONTROLLED_SERVICES:
        values[f"focus_{service}"] = float(sample["service"] == service)

    source_load = number(source, "trace_designed_frontend_rps_mean")
    future_load = number(target, "trace_designed_frontend_rps_mean")
    values["planned_frontend_rps_source"] = source_load
    values["planned_frontend_rps_external_future"] = future_load
    values["planned_frontend_rps_delta_external_future"] = future_load - source_load
    trace_start = (
        float(command["command_epoch"]) - float(command["elapsed_at_command_sec"])
    )
    values["source_elapsed_from_trace_sec"] = float(source["phase_end_epoch"]) - trace_start
    for metric in TARGETS:
        observed = (
            lag_override.get(metric, math.nan)
            if lag_override is not None
            else number(source, metric)
        )
        values[f"lag_{metric}"] = observed
        values[f"lag_missing_{metric}"] = float(not math.isfinite(observed))

    if action_conditioned:
        desired, ready, pending = (
            replica_state_override
            if replica_state_override is not None
            else _source_replica_vector(sample)
        )
        for service in CONTROLLED_SERVICES:
            values[f"desired_at_source_{service}"] = desired[service]
            values[f"ready_at_source_{service}"] = ready[service]
            values[f"ready_missing_at_source_{service}"] = float(not math.isfinite(ready[service]))
            values[f"pending_at_source_{service}"] = pending[service]
            values[f"action_delta_{service}"] = (
                float(command["delta_replicas"]) if service == command["service"] else 0.0
            )
        values["action_from_replicas"] = float(command["from_desired"])
        values["action_to_replicas"] = float(command["to_desired"])
        values["action_delta_focus"] = float(command["delta_replicas"])
        values["action_is_scale_up"] = float(command["delta_replicas"] > 0)
        values["action_is_scale_down_or_reset"] = float(command["delta_replicas"] < 0)
        values["action_is_one_step"] = float(as_bool(command["transition_is_one_step"]))
        values["source_phase_elapsed_after_command_sec"] = max(
            0.0, float(source["phase_end_epoch"]) - float(command["command_epoch"])
        )
        for phase in PHASES:
            values[f"source_phase_{phase}"] = float(sample["source_phase"] == phase)
    return values


def _design_matrix(raw: np.ndarray, medians: np.ndarray, means: np.ndarray, scales: np.ndarray) -> np.ndarray:
    missing = ~np.isfinite(raw)
    filled = np.where(missing, medians, raw)
    expanded = np.concatenate((filled, missing.astype(float)), axis=1)
    return (expanded - means) / scales


def fit_ridge(
    x: np.ndarray,
    y: np.ndarray,
    *,
    alpha: float = ALPHA,
) -> dict[str, np.ndarray | float]:
    if x.ndim != 2 or y.ndim != 1 or len(x) != len(y) or len(y) < 2:
        raise ValueError("ridge fit requires at least two aligned rows")
    if not np.all(np.isfinite(y)):
        raise ValueError("ridge target contains non-finite values")
    medians = np.zeros(x.shape[1], dtype=float)
    for index in range(x.shape[1]):
        finite = x[np.isfinite(x[:, index]), index]
        medians[index] = float(np.median(finite)) if len(finite) else 0.0
    missing = ~np.isfinite(x)
    filled = np.where(missing, medians, x)
    expanded = np.concatenate((filled, missing.astype(float)), axis=1)
    means = expanded.mean(axis=0)
    scales = expanded.std(axis=0)
    scales[scales < 1e-12] = 1.0
    standardized = (expanded - means) / scales
    y_mean = float(y.mean())
    y_scale = float(y.std())
    if y_scale < 1e-12:
        y_scale = 1.0
    standardized_y = (y - y_mean) / y_scale
    design = np.column_stack((np.ones(len(y)), standardized))
    penalty = np.eye(design.shape[1], dtype=float) * alpha
    penalty[0, 0] = 0.0
    beta = np.linalg.solve(design.T @ design + penalty, design.T @ standardized_y)
    return {
        "medians": medians,
        "means": means,
        "scales": scales,
        "beta": beta,
        "y_mean": y_mean,
        "y_scale": y_scale,
    }


def predict_ridge(model: dict[str, Any], x: np.ndarray) -> np.ndarray:
    if x.ndim == 1:
        x = x.reshape(1, -1)
    standardized = _design_matrix(x, model["medians"], model["means"], model["scales"])
    prediction = model["beta"][0] + standardized @ model["beta"][1:]
    return prediction * model["y_scale"] + model["y_mean"]


def _score(observed: list[float], predicted: list[float]) -> dict[str, float | int | None]:
    pairs = [
        (float(y), float(p)) for y, p in zip(observed, predicted)
        if math.isfinite(float(y)) and math.isfinite(float(p))
    ]
    if not pairs:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    errors = np.asarray([p - y for y, p in pairs], dtype=float)
    return {
        "n": len(pairs),
        "mae": float(np.mean(np.abs(errors))),
        "rmse": float(np.sqrt(np.mean(errors ** 2))),
        "bias": float(np.mean(errors)),
    }


def fit_grouped_models(
    transitions: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    dict[tuple[str, str, str], dict[str, Any] | None],
    list[dict[str, Any]],
]:
    run_ids = sorted({sample["run_id"] for sample in transitions})
    rows_by_sample = {sample["sample_id"]: sample for sample in transitions}
    features: dict[tuple[str, str], dict[str, float]] = {}
    for sample in transitions:
        features[(sample["sample_id"], "ridge_load_history")] = feature_row(
            sample, action_conditioned=False
        )
        features[(sample["sample_id"], "ridge_action_conditioned")] = feature_row(
            sample, action_conditioned=True
        )
    feature_names = {
        name: sorted({key for (sample_id, model_name), row in features.items()
                      if model_name == name for key in row})
        for name in MODEL_NAMES[1:]
    }
    predictions: list[dict[str, Any]] = []
    support_diagnostics: dict[str, dict[str, Any]] = {}
    fitted: dict[tuple[str, str, str], dict[str, Any] | None] = {}
    for held_out in run_ids:
        train = [sample for sample in transitions if sample["run_id"] != held_out]
        test = [sample for sample in transitions if sample["run_id"] == held_out]
        train_commands = {
            (sample["command"]["run_id"], int(sample["command"]["action_index"])): sample["command"]
            for sample in train
        }
        fit_commands = list(train_commands.values())
        fit_action_keys = {
            (row["service"], int(row["from_desired"]), int(row["to_desired"]))
            for row in fit_commands
        }
        fit_scenario_action_keys = {
            (
                row["scenario"], row["service"],
                int(row["from_desired"]), int(row["to_desired"]),
            )
            for row in fit_commands
        }
        fit_background = {
            json.dumps(row["background_replicas_before"], sort_keys=True)
            for row in fit_commands
        }
        fit_loads = [
            number(sample["target"], "trace_designed_frontend_rps_mean")
            for sample in train
        ]
        fit_loads = [value for value in fit_loads if math.isfinite(value)]
        for metric in TARGETS:
            valid_train = [
                sample for sample in train
                if math.isfinite(number(sample["source"], metric))
                and math.isfinite(number(sample["target"], metric))
            ]
            valid_test = [
                sample for sample in test
                if math.isfinite(number(sample["source"], metric))
                and math.isfinite(number(sample["target"], metric))
            ]
            for model_name in MODEL_NAMES:
                if model_name == "persistence":
                    fitted[(held_out, model_name, metric)] = None
                    model = None
                else:
                    eligible_runs = {sample["run_id"] for sample in valid_train}
                    if len(eligible_runs) < 3 or len(valid_train) < 6:
                        fitted[(held_out, model_name, metric)] = None
                        model = None
                    else:
                        names = feature_names[model_name]
                        x_train = np.asarray([
                            [features[(sample["sample_id"], model_name)].get(name, math.nan)
                             for name in names]
                            for sample in valid_train
                        ], dtype=float)
                        y_train = np.asarray([
                            number(sample["target"], metric) for sample in valid_train
                        ], dtype=float)
                        model = fit_ridge(x_train, y_train)
                        fitted[(held_out, model_name, metric)] = {
                            "model": model,
                            "feature_names": names,
                        }
                for sample in valid_test:
                    observed = number(sample["target"], metric)
                    if model_name == "persistence":
                        predicted = number(sample["source"], metric)
                    elif model is None:
                        predicted = math.nan
                    else:
                        names = feature_names[model_name]
                        vector = np.asarray([[
                            features[(sample["sample_id"], model_name)].get(name, math.nan)
                            for name in names
                        ]], dtype=float)
                        predicted = float(predict_ridge(model, vector)[0])
                    command = sample["command"]
                    action_key = (
                        command["service"], int(command["from_desired"]),
                        int(command["to_desired"]),
                    )
                    scenario_action_key = (
                        sample["scenario"], *action_key,
                    )
                    background_signature = json.dumps(
                        command["background_replicas_before"], sort_keys=True
                    )
                    future_load = number(sample["target"], "trace_designed_frontend_rps_mean")
                    predictions.append({
                        "fold_run_id": held_out,
                        "run_id": sample["run_id"],
                        "sample_id": sample["sample_id"],
                        "action_index": sample["action_index"],
                        "scenario": sample["scenario"],
                        "service": sample["service"],
                        "from_replicas": sample["command"]["from_desired"],
                        "to_replicas": sample["command"]["to_desired"],
                        "delta_replicas": sample["command"]["delta_replicas"],
                        "source_phase": sample["source_phase"],
                        "target_phase": sample["target_phase"],
                        "model": model_name,
                        "target": metric,
                        "observed": observed,
                        "predicted": predicted,
                        "feature_conditioning": (
                            "recorded_future_workload_and_current_phase_state"
                            if model_name == "ridge_action_conditioned"
                            else "recorded_future_workload_and_lagged_outcomes"
                        ),
                        "action_key_seen_in_fit_executions": action_key in fit_action_keys,
                        "scenario_action_seen_in_fit_executions": scenario_action_key in fit_scenario_action_keys,
                        "exact_background_vector_seen_in_fit": background_signature in fit_background,
                        "future_workload_within_fit_range": bool(
                            fit_loads and math.isfinite(future_load)
                            and min(fit_loads) <= future_load <= max(fit_loads)
                        ),
                        "future_target_outcomes_used_as_features": False,
                        "future_ready_status_used_as_feature": False,
                    })
                    support_diagnostics[sample["sample_id"]] = {
                        "sample_id": sample["sample_id"],
                        "run_id": sample["run_id"],
                        "scenario": sample["scenario"],
                        "service": command["service"],
                        "from_replicas": int(command["from_desired"]),
                        "to_replicas": int(command["to_desired"]),
                        "action_key_seen_in_fit_executions": action_key in fit_action_keys,
                        "scenario_action_seen_in_fit_executions": scenario_action_key in fit_scenario_action_keys,
                        "exact_background_vector_seen_in_fit": background_signature in fit_background,
                        "future_workload_within_fit_range": bool(
                            fit_loads and math.isfinite(future_load)
                            and min(fit_loads) <= future_load <= max(fit_loads)
                        ),
                        "support_interpretation": "factual action/load support only; not causal identification",
                    }
    return predictions, fitted, list(support_diagnostics.values())


def summarize_predictions(
    predictions: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    per_run: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    sample_map: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in predictions:
        key = (row["model"], row["target"], row["target_phase"])
        groups[key].append(row)
        per_run[(row["model"], row["target"], row["target_phase"], row["run_id"])].append(row)
        sample_map[(row["target"], row["target_phase"], row["sample_id"])][row["model"]] = row
    summaries = []
    for (model, target, phase), rows in sorted(groups.items()):
        score = _score([row["observed"] for row in rows], [row["predicted"] for row in rows])
        summaries.append({
            "model": model, "target": target, "target_phase": phase, **score,
        })
    execution_summaries = []
    for (model, target, phase, run_id), rows in sorted(per_run.items()):
        score = _score([row["observed"] for row in rows], [row["predicted"] for row in rows])
        execution_summaries.append({
            "model": model, "target": target, "target_phase": phase,
            "run_id": run_id, **score,
        })
    paired = []
    for (target, phase, sample_id), models in sorted(sample_map.items()):
        if not {"ridge_load_history", "ridge_action_conditioned"} <= set(models):
            continue
        history = models["ridge_load_history"]
        action = models["ridge_action_conditioned"]
        if not (math.isfinite(history["predicted"]) and math.isfinite(action["predicted"])):
            continue
        observed = float(history["observed"])
        paired.append({
            "sample_id": sample_id,
            "run_id": history["run_id"],
            "target": target,
            "target_phase": phase,
            "history_absolute_error": abs(float(history["predicted"]) - observed),
            "action_absolute_error": abs(float(action["predicted"]) - observed),
            "action_minus_history_absolute_error": (
                abs(float(action["predicted"]) - observed)
                - abs(float(history["predicted"]) - observed)
            ),
        })
    return summaries, execution_summaries, paired


def summarize_recursive_rollouts(
    rollouts: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    by_execution: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rollouts:
        grouped[(row["model"], row["target"], row["target_phase"])].append(row)
        by_execution[
            (row["model"], row["target"], row["target_phase"], row["run_id"])
        ].append(row)
    summaries = []
    for (model, target, phase), rows in sorted(grouped.items()):
        score = _score(
            [row["observed"] for row in rows],
            [row["predicted"] for row in rows],
        )
        summaries.append({
            "model": model,
            "target": target,
            "target_phase": phase,
            **score,
        })
    execution_summaries = []
    for (model, target, phase, run_id), rows in sorted(by_execution.items()):
        score = _score(
            [row["observed"] for row in rows],
            [row["predicted"] for row in rows],
        )
        execution_summaries.append({
            "model": model,
            "target": target,
            "target_phase": phase,
            "run_id": run_id,
            **score,
        })
    return summaries, execution_summaries


def observed_pre_post_effects(
    phase_rows: list[dict[str, Any]],
    command_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    phases = {
        (row["run_id"], int(row["action_index"]), row["phase"]): row
        for row in phase_rows
    }
    observations = []
    groups: dict[tuple[str, int, int, str], list[float]] = defaultdict(list)
    for command in command_rows:
        key = (command["run_id"], int(command["action_index"]))
        before = phases[(*key, "pre_action_30s")]
        after = phases[(*key, "post_ready_steady_30_120s")]
        for metric in TARGETS:
            pre = number(before, metric)
            post = number(after, metric)
            if not (math.isfinite(pre) and math.isfinite(post)):
                continue
            delta = post - pre
            transition = (
                command["service"], int(command["from_desired"]),
                int(command["to_desired"]), metric,
            )
            groups[transition].append(delta)
            observations.append({
                "run_id": command["run_id"],
                "action_index": int(command["action_index"]),
                "scenario": command["scenario"],
                "service": command["service"],
                "from_replicas": int(command["from_desired"]),
                "to_replicas": int(command["to_desired"]),
                "metric": metric,
                "pre_action_30s": pre,
                "post_ready_steady_30_120s": post,
                "absolute_change": delta,
                "relative_change_fraction": delta / abs(pre) if abs(pre) > 1e-12 else None,
                "designed_frontend_rps_pre": number(before, "trace_designed_frontend_rps_mean"),
                "designed_frontend_rps_post": number(after, "trace_designed_frontend_rps_mean"),
                "descriptive_only_not_causal": True,
            })
    summaries = []
    for (service, from_replicas, to_replicas, metric), values in sorted(groups.items()):
        array = np.asarray(values, dtype=float)
        summaries.append({
            "service": service,
            "from_replicas": from_replicas,
            "to_replicas": to_replicas,
            "metric": metric,
            "execution_count": len(array),
            "mean_change": float(array.mean()),
            "median_change": float(np.median(array)),
            "sd_change": float(array.std(ddof=1)) if len(array) > 1 else None,
            "min_change": float(array.min()),
            "max_change": float(array.max()),
            "interpretation": "within-execution observed phase change; workload/time confounding remains",
        })
    return observations, summaries


def run_recursive_rollouts(
    transitions: list[dict[str, Any]],
    fitted: dict[tuple[str, str, str], dict[str, Any] | None],
    command_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for sample in transitions:
        grouped[(sample["run_id"], sample["action_index"])].append(sample)
    rows: list[dict[str, Any]] = []
    commands_by_run: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for command in command_rows:
        commands_by_run[command["run_id"]].append(command)
    startup_support = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))["startup_support"]
    initial_by_run = {
        run_id: _read_initial_replicas(CAMPAIGN_ROOT / run_id)
        for run_id in commands_by_run
    }
    for (run_id, action_index), samples in sorted(grouped.items()):
        samples.sort(key=lambda item: item["step"])
        fold = run_id
        for model_name in MODEL_NAMES[1:]:
            first_source = samples[0]["source"]
            lag_state = {metric: number(first_source, metric) for metric in TARGETS}
            for sample in samples:
                predicted_state = _simulated_source_replica_vector(
                    sample,
                    commands_by_run[run_id],
                    initial_by_run[run_id],
                    startup_support,
                )
                feature = feature_row(
                    sample,
                    action_conditioned=(model_name == "ridge_action_conditioned"),
                    lag_override=lag_state,
                    replica_state_override=predicted_state,
                )
                predictions: dict[str, float] = {}
                for metric in TARGETS:
                    fitted_entry = fitted.get((fold, model_name, metric))
                    if fitted_entry is None:
                        predictions[metric] = math.nan
                    else:
                        names = fitted_entry["feature_names"]
                        vector = np.asarray([[
                            feature.get(name, math.nan) for name in names
                        ]], dtype=float)
                        predictions[metric] = float(
                            predict_ridge(fitted_entry["model"], vector)[0]
                        )
                    observed = number(sample["target"], metric)
                    rows.append({
                        "fold_run_id": fold,
                        "run_id": run_id,
                        "action_index": action_index,
                        "step": sample["step"],
                        "source_phase": sample["source_phase"],
                        "target_phase": sample["target_phase"],
                        "service": sample["service"],
                        "scenario": sample["scenario"],
                        "model": model_name,
                        "target": metric,
                        "observed": observed,
                        "predicted": predictions[metric],
                        "outcome_feedback": "recursive_prediction",
                        "future_workload": "registered_design_trace_supplied",
                        "phase_calendar": "observed_phase_boundaries_supplied_for_retrospective_evaluation",
                        "future_observed_ready_state_used": False,
                        "replica_state_conditioning": "initial_snapshot_plus_supported_startup_upper_bound; unsupported transitions remain unknown",
                        "future_performance_outcomes_used": False,
                    })
                lag_state = {
                    metric: (
                        predictions[metric] if math.isfinite(predictions[metric])
                        else lag_state[metric]
                    )
                    for metric in TARGETS
                }
    return rows


def support_rows(command_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[tuple[str, int, int], set[str]] = defaultdict(set)
    scenarios: dict[tuple[str, int, int], set[str]] = defaultdict(set)
    for row in command_rows:
        key = (
            row["service"], int(row["from_desired"]), int(row["to_desired"])
        )
        counts[key].add(row["run_id"])
        scenarios[key].add(row["scenario"])
    rows = []
    for service in CONTROLLED_SERVICES:
        for start, end in ((1, 2), (2, 3), (2, 1), (3, 2), (3, 1)):
            key = (service, start, end)
            runs = counts.get(key, set())
            rows.append({
                "service": service,
                "from_replicas": start,
                "to_replicas": end,
                "delta": end - start,
                "train_execution_count": len(runs),
                "scenarios": ",".join(sorted(scenarios.get(key, set()))),
                "evidence_type": "isolated factual D1 TRAIN transition",
                "model_support": (
                    "SUPPORTED_FOR_FACTUAL_DESCRIPTION"
                    if runs and abs(end - start) == 1 and end > start
                    else "UNSUPPORTED_COUNTERFACTUAL_OR_UNOBSERVED"
                ),
                "drain_or_termination_support": (
                    "UNSUPPORTED" if end < start else "NOT_APPLICABLE"
                ),
            })
    return rows


def error_support(phase_rows: list[dict[str, Any]]) -> dict[str, Any]:
    positives = [
        row for row in phase_rows
        if (number(row, "http_error_operations") > 0)
        or (number(row, "transport_error_operations") > 0)
    ]
    positive_runs = sorted({row["run_id"] for row in positives})
    return {
        "http_error_phase_count": sum(number(row, "http_error_operations") > 0 for row in phase_rows),
        "transport_error_phase_count": sum(number(row, "transport_error_operations") > 0 for row in phase_rows),
        "positive_error_execution_count": len(positive_runs),
        "positive_error_execution_ids": positive_runs,
        "response_model_status": (
            "UNSUPPORTED_NO_POSITIVE_TRAIN_FAILURES"
            if not positives
            else "DESCRIPTIVE_ONLY_INSUFFICIENT_INDEPENDENT_EXECUTIONS"
            if len(positive_runs) < 3
            else "NOT_FITTED_SPARSE_OUTCOME"
        ),
        "error_formula_fitted": False,
    }


def execution_uncertainty(
    execution_summaries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for row in execution_summaries:
        if row["mae"] is not None:
            grouped[(row["model"], row["target"], row["target_phase"])].append(
                float(row["mae"])
            )
    result = []
    for (model, target, phase), values in sorted(grouped.items()):
        array = np.asarray(values, dtype=float)
        result.append({
            "model": model,
            "target": target,
            "target_phase": phase,
            "execution_count": len(values),
            "mean_execution_mae": float(array.mean()),
            "sd_execution_mae": float(array.std(ddof=1)) if len(array) > 1 else None,
            "p10_execution_mae": float(np.quantile(array, 0.1)),
            "p90_execution_mae": float(np.quantile(array, 0.9)),
        })
    return result


def serialize_ridge_models(
    fitted: dict[tuple[str, str, str], dict[str, Any] | None],
    transitions: list[dict[str, Any]],
) -> dict[str, Any]:
    run_ids = sorted({sample["run_id"] for sample in transitions})
    models = []
    parameterless_baseline_count = 0
    unfitted_model_count = 0
    for (held_out, model_name, metric), entry in sorted(fitted.items()):
        if model_name == "persistence":
            parameterless_baseline_count += 1
        if entry is None:
            if model_name != "persistence":
                unfitted_model_count += 1
            continue
        model = entry["model"]
        base_feature_names = entry["feature_names"]
        models.append({
            "held_out_execution": held_out,
            "fit_executions": [run_id for run_id in run_ids if run_id != held_out],
            "model": model_name,
            "target": metric,
            "feature_names": base_feature_names,
            "expanded_feature_names": base_feature_names + [
                f"{name}__missing_indicator" for name in base_feature_names
            ],
            "alpha": ALPHA,
            "x_imputation_medians": model["medians"].tolist(),
            "x_means": model["means"].tolist(),
            "x_scales": model["scales"].tolist(),
            "standardized_coefficients_with_intercept": model["beta"].tolist(),
            "target_mean": model["y_mean"],
            "target_scale": model["y_scale"],
        })
    return {
        "schema": "execution-grouped-ridge-model-parameters-v1",
        "evaluation": "leave-one-execution-out",
        "ridge_alpha": ALPHA,
        "feature_layout": "base features followed by same-order missingness indicators",
        "target_units": {
            "target_cpu_cores_mean": "cores",
            "target_cpu_throttle_ratio_mean": "dimensionless ratio",
            "client_starts_per_sec": "top-level HTTP operation starts per second",
            "client_start_cohort_p95_ms": "milliseconds",
            "client_interval_mean_concurrency": "client in-flight operations; not internal queue depth",
            "frontend_cpu_cores_mean": "cores",
            "frontend_cpu_throttle_ratio_mean": "dimensionless ratio",
            "target_sampled_server_p95_ms_mean": "milliseconds; sampled server spans",
        },
        "models": models,
        "parameterless_persistence_baseline_count": parameterless_baseline_count,
        "unfitted_ridge_model_count": unfitted_model_count,
    }


def _read_initial_replicas(folder: Path) -> dict[str, int]:
    events_path = folder / "capacity_events.jsonl"
    first_snapshot = None
    for line in events_path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("kind") == "snapshot":
            first_snapshot = event["state"]
            break
    if not first_snapshot:
        raise ValueError(f"no initial capacity snapshot in {events_path}")
    node_rows = read_csv(folder / "node_metrics.csv")
    first_by_service: dict[str, dict[str, str]] = {}
    for row in sorted(node_rows, key=lambda item: float(item["timestamp"])):
        first_by_service.setdefault(row["service"], row)
    if set(first_by_service) != set(SERVICES):
        raise ValueError(f"node metric services differ from simulator contract in {folder.name}")
    initial = {
        service: int(round(float(first_by_service[service]["replicas"])))
        for service in SERVICES
    }
    for service, state in first_snapshot.items():
        if service in initial and initial[service] != int(state["ready"]):
            raise ValueError(
                f"initial replica mismatch for {folder.name}/{service}: "
                f"node={initial[service]} capacity={state['ready']}"
            )
    return initial


def _replay_state_mismatches(
    simulator_desired: dict[str, int],
    source_desired: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Return controlled-service desired-state mismatches before replaying an action."""
    missing = sorted(set(CONTROLLED_SERVICES) - set(source_desired))
    mismatches = {
        service: {
            "simulator": simulator_desired[service],
            "recorded": int(source_desired[service]),
        }
        for service in CONTROLLED_SERVICES
        if service in source_desired
        and simulator_desired[service] != int(source_desired[service])
    }
    for service in missing:
        mismatches[service] = {
            "simulator": simulator_desired[service],
            "recorded": None,
        }
    return mismatches


def run_simulator_replays(
    output: Path,
    command_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    provenance = verify_provenance(config)
    with zipfile.ZipFile(TWIN_PATH) as archive:
        params = json.loads(archive.read("digital_twin_rl/digital_twin_params.json"))
    services = list(params["services"])
    if set(services) != set(SERVICES):
        raise ValueError("frozen service graph differs from simulator service contract")
    tick_seconds = int(params["tick_sec"])
    if tick_seconds != TICK_SECONDS:
        raise ValueError(
            f"designed-rate parser expects {TICK_SECONDS}s ticks, Twin uses {tick_seconds}s"
        )
    fanouts = params["fanout_by_scenario"]
    ticks_per_run = 0
    trajectory_rows: list[dict[str, Any]] = []
    action_rows: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []
    commands_by_run: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in command_rows:
        commands_by_run[row["run_id"]].append(row)

    for run_id in sorted(commands_by_run):
        folder = CAMPAIGN_ROOT / run_id
        driver = json.loads((folder / "driver_report.json").read_text(encoding="utf-8"))
        origin = float(driver["trace_start_epoch"])
        duration = float(driver["duration"])
        rates = designed_ticks(folder / "designed_rate.csv", TICK_SECONDS)
        if len(rates) * tick_seconds < duration - 1e-6:
            raise ValueError(f"designed workload does not cover driver duration: {run_id}")
        scenario = commands_by_run[run_id][0]["scenario"]
        propagate = graph_contract(services, fanouts[scenario])
        service_names = list(services)
        initial_replicas = _read_initial_replicas(folder)
        initial_state = {
            service: {
                "desired": initial_replicas[service],
                "ready": initial_replicas[service],
                "starting_remaining_sec": [],
                "terminating": 0,
            }
            for service in SERVICES
        }
        simulator = build_simulator(config, initial_state)
        run_commands = sorted(commands_by_run[run_id], key=lambda item: item["command_epoch"])
        time_points = {origin + index * tick_seconds for index in range(len(rates) + 1)}
        time_points.update(float(row["command_epoch"]) for row in run_commands)
        ordered_times = sorted(point for point in time_points if point <= origin + duration + 1e-6)
        action_at = {float(row["command_epoch"]): row for row in run_commands}
        ticks_per_run += len(ordered_times) - 1
        for step_index, (now, next_time) in enumerate(zip(ordered_times, ordered_times[1:])):
            if next_time <= now:
                raise ValueError(f"non-positive simulator interval in {run_id}")
            rate_index = min(
                len(rates) - 1,
                max(0, int((now - origin + 1e-6) // tick_seconds)),
            )
            service_rates = propagate(rates[rate_index])
            workload = {
                "population_id": run_id,
                "rate_unit": SERVICE_HOP_RATE_UNIT,
                "source": "D1 designed_rate.csv plus frozen graph fanout; future workload supplied",
                "service_rates_rps": {
                    service: float(service_rates[service_names.index(service)])
                    for service in SERVICES
                },
            }
            command = action_at.get(now)
            requested_action: dict[str, int] | None = None
            pre_action_status = None
            source_desired_vector = None
            simulator_desired_vector = None
            state_mismatches = {}
            if command is not None:
                source_desired_vector = command["background_replicas_before"]
                simulator_desired_vector = {
                    service: simulator.state[service].desired
                    for service in CONTROLLED_SERVICES
                }
                state_mismatches = _replay_state_mismatches(
                    simulator_desired_vector, source_desired_vector
                )
                if state_mismatches:
                    pre_action_status = "BLOCKED_REPLAY_STATE_DIVERGENCE"
                elif abs(float(command["delta_replicas"])) != 1:
                    pre_action_status = "BLOCKED_UNSUPPORTED_MULTI_STEP_RESET"
                else:
                    requested_action = {
                        command["service"]: int(command["delta_replicas"])
                    }
            result = simulator.step(
                workload=workload,
                elapsed_sec=next_time - now,
                action=requested_action,
            )
            if command is not None:
                simulator_status = (
                    pre_action_status
                    if pre_action_status is not None
                    else result["action_result"]["status"]
                )
                detail = result["action_result"]["reason"]
                if pre_action_status == "BLOCKED_REPLAY_STATE_DIVERGENCE":
                    detail = (
                        "Recorded D1 TRAIN desired vector differs from simulator state; "
                        "action was not applied."
                    )
                elif pre_action_status == "BLOCKED_UNSUPPORTED_MULTI_STEP_RESET":
                    detail = "No multi-step downscale/drain model was applied."
                action_rows.append({
                    "run_id": run_id,
                    "action_index": int(command["action_index"]),
                    "service": command["service"],
                    "from_replicas": int(command["from_desired"]),
                    "to_replicas": int(command["to_desired"]),
                    "requested_delta": int(command["delta_replicas"]),
                    "simulator_desired_vector_before_json": json.dumps(
                        simulator_desired_vector, sort_keys=True
                    ),
                    "source_desired_vector_before_json": json.dumps(
                        source_desired_vector, sort_keys=True
                    ),
                    "state_mismatches_json": json.dumps(
                        state_mismatches, sort_keys=True
                    ),
                    "state_aligned": not state_mismatches,
                    "simulator_status": simulator_status,
                    "detail": detail,
                })
            ledger = result["resources_after_elapsed"]
            trajectory_rows.append({
                "run_id": run_id,
                "step_index": step_index,
                "actual_epoch_start": now,
                "elapsed_sec": next_time - now,
                "designed_frontend_rps": rates[rate_index],
                "physical_pods": ledger["physical_pods_total"],
                "cpu_request_cores": ledger["cpu_request_cores"],
                "cpu_limit_cores": ledger["cpu_limit_cores"],
                "cpu_consumption_status": ledger["cpu_consumption"]["status"],
                "performance_status": result["performance"]["status"],
                "action_status": result["action_result"]["status"],
            })
        ledger_rows.append({
            "run_id": run_id,
            "simulated_intervals": len(ordered_times) - 1,
            "final_physical_pods": simulator.resource_ledger()["physical_pods_total"],
            "final_cpu_request_cores": simulator.resource_ledger()["cpu_request_cores"],
            "final_cpu_limit_cores": simulator.resource_ledger()["cpu_limit_cores"],
            "pod_seconds": simulator.resource_ledger()["cumulative"]["pod_seconds"],
            "cpu_request_core_seconds": simulator.resource_ledger()["cumulative"]["cpu_request_core_seconds"],
            "cpu_limit_core_seconds": simulator.resource_ledger()["cumulative"]["cpu_limit_core_seconds"],
            "counterfactual_cpu_consumption": "UNSUPPORTED",
            "latency_errors_throughput_response": "UNSUPPORTED",
        })

    write_csv(output / "simulator_trajectories.csv", trajectory_rows, list(trajectory_rows[0]))
    write_csv(output / "simulator_actions.csv", action_rows, [
        "run_id", "action_index", "service", "from_replicas", "to_replicas",
        "requested_delta", "simulator_desired_vector_before_json",
        "source_desired_vector_before_json", "state_mismatches_json",
        "state_aligned", "simulator_status", "detail",
    ])
    write_csv(output / "simulator_resource_ledger.csv", ledger_rows, list(ledger_rows[0]))
    return {
        "status": "EXECUTED_RESOURCE_LIFECYCLE_ONLY",
        "execution_count": len(ledger_rows),
        "simulated_intervals": ticks_per_run,
        "workload_source": "D1 TRAIN designed_rate.csv; actual registered design trace",
        "action_source": "D1 TRAIN transition_commands.csv with exact command_epoch",
        "lifecycle_model": "existing ControlOrientedSimulator; observed D1 TRAIN startup upper bounds",
        "counterfactual_cpu_performance_errors": "UNSUPPORTED",
        "provenance_hashes": provenance,
        "validation": "physical Pod budget enforced by simulator on every step",
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if math.isfinite(float(value)) else None
    return value


def run(output: Path, *, skip_simulator: bool = False) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=False)
    phase_rows, command_rows, manifest = read_d1_train()
    boundary_report = validate_phase_boundaries(phase_rows, command_rows)
    transitions = make_transitions(phase_rows, command_rows)
    predictions, fitted, support_diagnostics = fit_grouped_models(transitions)
    summaries, execution_summaries, paired = summarize_predictions(predictions)
    uncertainty = execution_uncertainty(execution_summaries)
    rollouts = run_recursive_rollouts(transitions, fitted, command_rows)
    rollout_summaries, rollout_execution_summaries = summarize_recursive_rollouts(rollouts)
    parameter_payload = serialize_ridge_models(fitted, transitions)
    one_step_by_key = {
        (row["model"], row["target"], row["target_phase"]): row
        for row in summaries
    }
    rollout_by_key = {
        (row["model"], row["target"], row["target_phase"]): row
        for row in rollout_summaries
    }
    rollout_comparison = []
    for key in sorted(set(one_step_by_key) & set(rollout_by_key)):
        one = one_step_by_key[key]
        recursive = rollout_by_key[key]
        rollout_comparison.append({
            "model": key[0],
            "target": key[1],
            "target_phase": key[2],
            "teacher_forced_mae": one["mae"],
            "recursive_rollout_mae": recursive["mae"],
            "mae_increase_from_feedback": (
                recursive["mae"] - one["mae"]
                if recursive["mae"] is not None and one["mae"] is not None
                else None
            ),
        })
    pre_post_rows, pre_post_summaries = observed_pre_post_effects(
        phase_rows, command_rows
    )
    support = support_rows(command_rows)

    write_csv(output / "one_step_predictions.csv", predictions, list(predictions[0]))
    write_csv(output / "one_step_metrics.csv", summaries, [
        "model", "target", "target_phase", "n", "mae", "rmse", "bias",
    ])
    write_csv(output / "execution_metrics.csv", execution_summaries, [
        "model", "target", "target_phase", "run_id", "n", "mae", "rmse", "bias",
    ])
    write_csv(output / "execution_uncertainty.csv", uncertainty, [
        "model", "target", "target_phase", "execution_count",
        "mean_execution_mae", "sd_execution_mae",
        "p10_execution_mae", "p90_execution_mae",
    ])
    write_csv(output / "paired_model_comparison.csv", paired, [
        "sample_id", "run_id", "target", "target_phase",
        "history_absolute_error", "action_absolute_error",
        "action_minus_history_absolute_error",
    ])
    write_csv(output / "recursive_rollout_predictions.csv", rollouts, list(rollouts[0]))
    write_csv(output / "recursive_rollout_metrics.csv", rollout_summaries, [
        "model", "target", "target_phase", "n", "mae", "rmse", "bias",
    ])
    write_csv(output / "recursive_rollout_execution_metrics.csv", rollout_execution_summaries, [
        "model", "target", "target_phase", "run_id", "n", "mae", "rmse", "bias",
    ])
    write_csv(output / "rollout_vs_teacher_forced.csv", rollout_comparison, [
        "model", "target", "target_phase", "teacher_forced_mae",
        "recursive_rollout_mae", "mae_increase_from_feedback",
    ])
    write_csv(output / "observed_pre_post_effects.csv", pre_post_rows, list(pre_post_rows[0]))
    write_csv(output / "observed_pre_post_effect_summary.csv", pre_post_summaries, list(pre_post_summaries[0]))
    with (output / "ridge_model_parameters.json").open("x", encoding="utf-8") as stream:
        json.dump(_json_safe(parameter_payload), stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    write_csv(output / "action_support_matrix.csv", support, list(support[0]))
    write_csv(output / "heldout_support_diagnostics.csv", support_diagnostics, list(support_diagnostics[0]))

    phase_support: dict[str, Any] = {}
    for metric in TARGETS:
        relevant = [row for row in phase_rows if math.isfinite(number(row, metric))]
        phase_support[metric] = {
            "phase_observation_count": len(relevant),
            "execution_count": len({row["run_id"] for row in relevant}),
            "missing_phase_observation_count": len(phase_rows) - len(relevant),
        }
    error_report = error_support(phase_rows)
    simulator_report = (
        {"status": "SKIPPED_BY_REQUEST"}
        if skip_simulator
        else run_simulator_replays(output, command_rows)
    )
    report = {
        "schema": "d1-train-action-dynamics-development-v1",
        "data_scope": {
            "source": "D1",
            "split": "TRAIN only",
            "independent_executions": len({row["run_id"] for row in command_rows}),
            "commands": len(command_rows),
            "phase_rows": len(phase_rows),
            "adjacent_phase_transitions": len(transitions),
            "validation_or_test_used_for_fit": False,
            "sealed_test_opened": False,
            "ppo_used_or_modified": False,
            "live_cluster_or_workload_used": False,
        },
        "boundary_validation": boundary_report,
        "model": {
            "models": list(MODEL_NAMES),
            "ridge_alpha": ALPHA,
            "evaluation": "leave-one-execution-out",
            "inputs": {
                "history_load": [
                    "lagged phase outcomes",
                    "scenario and target service context",
                    "registered future designed_frontend_rps (oracle/exogenous)",
                    "elapsed time from actual trace start",
                ],
                "action_conditioned_additions": [
                    "recorded per-service action vector",
                    "source desired and observed READY replica vectors",
                    "source phase and elapsed time after action",
                ],
                "excluded": [
                    "future target CPU/latency/concurrency/throughput/error outcomes",
                    "future observed READY status",
                    "HTTP/transport error formulas",
                ],
            },
            "oracle_conditioning": (
                "Future registered workload is externally supplied; one-step metrics are "
                "conditional factual prediction, not deployable load forecasting."
            ),
            "counterfactual_validity": "NOT_ESTABLISHED_BY_FACTUAL_LOEO_ACCURACY",
            "saved_fold_model_count": len(parameter_payload["models"]),
            "model_parameter_artifact": "ridge_model_parameters.json",
        },
        "one_step_metrics": summaries,
        "execution_metrics": execution_summaries,
        "execution_mae_uncertainty": uncertainty,
        "observed_pre_post_effects": pre_post_summaries,
        "recursive_rollout_metrics": rollout_summaries,
        "recursive_rollout_execution_metrics": rollout_execution_summaries,
        "recursive_rollout_vs_teacher_forced": rollout_comparison,
        "paired_action_minus_history_mae": paired,
        "heldout_support_diagnostics": {
            "sample_count": len(support_diagnostics),
            "action_key_supported_count": sum(
                row["action_key_seen_in_fit_executions"] for row in support_diagnostics
            ),
            "scenario_action_supported_count": sum(
                row["scenario_action_seen_in_fit_executions"] for row in support_diagnostics
            ),
            "exact_background_vector_supported_count": sum(
                row["exact_background_vector_seen_in_fit"] for row in support_diagnostics
            ),
            "future_workload_in_fit_range_count": sum(
                row["future_workload_within_fit_range"] for row in support_diagnostics
            ),
        },
        "recursive_rollout": {
            "metrics": rollout_summaries,
            "feedback": "recursive predicted outcomes; no future observed performance or READY values",
            "oracle_inputs": [
                "registered future workload trace",
                "recorded action sequence",
                "observed phase boundaries for retrospective evaluation",
            ],
            "deployable_forecast": False,
        },
        "outcome_support": phase_support,
        "error_support": error_report,
        "action_support": support,
        "simulator": simulator_report,
        "inputs_sha256": {
            str(path.relative_to(ROOT)): sha256(path)
            for path in (
                ORDER_PATH, PHASE_PATH, COMMAND_PATH, TWIN_PATH, CONFIG_PATH,
            )
        },
        "historical_development_evidence_used": [],
    }
    report_path = output / "training_report.json"
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(_json_safe(report), stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-label", default="run_001")
    parser.add_argument("--skip-simulator", action="store_true")
    args = parser.parse_args(argv)
    if not args.run_label or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in args.run_label):
        raise ValueError("run label may contain only letters, digits, hyphens, and underscores")
    output = ROOT / "research" / "action_dynamics_candidate_v1" / args.run_label
    report = run(output, skip_simulator=args.skip_simulator)
    print(json.dumps({
        "output": str(output),
        "training_scope": report["data_scope"],
        "boundary_validation": report["boundary_validation"],
        "simulator": report["simulator"],
        "metrics_rows": len(report["one_step_metrics"]),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
