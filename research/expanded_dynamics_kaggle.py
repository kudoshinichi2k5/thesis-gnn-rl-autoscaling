#!/usr/bin/env python3
"""Kaggle-only, grouped-CV development comparison for expanded fixed-step data."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd


CONTROLLED_SERVICES = (
    "frontend",
    "cartservice",
    "currencyservice",
    "productcatalogservice",
    "recommendationservice",
)
ACTION_SERVICES = (
    "frontend",
    "adservice",
    "cartservice",
    "checkoutservice",
    "currencyservice",
    "emailservice",
    "paymentservice",
    "productcatalogservice",
    "recommendationservice",
    "shippingservice",
)
FOLD_COUNT = 5
RIDGE_ALPHA = 10.0
BOOTSTRAP_REPLICATES = 1000
BOOTSTRAP_SEED = 41027
ACTION_ADJACENCY_SEC = 60.0
MIN_PAIRED_LOAD = 1.0


def encode_target(values: Any, transform: str) -> np.ndarray:
    """Encode physical labels without silently repairing invalid observations."""
    array = np.asarray(values, dtype=np.float64)
    if not np.isfinite(array).all():
        raise ValueError("target values must be finite")
    if transform == "log1p":
        if np.any(array < 0):
            raise ValueError("non-negative target contains a negative value")
        return np.log1p(array)
    if transform == "logit":
        if np.any((array < 0) | (array > 1)):
            raise ValueError("bounded target must be in [0, 1]")
        epsilon = 1e-6
        bounded = np.clip(array, epsilon, 1.0 - epsilon)
        return np.log(bounded) - np.log1p(-bounded)
    raise ValueError(f"unknown target transform: {transform}")


def decode_target(values: Any, transform: str) -> np.ndarray:
    """Return unprojected physical predictions so domain violations stay visible."""
    array = np.asarray(values, dtype=np.float64)
    if transform == "log1p":
        with np.errstate(over="ignore", invalid="ignore"):
            return np.expm1(array)
    if transform == "logit":
        output = np.empty_like(array)
        positive = array >= 0
        output[positive] = 1.0 / (1.0 + np.exp(-array[positive]))
        exp_values = np.exp(array[~positive])
        output[~positive] = exp_values / (1.0 + exp_values)
        return output
    raise ValueError(f"unknown target transform: {transform}")


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _event_rows(value: Any) -> list[dict[str, Any]]:
    try:
        result = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return result if isinstance(result, list) else []


def _classify_cohort(
    row: Any,
    window_sec: float,
    execution_action_times: tuple[float, ...] = (),
) -> str:
    begin = float(row.timestamp_epoch)
    end = begin + window_sec
    events = _event_rows(row.action_events_json)
    direct = [
        event for event in events
        if begin <= float(event.get("epoch", float("inf"))) < end
    ]
    if direct:
        if any(int(event.get("changed_service_count") or 0) > 1 for event in direct):
            return "joint_action"
        deltas = [int(event.get("delta_replicas") or 0) for event in direct]
        if any(value > 0 for value in deltas) and any(value < 0 for value in deltas):
            return "mixed_action"
        if any(value > 0 for value in deltas):
            return "upstep"
        if any(value < 0 for value in deltas):
            return "downstep"
        return "direct_no_change"
    if any(abs(timestamp - begin) <= ACTION_ADJACENCY_SEC
           for timestamp in execution_action_times):
        return "action_adjacent"
    return "stable_no_action"


def _add_causal_features(
    source: pd.DataFrame,
    *,
    task: str,
    target_service: str,
    include_action: bool,
) -> tuple[pd.DataFrame, list[str], list[str]]:
    frame = source.copy()
    numeric = (
        [
            "previous_10s_client_starts",
            "previous_10s_client_completions",
            "previous_30s_client_starts",
            "previous_30s_client_completions",
            "previous_30s_client_p95_ms",
            "pre_decision_requests_in_flight",
        ]
        if task == "resource"
        else [
            "previous_30s_client_starts",
            "previous_30s_client_completions",
            "previous_30s_client_p95_ms",
            "pre_decision_requests_in_flight",
        ]
    )
    missing = [name for name in numeric if name not in frame]
    if missing:
        raise ValueError(f"panel lacks causal client features: {missing}")
    base_features = list(numeric)
    starts_column = (
        "previous_10s_client_starts"
        if task == "resource" else "previous_30s_client_starts"
    )
    starts = pd.to_numeric(frame[starts_column], errors="coerce")
    for service in ACTION_SERVICES:
        for field in ("desired", "ready", "pending"):
            name = f"current_{field}_{service}"
            if name not in frame:
                raise ValueError(f"panel lacks complete replica-state feature {name}")
            base_features.append(name)
        ready = pd.to_numeric(frame[f"current_ready_{service}"], errors="coerce")
        frame[f"top_level_operations_per_ready_replica_{service}"] = (
            starts / ready.where(ready > 0)
        )
        base_features.append(f"top_level_operations_per_ready_replica_{service}")

    resource_signals = ("cpu_cores", "cpu_throttle_ratio")
    if task == "resource":
        for signal in resource_signals:
            current = f"current_{signal}_{target_service}"
            if current not in frame:
                raise ValueError(f"panel lacks {current}")
            base_features.append(current)
            for lag in (1, 2):
                lag_name = f"lag{lag}_{signal}_{target_service}"
                frame[lag_name] = frame.groupby("execution_id", sort=False)[
                    current
                ].shift(lag)
                base_features.append(lag_name)
    else:
        for signal in resource_signals:
            current = f"current_{signal}_frontend"
            if current not in frame:
                raise ValueError(f"panel lacks {current}")
            base_features.append(current)
            lag_name = f"lag1_{signal}_frontend"
            frame[lag_name] = frame.groupby("execution_id", sort=False)[
                current
            ].shift(1)
            base_features.append(lag_name)

    action_features: list[str] = []
    if include_action:
        window_sec = (
            float(frame["step_sec"].iloc[0])
            if task == "resource"
            else float(frame["window_sec"].iloc[0])
        )
        for service in ACTION_SERVICES:
            delta_name = f"action_delta_{service}"
            if delta_name not in frame:
                frame[delta_name] = 0.0
            else:
                frame[delta_name] = pd.to_numeric(
                    frame[delta_name], errors="coerce"
                ).fillna(0.0)
        focal_service = target_service if task == "resource" else "frontend"
        other_controlled = [
            service for service in CONTROLLED_SERVICES
            if service != focal_service
        ]
        background_services = [
            service for service in ACTION_SERVICES
            if service not in CONTROLLED_SERVICES
        ]
        frame["focal_action_delta"] = frame[f"action_delta_{focal_service}"]
        frame["other_controlled_action_delta_sum"] = frame[
            [f"action_delta_{service}" for service in other_controlled]
        ].sum(axis=1)
        frame["background_action_delta_sum"] = frame[
            [f"action_delta_{service}" for service in background_services]
        ].sum(axis=1)
        action_count, group_count, joint_count, focal_offsets, first_offsets = (
            [], [], [], [], []
        )
        for row in frame.itertuples(index=False):
            begin = float(row.timestamp_epoch)
            direct = [
                event for event in _event_rows(row.action_events_json)
                if begin <= float(event.get("epoch", float("inf")))
                < begin + window_sec
            ]
            offsets = [float(event["epoch"]) - begin for event in direct]
            action_count.append(len(direct))
            group_count.append(len({
                event.get("action_group_id", event.get("action_index"))
                for event in direct
            }))
            joint_count.append(int(any(
                int(event.get("changed_service_count") or 0) > 1
                for event in direct
            )))
            focal_offsets.append([
                offset for offset, event in zip(offsets, direct)
                if event.get("service") == focal_service
            ])
            first_offsets.append(min(offsets) if offsets else np.nan)
        frame["action_event_count"] = action_count
        frame["action_group_count"] = group_count
        frame["joint_action_indicator"] = joint_count
        frame["focal_action_offset_fraction"] = [
            min(offsets) / window_sec if offsets else np.nan
            for offsets in focal_offsets
        ]
        frame["first_action_offset_fraction"] = np.asarray(first_offsets) / window_sec
        focal_ready = pd.to_numeric(
            frame[f"current_ready_{focal_service}"], errors="coerce"
        )
        focal_pending = pd.to_numeric(
            frame[f"current_pending_{focal_service}"], errors="coerce"
        )
        frame["focal_action_load_interaction"] = (
            frame["focal_action_delta"]
            * np.log1p(starts.clip(lower=0))
            / focal_ready.clip(lower=1)
        )
        frame["focal_action_pending_interaction"] = (
            frame["focal_action_delta"] * focal_pending
        )
        frame["other_action_load_interaction"] = (
            (frame["other_controlled_action_delta_sum"]
             + frame["background_action_delta_sum"])
            * np.log1p(starts.clip(lower=0))
            / focal_ready.clip(lower=1)
        )
        action_features = [
            "focal_action_delta",
            "other_controlled_action_delta_sum",
            "background_action_delta_sum",
            "action_event_count",
            "action_group_count",
            "joint_action_indicator",
            "focal_action_offset_fraction",
            "first_action_offset_fraction",
            "focal_action_load_interaction",
            "focal_action_pending_interaction",
            "other_action_load_interaction",
        ]
    action_times: dict[str, set[float]] = {}
    for row in frame.itertuples(index=False):
        for event in _event_rows(row.action_events_json):
            if _finite(event.get("epoch")):
                action_times.setdefault(str(row.execution_id), set()).add(
                    float(event["epoch"])
                )
    frame["evaluation_cohort"] = [
        _classify_cohort(
            row,
            float(row.step_sec if task == "resource" else row.window_sec),
            tuple(action_times.get(str(row.execution_id), ())),
        )
        for row in frame.itertuples(index=False)
    ]
    return frame, base_features, action_features


def _grouped_folds(frame: pd.DataFrame, fold_count: int = FOLD_COUNT) -> dict[str, int]:
    from sklearn.model_selection import GroupKFold

    identity = frame[["execution_id", "workload_trace_group"]].drop_duplicates()
    if identity["execution_id"].duplicated().any():
        raise ValueError("an execution maps to multiple workload trace groups")
    groups = sorted(identity["workload_trace_group"].unique())
    if len(groups) < fold_count:
        raise ValueError(
            f"only {len(groups)} eligible trace groups; {fold_count} grouped folds required"
        )
    executions = identity["execution_id"].to_numpy()
    trace_groups = identity["workload_trace_group"].to_numpy()
    fold_by_execution: dict[str, int] = {}
    splitter = GroupKFold(n_splits=fold_count)
    for fold, (_, test_index) in enumerate(
        splitter.split(np.zeros(len(executions)), groups=trace_groups)
    ):
        for execution in executions[test_index]:
            fold_by_execution[str(execution)] = fold
    return fold_by_execution


def _ridge_pipeline():
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        Ridge(alpha=RIDGE_ALPHA),
    )


def _action_state_key(row: Any) -> tuple[int, ...] | None:
    values = []
    for service in ACTION_SERVICES:
        for prefix in ("current_desired_", "current_ready_"):
            value = getattr(row, prefix + service, None)
            if not _finite(value):
                return None
            values.append(int(round(float(value))))
    for service in ACTION_SERVICES:
        value = getattr(row, f"action_delta_{service}", 0)
        if not _finite(value):
            value = 0
        values.append(int(round(float(value))))
    return tuple(values)


def _local_lookup(
    train: pd.DataFrame,
    test: pd.DataFrame,
    train_encoded_targets: np.ndarray,
    transform: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Exact state/action lookup with interpolation only inside observed support."""
    train_keys = [_action_state_key(row) for row in train.itertuples(index=False)]
    test_keys = [_action_state_key(row) for row in test.itertuples(index=False)]
    load_column = (
        "previous_10s_client_starts"
        if "previous_10s_client_starts" in train
        else "previous_30s_client_starts"
    )
    train_load = pd.to_numeric(train[load_column], errors="coerce").to_numpy(dtype=float)
    test_load = pd.to_numeric(test[load_column], errors="coerce").to_numpy(dtype=float)
    train_persist = pd.to_numeric(
        train["persistence_value"], errors="coerce"
    ).to_numpy(dtype=float)
    test_persist = pd.to_numeric(
        test["persistence_value"], errors="coerce"
    ).to_numpy(dtype=float)
    finite_train = np.isfinite(train_load) & np.isfinite(train_persist)
    if not finite_train.any():
        return (
            np.full(len(test), np.nan),
            np.zeros(len(test), dtype=int),
            np.full(len(test), np.nan),
        )
    train_load = train_load[finite_train]
    train_persist = train_persist[finite_train]
    train_keys = [key for key, keep in zip(train_keys, finite_train) if keep]
    train_encoded_targets = train_encoded_targets[finite_train]
    scale = np.asarray([
        max(float(np.std(train_load)), 1.0),
        max(float(np.std(train_persist)), 1e-6),
    ])
    predictions = np.full(len(test), np.nan, dtype=float)
    support_counts = np.zeros(len(test), dtype=int)
    nearest_distances = np.full(len(test), np.nan, dtype=float)
    for index, key in enumerate(test_keys):
        if key is None or not _finite(test_load[index]) or not _finite(test_persist[index]):
            continue
        matches = [
            position for position, candidate_key in enumerate(train_keys)
            if candidate_key == key
        ]
        if not matches:
            continue
        coordinates = np.column_stack((train_load[matches], train_persist[matches]))
        point = np.asarray([test_load[index], test_persist[index]])
        distances = np.sqrt(np.square((coordinates - point) / scale).sum(axis=1))
        order = np.argsort(distances)[:5]
        selected = np.asarray(matches)[order]
        selected_distances = distances[order]
        weights = 1.0 / np.maximum(selected_distances, 0.05)
        predictions[index] = float(
            np.average(train_encoded_targets[selected], weights=weights)
        )
        support_counts[index] = len(selected)
        nearest_distances[index] = float(selected_distances[0])
    return decode_target(predictions, transform), support_counts, nearest_distances


def _valid_target_rows(
    frame: pd.DataFrame,
    target_column: str,
    persistence_column: str,
    transform: str,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    target = pd.to_numeric(frame[target_column], errors="coerce")
    persistence = pd.to_numeric(frame[persistence_column], errors="coerce")
    valid = np.isfinite(target) & np.isfinite(persistence)
    valid &= target.ge(0) & persistence.ge(0) if transform == "log1p" else True
    valid &= target.between(0, 1) & persistence.between(0, 1) if transform == "logit" else True
    eligible = frame.loc[valid].copy().reset_index(drop=True)
    target_values = target.loc[valid].to_numpy(dtype=float)
    persistence_values = persistence.loc[valid].to_numpy(dtype=float)
    return eligible, encode_target(target_values, transform), encode_target(
        persistence_values, transform
    )


def _project(values: np.ndarray, transform: str) -> np.ndarray:
    if transform == "logit":
        return np.clip(values, 0.0, 1.0)
    return np.maximum(values, 0.0)


def _score_predictions(predictions: pd.DataFrame) -> list[dict[str, Any]]:
    result = []
    for (model, target, cohort), selected in predictions.groupby(
        ["model", "target_id", "evaluation_cohort"], dropna=False, sort=True
    ):
        truth = pd.to_numeric(selected["actual"], errors="coerce").to_numpy(float)
        raw = pd.to_numeric(selected["raw_prediction"], errors="coerce").to_numpy(float)
        finite = np.isfinite(truth) & np.isfinite(raw)
        truth, raw = truth[finite], raw[finite]
        physical = _project(raw, str(selected["transform"].iloc[0]))
        error = raw - truth
        physical_error = physical - truth
        result.append({
            "model": model,
            "target_id": target,
            "evaluation_cohort": cohort,
            "n_scored": int(len(error)),
            "raw_mae": float(np.mean(np.abs(error))) if len(error) else None,
            "raw_rmse": float(np.sqrt(np.mean(np.square(error)))) if len(error) else None,
            "raw_bias": float(np.mean(error)) if len(error) else None,
            "physical_projection_mae": (
                float(np.mean(np.abs(physical_error))) if len(error) else None
            ),
            "raw_out_of_domain_count": int(np.count_nonzero(raw != physical)),
        })
    return result


def _comparison_uncertainty(
    predictions: pd.DataFrame,
    seed_offset: int,
) -> list[dict[str, Any]]:
    rows = []
    rng = np.random.default_rng(BOOTSTRAP_SEED + seed_offset)
    selected = predictions[predictions["model"].isin(("load_history", "action_response"))]
    for (target_id, cohort), group in selected.groupby(
        ["target_id", "evaluation_cohort"], sort=True
    ):
        pivot = group.pivot_table(
            index=["sample_id", "workload_trace_group", "actual"],
            columns="model",
            values="raw_prediction",
            aggfunc="first",
        ).dropna(subset=["load_history", "action_response"])
        if pivot.empty:
            rows.append({
                "target_id": target_id,
                "evaluation_cohort": cohort,
                "paired_sample_count": 0,
                "trace_group_count": 0,
                "mean_load_minus_action_absolute_error": None,
                "cluster_bootstrap_95pct_low": None,
                "cluster_bootstrap_95pct_high": None,
                "bootstrap_replicates": 0,
            })
            continue
        actual = pivot.index.get_level_values("actual").to_numpy(dtype=float)
        absolute_load = np.abs(pivot["load_history"].to_numpy() - actual)
        absolute_action = np.abs(pivot["action_response"].to_numpy() - actual)
        difference = absolute_load - absolute_action
        group_ids = pivot.index.get_level_values("workload_trace_group").to_numpy()
        unique_groups = np.unique(group_ids)
        group_means = {
            group_id: float(np.mean(difference[group_ids == group_id]))
            for group_id in unique_groups
        }
        bootstrap = np.empty(BOOTSTRAP_REPLICATES, dtype=float)
        for replicate in range(BOOTSTRAP_REPLICATES):
            sampled = rng.choice(unique_groups, size=len(unique_groups), replace=True)
            bootstrap[replicate] = np.mean([group_means[item] for item in sampled])
        rows.append({
            "target_id": target_id,
            "evaluation_cohort": cohort,
            "paired_sample_count": int(len(pivot)),
            "trace_group_count": int(len(unique_groups)),
            "mean_load_minus_action_absolute_error": float(
                np.mean(list(group_means.values()))
            ),
            "cluster_bootstrap_95pct_low": float(np.quantile(bootstrap, 0.025)),
            "cluster_bootstrap_95pct_high": float(np.quantile(bootstrap, 0.975)),
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "uncertainty_unit": "workload_trace_group; descriptive, not policy-level inference",
        })
    return rows


def _matched_effect_signs(
    frame: pd.DataFrame,
    prediction_rows: list[dict[str, Any]],
    target_id: str,
    target_service: str,
    task: str,
) -> list[dict[str, Any]]:
    by_id = {
        row["sample_id"]: row
        for row in prediction_rows
        if row["model"] == "action_response"
    }
    candidates = []
    controls = []
    for index, row in frame.iterrows():
        if index not in by_id:
            continue
        events = _event_rows(row["action_events_json"])
        window_sec = float(row.get("step_sec", row.get("window_sec")))
        direct = [
            event for event in events
            if float(row["timestamp_epoch"])
            <= float(event.get("epoch", float("inf")))
            < float(row["timestamp_epoch"]) + window_sec
        ]
        if (
            len(direct) == 1
            and bool(direct[0].get("isolated_single_service_action"))
            and int(direct[0].get("changed_service_count") or 0) == 1
            and abs(int(direct[0].get("delta_replicas") or 0)) == 1
            and (task != "resource" or direct[0].get("service") == target_service)
        ):
            candidates.append((index, row, direct[0]))
        elif row["evaluation_cohort"] == "stable_no_action":
            controls.append((index, row))

    output = []
    used_control_ids: set[str] = set()
    for index, action_row, event in candidates:
        action_prediction = by_id[index]
        if not _finite(action_prediction.get("conditional_action_effect_raw")):
            continue
        state = tuple(
            action_row.get(f"current_{field}_{service}")
            for service in ACTION_SERVICES
            for field in ("desired", "ready")
        )
        matches = []
        for control_index, control in controls:
            if (
                control_index in used_control_ids
                or
                control["execution_id"] == action_row["execution_id"]
                or control["workload_trace_group"] != action_row["workload_trace_group"]
                or control["fold_id"] != action_row["fold_id"]
                or control["scenario"] != action_row["scenario"]
                or control["load_multiplier"] != action_row["load_multiplier"]
                or abs(float(control["elapsed_sec"]) - float(action_row["elapsed_sec"])) > 30
            ):
                continue
            control_state = tuple(
                control.get(f"current_{field}_{service}")
                for service in ACTION_SERVICES
                for field in ("desired", "ready")
            )
            if control_state != state:
                continue
            load_column = (
                "previous_10s_client_starts"
                if "previous_10s_client_starts" in action_row
                else "previous_30s_client_starts"
            )
            action_load = action_row.get(load_column)
            control_load = control.get(load_column)
            if not _finite(action_load) or not _finite(control_load):
                continue
            if abs(float(action_load) - float(control_load)) > max(
                MIN_PAIRED_LOAD, 0.1 * max(float(action_load), float(control_load), 1.0)
            ):
                continue
            control_prediction = by_id.get(control_index)
            if control_prediction is None:
                continue
            matches.append((
                abs(float(action_row["elapsed_sec"]) - float(control["elapsed_sec"]))
                + abs(float(action_load) - float(control_load)),
                control_index,
                control,
                control_prediction,
            ))
        if not matches:
            continue
        _, control_index, control, control_prediction = min(matches, key=lambda x: x[0])
        used_control_ids.add(control_index)
        actual_difference = (
            float(action_prediction["actual"])
            - float(action_row["persistence_value"])
            - float(control_prediction["actual"])
            + float(control["persistence_value"])
        )
        predicted_effect = float(action_prediction["conditional_action_effect_raw"])
        output.append({
            "target_id": target_id,
            "action_execution_id": action_row["execution_id"],
            "control_execution_id": control["execution_id"],
            "workload_trace_group": action_row["workload_trace_group"],
            "fold_id": action_row["fold_id"],
            "action_group_id": event.get("action_group_id"),
            "service": event.get("service"),
            "delta_replicas": event.get("delta_replicas"),
            "action_elapsed_sec": float(event["epoch"]) - float(action_row["timestamp_epoch"]),
            "action_response_difference_in_differences": actual_difference,
            "predicted_conditional_action_response": predicted_effect,
            "effect_sign_match": (
                int(np.sign(actual_difference)) == int(np.sign(predicted_effect))
                if actual_difference != 0 and predicted_effect != 0 else None
            ),
            "interpretation": (
                "matched factual directional concordance; not a randomized or causal effect"
            ),
        })
    return output


def _target_specs() -> list[dict[str, str]]:
    specs = []
    for service in CONTROLLED_SERVICES:
        specs.extend((
            {
                "task": "resource",
                "service": service,
                "target": "cpu_cores",
                "target_column": f"next_cpu_cores_{service}",
                "persistence_column": f"current_cpu_cores_{service}",
                "transform": "log1p",
                "unit": "cores",
            },
            {
                "task": "resource",
                "service": service,
                "target": "cpu_throttle_ratio",
                "target_column": f"next_cpu_throttle_ratio_{service}",
                "persistence_column": f"current_cpu_throttle_ratio_{service}",
                "transform": "logit",
                "unit": "ratio_0_to_1",
            },
        ))
    specs.append({
        "task": "client",
        "service": "frontend",
        "target": "client_completion_cohort_p95_ms",
        "target_column": "client_completion_cohort_p95_ms",
        "persistence_column": "previous_30s_client_p95_ms",
        "transform": "log1p",
        "unit": "ms",
    })
    return specs


def _write_d2_reference(addon_root: Path, output_root: Path) -> dict[str, Any]:
    reference_root = addon_root / "d2_pilot_development"
    audit = pd.read_csv(reference_root / "run_audit.csv")
    actions = pd.read_csv(reference_root / "action_events.csv")
    windows = pd.read_csv(reference_root / "pilot_windows_enriched.csv")
    aligned = pd.read_csv(reference_root / "event_aligned_windows.csv")
    readiness_summary = pd.read_csv(
        reference_root / "pilot_AB_ready_summary_DEVELOPMENT.csv"
    )
    readiness_replay = pd.read_csv(
        reference_root / "pilot_AB_ready_replay_DEVELOPMENT.csv"
    )
    if (
        audit["run_id"].nunique() != 6
        or len(actions) != 12
        or int(pd.to_numeric(actions["delta"]).ne(0).sum()) != 8
        or len(windows) != 252
        or int(windows["stable"].astype(str).str.lower().eq("true").sum()) != 156
        or len(aligned) != 108
        or len(readiness_replay) != 256
    ):
        raise ValueError("D2 reference population failed its source-schema inventory checks")

    aligned.to_csv(output_root / "d2_event_aligned_windows.csv", index=False)
    readiness_summary.to_csv(
        output_root / "d2_readiness_interval_summary.csv", index=False
    )
    readiness_replay.to_csv(
        output_root / "d2_readiness_interval_replay.csv", index=False
    )
    return {
        "role": "đối chiếu phát triển ghép cặp riêng; không gộp với D1 và không dùng làm xác nhận",
        "runs": int(audit["run_id"].nunique()),
        "action_boundaries": int(len(actions)),
        "actual_scale_commands": int(pd.to_numeric(actions["delta"]).ne(0).sum()),
        "client_completion_windows_30s": int(len(windows)),
        "stable_windows": int(
            windows["stable"].astype(str).str.lower().eq("true").sum()
        ),
        "failed_requests": int(pd.to_numeric(audit["failed_requests"]).sum()),
        "event_aligned_windows": int(len(aligned)),
        "readiness_interval_replay_rows": int(len(readiness_replay)),
        "readiness_summary": readiness_summary.to_dict(orient="records"),
        "readiness_replay_grouped": [
            {
                "mode": str(mode),
                "service": str(service),
                "replay_rows": int(len(group)),
                "mean_distance_to_observed_interval_sec": float(
                    pd.to_numeric(group["distance_to_real_interval_sec"]).mean()
                ),
            }
            for (mode, service), group in readiness_replay.groupby(
                ["mode", "service"], sort=True
            )
        ],
        "limits": [
            "Pilot dùng protocol ba pha riêng và điều kiện chọn cửa sổ khác D1.",
            "Nhãn client p95 theo cohort completion nhưng không gộp cửa sổ thô hay dùng fit mô hình D1.",
            "Readiness replay pilot_upper là kịch bản độ nhạy, không phải rollout tự chủ đã đo.",
            "Sáu execution phát triển này không phải xác nhận độc lập.",
        ],
    }


def run_experiment(panel_root: str | Path, output_root: str | Path) -> dict[str, Any]:
    """Fit the predeclared development models only inside an explicit Kaggle run."""
    if os.environ.get("THESIS_KAGGLE_EXECUTION") != "1":
        raise RuntimeError(
            "model fitting is Kaggle-only; set the runtime marker from the verified notebook"
        )
    if not Path("/kaggle/working").is_dir():
        raise RuntimeError("expected the Kaggle /kaggle/working runtime")
    panel_root, output_root = Path(panel_root), Path(output_root)
    if output_root.exists():
        raise FileExistsError(f"refusing to overwrite Kaggle output: {output_root}")
    manifest_path = panel_root / "expanded_panel_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("schema") != "expanded-fixed-step-development-v1"
        or manifest.get("data_policy", {}).get("validation_is_independent_confirmation") is not False
        or manifest.get("protocol", {}).get("sealed_TEST_opened") is not False
    ):
        raise ValueError("expanded panel protocol identity is not eligible for fitting")

    state = pd.read_csv(panel_root / "expanded_state_action_10s.csv")
    client = pd.read_csv(panel_root / "expanded_client_performance_30s.csv")
    for frame in (state, client):
        if "fit_population" not in frame or "workload_trace_group" not in frame:
            raise ValueError("expanded panels lack fit-population or trace-group identity")
        frame["fit_population"] = frame["fit_population"].astype(str).str.lower().eq("true")
    state = state[state["fit_population"]].reset_index(drop=True)
    client = client[client["fit_population"]].reset_index(drop=True)
    if state["execution_id"].nunique() != 19 or client["execution_id"].nunique() != 19:
        raise ValueError("primary fitting population must contain 19 D1 TRAIN+VALIDATION runs")

    fold_by_execution = _grouped_folds(
        state[["execution_id", "workload_trace_group"]].drop_duplicates()
    )
    output_root.mkdir(parents=True)
    (output_root / "model_artifacts").mkdir()
    d2_reference_report = _write_d2_reference(panel_root.parent, output_root)
    (output_root / "d2_development_reference.json").write_text(
        json.dumps(d2_reference_report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    log_path = output_root / "execution.log"

    def log_event(event: str, **details: Any) -> None:
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "event": event,
                **details,
            }, sort_keys=True) + "\n")

    log_event(
        "started",
        primary_executions=19,
        trace_group_count=int(state["workload_trace_group"].nunique()),
        fold_count=FOLD_COUNT,
        ppo_training=False,
        sealed_TEST_opened=False,
    )
    all_predictions: list[dict[str, Any]] = []
    all_metrics: list[dict[str, Any]] = []
    all_uncertainty: list[dict[str, Any]] = []
    all_matched_effects: list[dict[str, Any]] = []
    all_coefficients: list[dict[str, Any]] = []
    final_model_metadata = []
    eligible_counts = []
    for spec_index, spec in enumerate(_target_specs()):
        source = state if spec["task"] == "resource" else client
        featured, base_features, action_features = _add_causal_features(
            source,
            task=spec["task"],
            target_service=spec["service"],
            include_action=True,
        )
        featured["persistence_value"] = pd.to_numeric(
            featured[spec["persistence_column"]], errors="coerce"
        )
        featured["actual_value"] = pd.to_numeric(
            featured[spec["target_column"]], errors="coerce"
        )
        target_values = featured["actual_value"].to_numpy(dtype=float)
        persistence_values = featured["persistence_value"].to_numpy(dtype=float)
        finite_targets = np.isfinite(target_values)
        finite_persistence = np.isfinite(persistence_values)
        finite_pairs = finite_targets & finite_persistence
        if spec["transform"] == "log1p":
            invalid_domain = finite_pairs & (
                (target_values < 0) | (persistence_values < 0)
            )
        else:
            invalid_domain = finite_pairs & (
                (target_values < 0) | (target_values > 1)
                | (persistence_values < 0) | (persistence_values > 1)
            )
        eligible, encoded_target, encoded_persistence = _valid_target_rows(
            featured,
            "actual_value",
            "persistence_value",
            spec["transform"],
        )
        if eligible.empty:
            eligible_counts.append({
                "target_id": spec["target"],
                "service": spec["service"],
                "eligible_rows": 0,
                "reason": "no common target+persistence observations",
            })
            log_event("target_skipped", target_id=spec["target"], reason="no eligible rows")
            continue
        eligible["sample_id"] = [
            f"{row.execution_id}|{row.timestamp_epoch}"
            for row in eligible.itertuples(index=False)
        ]
        if eligible["sample_id"].duplicated().any():
            raise ValueError(f"duplicate sample identity for {spec['target']}")
        eligible["fold_id"] = eligible["execution_id"].astype(str).map(fold_by_execution)
        if eligible["fold_id"].isna().any():
            raise ValueError("eligible execution has no trace-group fold assignment")
        eligible["target_id"] = spec["target"]
        eligible["transform"] = spec["transform"]
        eligible["target_unit"] = spec["unit"]
        eligible["fit_target_encoded"] = encoded_target
        eligible["persistence_encoded"] = encoded_persistence
        eligible_counts.append({
            "target_id": spec["target"],
            "service": spec["service"],
            "eligible_rows": int(len(eligible)),
            "execution_count": int(eligible["execution_id"].nunique()),
            "workload_trace_group_count": int(
                eligible["workload_trace_group"].nunique()
            ),
            "rows_missing_target_measurement": int(
                np.count_nonzero(~finite_targets)
            ),
            "rows_missing_persistence_measurement": int(
                np.count_nonzero(~finite_persistence)
            ),
            "excluded_rows_missing_target_or_persistence": int(
                np.count_nonzero(~finite_pairs)
            ),
            "excluded_finite_pairs_outside_physical_domain": int(
                np.count_nonzero(invalid_domain)
            ),
        })
        if eligible["workload_trace_group"].nunique() < FOLD_COUNT:
            eligible_counts[-1]["status"] = "excluded_from_fit_insufficient_fold_groups"
            log_event(
                "target_skipped",
                target_id=spec["target"],
                reason="insufficient workload trace groups for grouped CV",
                trace_group_count=int(eligible["workload_trace_group"].nunique()),
            )
            continue
        log_event(
            "target_started",
            target_id=spec["target"],
            eligible_rows=int(len(eligible)),
            trace_group_count=int(eligible["workload_trace_group"].nunique()),
        )
        target_predictions: list[dict[str, Any]] = []
        for fold in sorted(int(value) for value in eligible["fold_id"].unique()):
            train = eligible[eligible["fold_id"] != fold].reset_index(drop=True)
            test = eligible[eligible["fold_id"] == fold].reset_index(drop=True)
            if train["workload_trace_group"].nunique() < 2:
                raise ValueError(f"fold {fold} has insufficient independent training groups")
            base_model = _ridge_pipeline()
            action_model = _ridge_pipeline()
            base_model.fit(
                train[base_features], train["fit_target_encoded"].to_numpy(float)
            )
            action_residual = (
                train["fit_target_encoded"].to_numpy(float)
                - train["persistence_encoded"].to_numpy(float)
            )
            action_model.fit(
                train[base_features + action_features], action_residual
            )
            encoded_load = base_model.predict(test[base_features])
            encoded_action_residual = action_model.predict(
                test[base_features + action_features]
            )
            encoded_action = (
                test["persistence_encoded"].to_numpy(float)
                + encoded_action_residual
            )
            no_action = test[base_features + action_features].copy()
            for name in action_features:
                no_action[name] = 0.0
            encoded_no_action = (
                test["persistence_encoded"].to_numpy(float)
                + action_model.predict(no_action)
            )
            raw_predictions = {
                "persistence": test["persistence_value"].to_numpy(float),
                "load_history": decode_target(encoded_load, spec["transform"]),
                "action_response": decode_target(encoded_action, spec["transform"]),
            }
            encoded_lookup = test["fit_target_encoded"].to_numpy(float)
            lookup_raw, lookup_count, lookup_distance = _local_lookup(
                train, test, train["fit_target_encoded"].to_numpy(float),
                spec["transform"],
            )
            raw_predictions["local_interpolation"] = lookup_raw
            conditional_effect = (
                decode_target(encoded_action, spec["transform"])
                - decode_target(encoded_no_action, spec["transform"])
            )
            for index, row in test.iterrows():
                for model_name, values in raw_predictions.items():
                    prediction = float(values[index]) if _finite(values[index]) else None
                    record = {
                        "sample_id": row["sample_id"],
                        "target_id": spec["target"],
                        "service": spec["service"],
                        "model": model_name,
                        "fold_id": fold,
                        "execution_id": row["execution_id"],
                        "workload_trace_group": row["workload_trace_group"],
                        "scenario": row["scenario"],
                        "elapsed_sec": row["elapsed_sec"],
                        "evaluation_cohort": row["evaluation_cohort"],
                        "actual": float(row["actual_value"]),
                        "persistence_value": float(row["persistence_value"]),
                        "raw_prediction": prediction,
                        "transform": spec["transform"],
                        "target_unit": spec["unit"],
                        "lookup_supported": (
                            bool(lookup_count[index])
                            if model_name == "local_interpolation" else None
                        ),
                        "lookup_support_count": (
                            int(lookup_count[index])
                            if model_name == "local_interpolation" else None
                        ),
                        "lookup_nearest_distance": (
                            float(lookup_distance[index])
                            if model_name == "local_interpolation"
                            and _finite(lookup_distance[index]) else None
                        ),
                        "conditional_action_effect_raw": (
                            float(conditional_effect[index])
                            if model_name == "action_response" and _finite(conditional_effect[index])
                            else None
                        ),
                        "sealed_TEST_opened": False,
                    }
                    all_predictions.append(record)
                    target_predictions.append(record)
            for model_name, estimator in (
                ("load_history", base_model),
                ("action_response", action_model),
            ):
                coefficients = estimator[-1].coef_
                feature_names = base_features if model_name == "load_history" else base_features + action_features
                # The imputer adds indicator columns; preserve only the original feature names
                # plus explicit indicator labels so coefficient rows remain auditable.
                transformed_names = estimator[0].get_feature_names_out(feature_names)
                for feature_name, coefficient in zip(transformed_names, coefficients):
                    all_coefficients.append({
                        "target_id": spec["target"],
                        "service": spec["service"],
                        "fold_id": fold,
                        "model": model_name,
                        "feature": feature_name,
                        "standardized_transformed_scale_coefficient": float(coefficient),
                        "causal_interpretation": False,
                    })

        per_target_predictions = pd.DataFrame(target_predictions)
        all_metrics.extend(_score_predictions(per_target_predictions))
        all_uncertainty.extend(
            _comparison_uncertainty(per_target_predictions, spec_index)
        )
        action_rows = eligible.copy()
        action_rows["fold_id"] = action_rows["fold_id"].astype(int)
        action_rows = action_rows.set_index("sample_id", drop=False)
        # Index preservation aligns the held-out factual rows with their model outputs.
        prediction_for_match = [
            row for row in target_predictions
            if row["model"] == "action_response"
        ]
        all_matched_effects.extend(
            _matched_effect_signs(
                action_rows,
                prediction_for_match,
                spec["target"],
                spec["service"],
                spec["task"],
            )
        )

        final_base = _ridge_pipeline()
        final_action = _ridge_pipeline()
        final_base.fit(
            eligible[base_features], eligible["fit_target_encoded"].to_numpy(float)
        )
        final_action.fit(
            eligible[base_features + action_features],
            eligible["fit_target_encoded"].to_numpy(float)
            - eligible["persistence_encoded"].to_numpy(float),
        )
        artifact_name = f"{spec['task']}_{spec['service']}_{spec['target']}.joblib"
        joblib.dump({
            "schema": "expanded-action-response-development-model-v1",
            "target_spec": spec,
            "base_features": base_features,
            "action_features": action_features,
            "transform": spec["transform"],
            "ridge_alpha": RIDGE_ALPHA,
            "fit_execution_ids": sorted(eligible["execution_id"].unique()),
            "fit_trace_groups": sorted(eligible["workload_trace_group"].unique()),
            "models": {
                "load_history": final_base,
                "action_response_residual": final_action,
            },
            "use_limitations": (
                "development candidate only; no causal identification or autonomous rollout authorization"
            ),
        }, output_root / "model_artifacts" / artifact_name, compress=3)
        final_model_metadata.append({
            "target_id": spec["target"],
            "service": spec["service"],
            "model_artifact": f"model_artifacts/{artifact_name}",
            "eligible_rows": int(len(eligible)),
            "execution_count": int(eligible["execution_id"].nunique()),
            "workload_trace_group_count": int(
                eligible["workload_trace_group"].nunique()
            ),
        })
        log_event(
            "target_completed",
            target_id=spec["target"],
            out_of_fold_samples=int(len(target_predictions) // 4),
            final_model_artifact=artifact_name,
        )

    predictions_frame = pd.DataFrame(all_predictions)
    if predictions_frame.empty:
        raise ValueError("no eligible outcome rows were available for evaluation")
    for target_id, selected in predictions_frame.groupby("target_id"):
        common_sample_sets = [
            set(selected.loc[selected["model"] == model, "sample_id"])
            for model in ("persistence", "load_history", "action_response")
        ]
        if not common_sample_sets[0] or any(
            sample_ids != common_sample_sets[0]
            for sample_ids in common_sample_sets[1:]
        ):
            raise ValueError(
                f"primary model comparisons do not share one eligible population: {target_id}"
            )
    predictions_frame.to_csv(output_root / "out_of_fold_predictions.csv", index=False)
    pd.DataFrame(all_metrics).to_csv(output_root / "metrics_by_model_cohort.csv", index=False)
    pd.DataFrame(all_uncertainty).to_csv(
        output_root / "action_vs_load_uncertainty.csv", index=False
    )
    pd.DataFrame(all_matched_effects).to_csv(
        output_root / "matched_effect_signs.csv", index=False
    )
    pd.DataFrame(all_coefficients).to_csv(
        output_root / "fold_model_coefficients.csv", index=False
    )
    pd.DataFrame(eligible_counts).to_csv(
        output_root / "eligible_population.csv", index=False
    )
    fold_rows = [{
        "execution_id": execution,
        "workload_trace_group": group,
        "fold_id": fold,
    } for execution, group in (
        state[["execution_id", "workload_trace_group"]].drop_duplicates().itertuples(
            index=False, name=None
        )
    ) for fold in (fold_by_execution[str(execution)],)]
    pd.DataFrame(fold_rows).to_csv(output_root / "fold_assignments.csv", index=False)

    support = pd.read_csv(panel_root / "expanded_action_support.csv")
    support.to_csv(output_root / "action_support_by_service.csv", index=False)
    control_summary = pd.read_csv(panel_root / "execution_summary.csv")
    control_summary = control_summary[control_summary["split"] == "control"]
    control_summary.to_csv(output_root / "control_reference_only.csv", index=False)
    run_report = {
        "schema": "expanded-dynamics-kaggle-results-v1",
        "status": "COMPLETED",
        "source_panel_schema": manifest["schema"],
        "primary_fit_population": "D1 TRAIN study + D1 VALIDATION lịch sử",
        "primary_execution_count": 19,
        "primary_trace_group_count": int(
            state["workload_trace_group"].nunique()
        ),
        "fold_count": FOLD_COUNT,
        "fold_grouping": "nhóm workload trace SHA-256 chính xác; các execution dùng chung trace luôn cùng fold",
        "independent_unit": "nhóm workload trace cho chia fold/ước lượng bất định; execution chỉ dùng để đếm số lần chạy",
        "model_comparison": [
            "persistence",
            "load_history: Ridge trên các đặc trưng tải/trạng thái/lịch sử nhân quả dùng chung",
            "action_response: Ridge gọn dự báo phần dư phản hồi trên persistence đã biến đổi; dùng tổng hợp action focal/các service điều khiển khác/background, thời điểm lệnh, số thao tác client cấp cao trên READY và tương tác pending",
            "local_interpolation: điều kiện hỗ trợ là chính xác trạng thái replica/action; láng giềng gần nhất theo load/persistence; dự đoán ngoài hỗ trợ để trống",
        ],
        "target_transforms": {
            "cpu_cores": "log1p; giữ dự đoán nghịch đảo thô và báo riêng phép chiếu không âm",
            "client_p95_ms": "log1p; giữ dự đoán nghịch đảo thô và báo riêng phép chiếu không âm",
            "cpu_throttle_ratio": "logit trên [0,1], chỉ dùng epsilon ở biên nhãn; giữ dự đoán tỷ lệ thô",
        },
        "measurement_semantics": {
            "client_arrivals": "lượt bắt đầu operation/session HTTP cấp cao; không phải throughput từng service",
            "load_per_ready_features": (
                "operation client cấp cao chia cho số replica READY quan sát được; "
                "proxy áp lực tải thô, tuyệt đối không gọi là throughput từng service"
            ),
            "client_p95": "chỉ p95 client theo cohort completion 30 giây; giữ ngưỡng và giá trị thiếu theo panel nguồn",
            "resource_targets": "CPU/throttling đo tại mốc tiếp theo 10 giây",
            "next_state_or_future_design_features_used": False,
            "historical_validation_is_independent_confirmation": False,
            "control_in_fit": False,
            "test_opened": False,
        },
        "feature_timing": {
            "pre_decision_state_features": (
                "Chỉ gồm đo lường client ở cửa sổ trước, inventory/tài nguyên tại timestamp "
                "quan sát và các độ trễ trong cùng execution."
            ),
            "action_exposure_features": (
                "Delta, số lệnh, cờ joint-action và độ lệch timestamp được ghi nhận thực tế "
                "từ action_events trong khoảng đo tiếp theo."
            ),
            "action_features_available_before_policy_decision": False,
            "action_response_model_use": (
                "Phân tích phản hồi thực tế một bước có điều kiện theo can thiệp đã xảy ra; "
                "chưa phải mô hình đầu vào action có thể triển khai cho PPO."
            ),
            "deployment_requirement": (
                "Adapter PPO phải thay bằng action được yêu cầu và mô hình thời điểm lệnh/lifecycle "
                "được xác thực tường minh; không được âm thầm thay đặc trưng."
            ),
        },
        "action_effect_sign": {
            "matched_rows": len(all_matched_effects),
            "sign_agreement_count": sum(
                row["effect_sign_match"] is True for row in all_matched_effects
            ),
            "sign_scored_rows": sum(
                row["effect_sign_match"] is not None for row in all_matched_effects
            ),
            "interpretation": (
                "đồng thuận hướng từ difference-in-differences thực tế được ghép chính xác theo trace/config/load; "
                "chỉ mô tả, không ngẫu nhiên hóa và không nhận dạng nhân quả"
            ),
        },
        "uncertainty": (
            "1000 lần cluster-bootstrap theo nhóm workload trace cho chênh lệch MAE load-vs-action; "
            "mô tả, không suy luận hiệu quả chính sách"
        ),
        "physical_domain": {
            "raw_predictions_preserved": True,
            "physical_projection_reported_separately": True,
            "CPU_and_p95_projected_nonnegative_for_physical_metric_only": True,
            "throttling_ratio_link_bounded": True,
        },
        "rollout_diagnostics": {
            "factual_one_step_out_of_fold_predictions": True,
            "conditional_rollout_executed": False,
            "autonomous_action_rollout_executed": False,
            "reason": (
                "Chưa có mô hình hiệu năng theo action được xác thực, inventory vật lý đầy đủ "
                "hoặc mô hình drain khi scale-down để thực hiện rollout phản thực."
            ),
            "candidate_models_authorized_for_PPO_environment": False,
        },
        "final_models": final_model_metadata,
        "eligible_population": eligible_counts,
        "local_interpolation_support": {
            "eligible_samples_by_target": {
                target: int(selected["sample_id"].nunique())
                for target, selected in predictions_frame.groupby("target_id")
            },
            "supported_samples_by_target": {
                target: int(
                    selected.loc[
                        (selected["model"] == "local_interpolation")
                        & selected["raw_prediction"].notna(),
                        "sample_id",
                    ].nunique()
                )
                for target, selected in predictions_frame.groupby("target_id")
            },
            "unsupported_predictions_remain_missing": True,
            "main_persistence_load_action_comparison_uses_identical_population": True,
        },
        "control_reference_runs": len(control_summary),
        "separate_D2_development_reference": d2_reference_report,
        "source_panel_manifest_sha256": _sha256(manifest_path),
        "fitted_model_count": len(final_model_metadata) * 2,
        "fitting_scope": "Chỉ chạy trong Kaggle trên quần thể phát triển chính; không huấn luyện PPO",
    }
    (output_root / "dynamics_report.json").write_text(
        json.dumps(run_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output_root / "rollout_diagnostics.json").write_text(
        json.dumps(run_report["rollout_diagnostics"], indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    (output_root / "run_config.json").write_text(
        json.dumps({
            "fold_count": FOLD_COUNT,
            "ridge_alpha": RIDGE_ALPHA,
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "action_adjacency_sec": ACTION_ADJACENCY_SEC,
            "random_state_used_for_model_fitting": False,
            "PPO_training": False,
            "sealed_TEST_opened": False,
        }, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    log_event(
        "completed",
        fitted_target_count=len(final_model_metadata),
        fitted_model_artifact_count=len(final_model_metadata) * 2,
        sealed_TEST_opened=False,
        ppo_training=False,
    )
    return run_report


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
