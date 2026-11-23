#!/usr/bin/env python3
"""Kaggle-only fixed-step empirical dynamics comparison.

No model is fitted at import time. The explicit ``run_experiment`` entry point
fits execution-grouped Ridge models on the attached D1 TRAIN panel only.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


CONTROLLED = (
    "frontend", "cartservice", "currencyservice",
    "productcatalogservice", "recommendationservice",
)
RIDGE_ALPHA = 10.0
FOLD_COUNT = 5
ROLLOUT_TICKS = 6
ACTION_ADJACENCY_SEC = 60.0
COMMON_LOAD = (
    "previous_10s_client_starts",
    "previous_10s_client_completions",
    "previous_30s_client_starts",
    "previous_30s_client_completions",
    "previous_30s_client_p95_ms",
    "pre_decision_requests_in_flight",
    "designed_rps_previous_10s",
)
COMMON_CLIENT = (
    "previous_30s_client_p95_ms",
    "previous_30s_client_starts",
    "previous_30s_client_completions",
    "pre_decision_requests_in_flight",
    "current_cpu_cores_frontend",
    "current_cpu_throttle_ratio_frontend",
)
RESOURCE_MODELS = ("persistence", "load_history", "action_conditioned")
CLIENT_MODELS = ("persistence", "load_history", "action_conditioned")


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def _write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("status\nNO_ELIGIBLE_ROWS\n", encoding="utf-8")
        return
    pd.DataFrame(rows).to_csv(path, index=False)


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _resource_eligible_mask(
    frame: pd.DataFrame, target_column: str, persistence_column: str
) -> pd.Series:
    return (
        frame[target_column].map(_finite)
        & frame[persistence_column].map(_finite)
    )


def _ridge() -> Any:
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        Ridge(alpha=RIDGE_ALPHA),
    )


def _resource_frame(source: pd.DataFrame) -> pd.DataFrame:
    frame = source.copy()
    frame = frame.sort_values(["execution_id", "elapsed_sec"]).reset_index(drop=True)
    frame = _add_action_timing_features(frame)
    for service in CONTROLLED:
        for field in ("desired", "ready", "pending"):
            name = f"current_{field}_{service}"
            if name not in frame:
                raise ValueError(f"fixed-step panel is missing {name}")
    for service in sorted({
        column.removeprefix("current_cpu_cores_")
        for column in frame if column.startswith("current_cpu_cores_")
    }):
        group = frame.groupby("execution_id", sort=False)
        for signal in ("cpu_cores", "cpu_throttle_ratio"):
            current = f"current_{signal}_{service}"
            if current not in frame:
                continue
            frame[f"lag1_{signal}_{service}"] = group[current].shift(1)
            frame[f"lag2_{signal}_{service}"] = group[current].shift(2)
    return frame


def _add_action_timing_features(source: pd.DataFrame) -> pd.DataFrame:
    frame = source.copy()
    offsets: dict[str, list[float | None]] = {service: [] for service in CONTROLLED}
    for row in frame.itertuples(index=False):
        begin = float(row.timestamp_epoch)
        if hasattr(row, "step_sec"):
            duration = float(row.step_sec)
        else:
            duration = float(row.window_end_epoch) - begin
        by_service: dict[str, float] = {}
        for event in json.loads(row.action_events_json):
            service = event["service"]
            if service not in offsets:
                raise ValueError(f"unrecognized controlled action service: {service}")
            elapsed = float(event["epoch"]) - begin
            if not 0 <= elapsed < duration:
                raise ValueError("action timestamp is outside its fixed-step interval")
            if service in by_service:
                raise ValueError(
                    f"multiple {service} actions in one fixed-step interval are unsupported"
                )
            by_service[service] = elapsed
        for service in CONTROLLED:
            offsets[service].append(by_service.get(service))
    for service, values in offsets.items():
        frame[f"action_elapsed_sec_{service}"] = values
    return frame


def _resource_features(service: str, include_action: bool) -> list[str]:
    core = [
        f"current_cpu_cores_{service}",
        f"lag1_cpu_cores_{service}",
        f"lag2_cpu_cores_{service}",
        f"current_cpu_throttle_ratio_{service}",
        f"lag1_cpu_throttle_ratio_{service}",
        *COMMON_LOAD,
    ]
    if include_action:
        for controlled in CONTROLLED:
            core.extend((
                f"current_desired_{controlled}",
                f"current_ready_{controlled}",
                f"current_pending_{controlled}",
                f"action_delta_{controlled}",
                f"action_elapsed_sec_{controlled}",
            ))
    return [name for name in core if name]


def _client_features(include_action: bool) -> list[str]:
    core = list(COMMON_CLIENT)
    if include_action:
        for service in CONTROLLED:
            core.extend((
                f"current_desired_{service}",
                f"current_ready_{service}",
                f"current_pending_{service}",
                f"action_delta_{service}",
                f"action_elapsed_sec_{service}",
            ))
    return core


def _score_rows(
    values: np.ndarray,
    truth: np.ndarray,
    *,
    model: str,
    target: str,
    group_type: str,
    group: str,
    service: str = "application",
    horizon_sec: int = 10,
) -> dict[str, Any]:
    error = np.asarray(values, dtype=np.float64) - np.asarray(truth, dtype=np.float64)
    return {
        "model": model,
        "target": target,
        "group_type": group_type,
        "group": group,
        "service": service,
        "horizon_sec": horizon_sec,
        "sample_count": int(error.size),
        "mae": float(np.mean(np.abs(error))) if error.size else None,
        "rmse": float(np.sqrt(np.mean(np.square(error)))) if error.size else None,
        "bias": float(np.mean(error)) if error.size else None,
    }


def _folds(identities: pd.DataFrame) -> list[tuple[np.ndarray, np.ndarray]]:
    from sklearn.model_selection import GroupKFold

    unique_ids = np.sort(identities["execution_id"].unique())
    unique_count = len(unique_ids)
    if unique_count != 11:
        raise ValueError(f"expected 11 independent D1 TRAIN executions, got {unique_count}")
    splitter = GroupKFold(n_splits=FOLD_COUNT)
    return [
        (unique_ids[train], unique_ids[test])
        for train, test in splitter.split(np.zeros(len(unique_ids)), groups=unique_ids)
    ]


def _fit_resource_cv(
    frame: pd.DataFrame,
) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], dict,
    list[dict[str, Any]], list[dict[str, Any]],
]:
    folds = _folds(frame[["execution_id"]].drop_duplicates().reset_index(drop=True))
    split_indices = []
    for train_group_ids, test_group_ids in folds:
        train_ids = set(train_group_ids)
        test_ids = set(test_group_ids)
        split_indices.append((
            np.flatnonzero(frame["execution_id"].isin(train_ids)),
            np.flatnonzero(frame["execution_id"].isin(test_ids)),
        ))

    metrics = []
    model_bundle = {}
    prediction_rows = []
    training_action_support = []
    test_action_support = []
    services = sorted({
        column.removeprefix("current_cpu_cores_")
        for column in frame if column.startswith("current_cpu_cores_")
    })
    for fold_index, (train_idx, test_idx) in enumerate(split_indices):
        train_frame = frame.iloc[train_idx]
        test_frame = frame.iloc[test_idx]
        train_ids = set(train_frame["execution_id"])
        support: dict[
            tuple[tuple[tuple[str, int], ...], str, int, int], set[str]
        ] = {}
        for run_id in sorted(train_ids):
            run_rows = train_frame[
                (train_frame["execution_id"] == run_id)
                & (train_frame["action_count"] > 0)
            ]
            for cell in run_rows["action_events_json"]:
                for event in json.loads(cell):
                    state_vector = tuple(sorted(
                        (name, int(value))
                        for name, value in event[
                            "source_desired_vector_before"
                        ].items()
                    ))
                    key = (
                        state_vector,
                        event["service"],
                        int(event["from_desired"]),
                        int(event["to_desired"]),
                    )
                    support.setdefault(key, set()).add(run_id)
        for key, run_set in support.items():
            training_action_support.append({
                "fold": fold_index,
                "source_desired_vector_json": json.dumps(dict(key[0]), sort_keys=True),
                "service": key[1],
                "from_replicas": key[2],
                "to_replicas": key[3],
                "training_execution_count": len(run_set),
                "training_executions": ",".join(sorted(run_set)),
            })
        for _, row in test_frame.loc[test_frame["action_count"] > 0].iterrows():
            for event in json.loads(row["action_events_json"]):
                state_vector = tuple(sorted(
                    (name, int(value))
                    for name, value in event["source_desired_vector_before"].items()
                ))
                key = (
                    state_vector,
                    event["service"],
                    int(event["from_desired"]),
                    int(event["to_desired"]),
                )
                supporting_runs = support.get(key, set())
                test_action_support.append({
                    "fold": fold_index,
                    "execution_id": row["execution_id"],
                    "elapsed_sec": row["elapsed_sec"],
                    "source_desired_vector_json": json.dumps(
                        dict(key[0]), sort_keys=True
                    ),
                    "service": key[1],
                    "from_replicas": key[2],
                    "to_replicas": key[3],
                    "training_execution_count": len(supporting_runs),
                    "supported_by_independent_training_execution": bool(supporting_runs),
                    "supporting_training_executions": ",".join(sorted(supporting_runs)),
                })

        for service in services:
            target_specs = (
                ("cpu_cores", f"next_cpu_cores_{service}", f"current_cpu_cores_{service}"),
                (
                    "cpu_throttle_ratio",
                    f"next_cpu_throttle_ratio_{service}",
                    f"current_cpu_throttle_ratio_{service}",
                ),
            )
            for target_name, target_column, persistence_column in target_specs:
                if target_column not in frame or persistence_column not in frame:
                    continue
                valid_train = _resource_eligible_mask(
                    train_frame, target_column, persistence_column
                ).to_numpy()
                valid_test = _resource_eligible_mask(
                    test_frame, target_column, persistence_column
                ).to_numpy()
                train_rows = train_frame.iloc[np.flatnonzero(valid_train)]
                test_rows = test_frame.iloc[np.flatnonzero(valid_test)]
                if train_rows.empty or test_rows.empty:
                    continue
                y_train = train_rows[target_column].astype(float).to_numpy()
                y_test = test_rows[target_column].astype(float).to_numpy()
                for model_name in RESOURCE_MODELS:
                    if model_name == "persistence":
                        prediction = test_rows[persistence_column].astype(float).to_numpy()
                        fitted = None
                    else:
                        features = _resource_features(
                            service, include_action=model_name == "action_conditioned"
                        )
                        absent = [name for name in features if name not in frame]
                        if absent:
                            raise ValueError(f"missing resource input columns: {absent}")
                        fitted = _ridge()
                        fitted.fit(train_rows[features], y_train)
                        prediction = fitted.predict(test_rows[features])
                        model_bundle[(fold_index, model_name, service, target_name)] = {
                            "pipeline": fitted,
                            "features": features,
                            "train_execution_ids": sorted(train_ids),
                        }
                    for run_id in sorted(test_rows["execution_id"].unique()):
                        selected = test_rows["execution_id"].to_numpy() == run_id
                        metrics.append(_score_rows(
                            prediction[selected], y_test[selected],
                            model=model_name,
                            target=target_name,
                            group_type="execution",
                            group=run_id,
                            service=service,
                        ))
                    for row_index, run_id in enumerate(test_rows["execution_id"]):
                        prediction_rows.append({
                            "fold": fold_index,
                            "execution_id": run_id,
                            "elapsed_sec": test_rows.iloc[row_index]["elapsed_sec"],
                            "model": model_name,
                            "target": target_name,
                            "service": service,
                            "evaluation_cohort": test_rows.iloc[row_index]["evaluation_cohort"],
                            "prediction": float(prediction[row_index]),
                            "actual": float(y_test[row_index]),
                        })
    return (
        metrics, prediction_rows, model_bundle,
        training_action_support, test_action_support,
    )


def _fit_client_cv(
    frame: pd.DataFrame,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict]:
    folds = _folds(frame[["execution_id"]].drop_duplicates().reset_index(drop=True))
    executions = sorted(frame["execution_id"].unique())
    metrics = []
    prediction_rows = []
    model_bundle = {}
    for fold_index, (train_group_ids, test_group_ids) in enumerate(folds):
        train_ids = set(train_group_ids)
        test_ids = set(test_group_ids)
        train_frame = frame[frame["execution_id"].isin(train_ids)]
        test_frame = frame[frame["execution_id"].isin(test_ids)]
        target_specs = (
            (
                "client_completion_cohort_p95_ms",
                "client_completion_cohort_p95_ms",
                "previous_30s_client_p95_ms",
                "client_completion_cohort_p95_available",
            ),
            (
                "client_completed_operations_30s",
                "client_completions_by_end_time",
                "previous_30s_client_completions",
                None,
            ),
        )
        for target_name, target_column, persistence_column, availability_column in target_specs:
            if target_column not in frame or persistence_column not in frame:
                raise ValueError(f"client panel is missing {target_column}/{persistence_column}")
            train_mask = train_frame[target_column].map(_finite)
            test_mask = test_frame[target_column].map(_finite)
            if availability_column:
                train_mask &= train_frame[availability_column].astype(bool)
                test_mask &= test_frame[availability_column].astype(bool)
            train_mask &= train_frame[persistence_column].map(_finite)
            test_mask &= test_frame[persistence_column].map(_finite)
            train_rows = train_frame.loc[train_mask]
            test_rows = test_frame.loc[test_mask]
            if train_rows.empty or test_rows.empty:
                continue
            y_train = train_rows[target_column].astype(float).to_numpy()
            y_test = test_rows[target_column].astype(float).to_numpy()
            for model_name in CLIENT_MODELS:
                if model_name == "persistence":
                    prediction = test_rows[persistence_column].astype(float).to_numpy()
                    fitted = None
                else:
                    features = _client_features(
                        include_action=model_name == "action_conditioned"
                    )
                    missing = [name for name in features if name not in frame]
                    if missing:
                        raise ValueError(f"missing client-performance feature columns: {missing}")
                    fitted = _ridge()
                    fitted.fit(train_rows[features], y_train)
                    prediction = fitted.predict(test_rows[features])
                    model_bundle[(fold_index, model_name, target_name)] = {
                        "pipeline": fitted,
                        "features": features,
                        "train_execution_ids": sorted(train_ids),
                    }
                for run_id in sorted(test_rows["execution_id"].unique()):
                    selected = test_rows["execution_id"].to_numpy() == run_id
                    metrics.append(_score_rows(
                        prediction[selected], y_test[selected],
                        model=model_name,
                        target=target_name,
                        group_type="execution",
                        group=run_id,
                        horizon_sec=30,
                    ))
                for row_index, run_id in enumerate(test_rows["execution_id"]):
                    prediction_rows.append({
                        "fold": fold_index,
                        "execution_id": run_id,
                        "elapsed_sec": test_rows.iloc[row_index]["elapsed_sec"],
                        "model": model_name,
                        "target": target_name,
                        "service": "application",
                        "evaluation_cohort": test_rows.iloc[row_index]["evaluation_cohort"],
                        "prediction": float(prediction[row_index]),
                        "actual": float(y_test[row_index]),
                    })
    return metrics, prediction_rows, model_bundle


def _stable_rollout_start(row: pd.Series) -> bool:
    for service in CONTROLLED:
        desired = row.get(f"current_desired_{service}")
        ready = row.get(f"current_ready_{service}")
        pending = row.get(f"current_pending_{service}")
        if not (_finite(desired) and _finite(ready) and _finite(pending)):
            return False
        if int(round(float(desired))) != int(round(float(ready))) or float(pending) != 0:
            return False
    return True


def _with_evaluation_cohort(frame: pd.DataFrame) -> pd.DataFrame:
    """Label action outcomes for 60 seconds after an exact recorded action time."""
    result = frame.copy()
    labels = pd.Series(index=result.index, dtype="object")
    for _, group in result.groupby("execution_id", sort=False):
        ordered = group.sort_values("elapsed_sec")
        action_epochs = []
        intervals = {}
        for index, row in ordered.iterrows():
            begin = float(row["timestamp_epoch"])
            end = (
                float(row["window_end_epoch"])
                if "window_end_epoch" in ordered.columns
                else begin + float(row["step_sec"])
            )
            if not math.isfinite(begin) or not math.isfinite(end) or end <= begin:
                raise ValueError("evaluation cohort has an invalid observation interval")
            events = json.loads(row["action_events_json"])
            if int(row["action_count"]) != len(events):
                raise ValueError("action count does not match timestamped action events")
            for event in events:
                action_epoch = float(event["epoch"])
                if not begin <= action_epoch < end:
                    raise ValueError("action timestamp is outside its observation interval")
                action_epochs.append(action_epoch)
            intervals[index] = (begin, end)

        for index, row in ordered.iterrows():
            begin, end = intervals[index]
            adjacent = any(
                begin - ACTION_ADJACENCY_SEC < action_epoch < end
                for action_epoch in action_epochs
            )
            if adjacent:
                label = "action_adjacent"
            elif _stable_rollout_start(row):
                label = "stable_no_action"
            else:
                label = "transient_no_action"
            labels.loc[index] = label
    result["evaluation_cohort"] = labels
    return result


def _rollout_evaluation(
    frame: pd.DataFrame,
    model_bundle: dict,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    metrics = []
    trajectory = []
    skipped = {"insufficient_horizon": 0, "unstable_start_state": 0, "recorded_action_in_horizon": 0}
    executions = sorted(frame["execution_id"].unique())
    group_folds = _folds(frame[["execution_id"]].drop_duplicates().reset_index(drop=True))
    fold_by_execution = {}
    for fold_index, (_, test_ids) in enumerate(group_folds):
        for run_id in test_ids:
            fold_by_execution[run_id] = fold_index
    services = sorted({
        column.removeprefix("current_cpu_cores_")
        for column in frame if column.startswith("current_cpu_cores_")
    })

    for run_id in executions:
        run_frame = frame[frame["execution_id"] == run_id].sort_values("elapsed_sec").reset_index(drop=True)
        fold_index = fold_by_execution[run_id]
        for origin_index in range(0, len(run_frame) - ROLLOUT_TICKS, ROLLOUT_TICKS):
            if origin_index + ROLLOUT_TICKS >= len(run_frame):
                skipped["insufficient_horizon"] += 1
                continue
            origin = run_frame.iloc[origin_index]
            horizon_rows = run_frame.iloc[origin_index:origin_index + ROLLOUT_TICKS]
            if not _stable_rollout_start(origin):
                skipped["unstable_start_state"] += 1
                continue
            if any(int(row) != 0 for row in horizon_rows["action_count"].fillna(0)):
                skipped["recorded_action_in_horizon"] += 1
                continue
            for rollout_type in (
                "conditional_oracle_workload_no_actions",
                "no_action_persistence_load_scenario",
            ):
                for step in range(ROLLOUT_TICKS):
                    current = run_frame.iloc[origin_index + step]
                    for service in services:
                        for signal in ("cpu_cores", "cpu_throttle_ratio"):
                            initial_value = origin.get(f"current_{signal}_{service}")
                            actual_value = current.get(f"next_{signal}_{service}")
                            if _finite(initial_value) and _finite(actual_value):
                                trajectory.append({
                                    "execution_id": run_id,
                                    "fold": fold_index,
                                    "rollout_type": rollout_type,
                                    "model": "persistence",
                                    "origin_elapsed_sec": float(origin["elapsed_sec"]),
                                    "horizon_sec": (step + 1) * 10,
                                    "service": service,
                                    "target": signal,
                                    "evaluation_cohort": "stable_no_action",
                                    "estimand_label": (
                                        "CPU/throttling no-action scenario; no scaling "
                                        "policy or lifecycle model"
                                    ),
                                    "prediction": float(initial_value),
                                    "actual": float(actual_value),
                                    "prediction_outside_nonnegative_domain": (
                                        signal == "cpu_cores" and float(initial_value) < 0
                                    ),
                                    "prediction_outside_unit_interval": (
                                        signal == "cpu_throttle_ratio"
                                        and not 0 <= float(initial_value) <= 1
                                    ),
                                })
                for model_name in ("load_history", "action_conditioned"):
                    cpu_history = {
                        service: [
                            float(origin[f"lag2_cpu_cores_{service}"])
                            if _finite(origin.get(f"lag2_cpu_cores_{service}")) else
                            float(origin[f"lag1_cpu_cores_{service}"])
                            if _finite(origin.get(f"lag1_cpu_cores_{service}")) else
                            float(origin[f"current_cpu_cores_{service}"]),
                            float(origin[f"lag1_cpu_cores_{service}"])
                            if _finite(origin.get(f"lag1_cpu_cores_{service}")) else
                            float(origin[f"current_cpu_cores_{service}"]),
                            float(origin[f"current_cpu_cores_{service}"]),
                        ]
                        for service in services
                        if _finite(origin.get(f"current_cpu_cores_{service}"))
                    }
                    throttle_history = {
                        service: [
                            float(origin[f"lag1_cpu_throttle_ratio_{service}"])
                            if _finite(origin.get(f"lag1_cpu_throttle_ratio_{service}")) else
                            float(origin[f"current_cpu_throttle_ratio_{service}"]),
                            float(origin[f"current_cpu_throttle_ratio_{service}"]),
                        ]
                        for service in services
                        if _finite(origin.get(f"current_cpu_throttle_ratio_{service}"))
                    }
                    constants = {
                        name: origin.get(name)
                        for name in (
                            *COMMON_LOAD,
                            "pre_decision_sessions_in_flight",
                        )
                    }
                    last_rate = origin.get("designed_rps_previous_10s")
                    for step in range(ROLLOUT_TICKS):
                        current = run_frame.iloc[origin_index + step]
                        if rollout_type == "conditional_oracle_workload_no_actions":
                            future_rate = current.get("oracle_future_designed_rps_10s")
                            if not _finite(future_rate):
                                skipped["insufficient_horizon"] += 1
                                break
                        else:
                            future_rate = last_rate
                        row_features = current.copy()
                        for name, value in constants.items():
                            if name in row_features:
                                row_features[name] = value
                        row_features["designed_rps_previous_10s"] = last_rate
                        for controlled in CONTROLLED:
                            row_features[f"action_delta_{controlled}"] = 0
                            for field in ("desired", "ready", "pending"):
                                row_features[f"current_{field}_{controlled}"] = origin[
                                    f"current_{field}_{controlled}"
                                ]
                        step_predictions = {}
                        for service in services:
                            for signal in ("cpu_cores", "cpu_throttle_ratio"):
                                key = (fold_index, model_name, service, signal)
                                bundle = model_bundle.get(key)
                                history = (
                                    cpu_history.get(service)
                                    if signal == "cpu_cores"
                                    else throttle_history.get(service)
                                )
                                if bundle is None or history is None:
                                    continue
                                row_features[f"current_{signal}_{service}"] = history[-1]
                                row_features[f"lag1_{signal}_{service}"] = (
                                    history[-2] if len(history) > 1 else history[-1]
                                )
                                row_features[f"lag2_{signal}_{service}"] = (
                                    history[-3] if len(history) > 2 else history[-1]
                                )
                                prediction = float(bundle["pipeline"].predict(
                                    pd.DataFrame([row_features])[bundle["features"]]
                                )[0])
                                step_predictions[(service, signal)] = prediction
                        for service in services:
                            cpu = step_predictions.get((service, "cpu_cores"))
                            throttle = step_predictions.get((service, "cpu_throttle_ratio"))
                            if cpu is not None:
                                cpu_history[service].append(cpu)
                            if throttle is not None:
                                throttle_history[service].append(throttle)
                            target_cpu = current.get(f"next_cpu_cores_{service}")
                            if cpu is not None and _finite(target_cpu):
                                trajectory.append({
                                    "execution_id": run_id,
                                    "fold": fold_index,
                                    "rollout_type": rollout_type,
                                    "model": model_name,
                                    "origin_elapsed_sec": float(origin["elapsed_sec"]),
                                    "horizon_sec": (step + 1) * 10,
                                    "service": service,
                                    "target": "cpu_cores",
                                    "evaluation_cohort": "stable_no_action",
                                    "estimand_label": (
                                        "CPU/throttling no-action scenario; no scaling "
                                        "policy or lifecycle model"
                                    ),
                                    "prediction": cpu,
                                    "actual": float(target_cpu),
                                    "prediction_outside_nonnegative_domain": cpu < 0,
                                })
                            target_throttle = current.get(
                                f"next_cpu_throttle_ratio_{service}"
                            )
                            if throttle is not None and _finite(target_throttle):
                                trajectory.append({
                                    "execution_id": run_id,
                                    "fold": fold_index,
                                    "rollout_type": rollout_type,
                                    "model": model_name,
                                    "origin_elapsed_sec": float(origin["elapsed_sec"]),
                                    "horizon_sec": (step + 1) * 10,
                                    "service": service,
                                    "target": "cpu_throttle_ratio",
                                    "evaluation_cohort": "stable_no_action",
                                    "estimand_label": (
                                        "CPU/throttling no-action scenario; no scaling "
                                        "policy or lifecycle model"
                                    ),
                                    "prediction": throttle,
                                    "actual": float(target_throttle),
                                    "prediction_outside_unit_interval": not 0 <= throttle <= 1,
                                })
                        last_rate = future_rate
    if trajectory:
        roll_frame = pd.DataFrame(trajectory)
        for (rollout_type, model_name, horizon, target, service), group in roll_frame.groupby(
            ["rollout_type", "model", "horizon_sec", "target", "service"], sort=True
        ):
            metrics.append(_score_rows(
                group["prediction"].to_numpy(),
                group["actual"].to_numpy(),
                model=model_name,
                target=target,
                group_type=rollout_type,
                group=f"{horizon}s",
                service=service,
                horizon_sec=int(horizon),
            ))
    return metrics, trajectory, skipped


def run_experiment(panel_dir: str | Path, output_dir: str | Path) -> dict:
    """Fit the predeclared small Ridge comparison; execute only in Kaggle."""
    panel_root = Path(panel_dir)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((panel_root / "panel_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("data_policy", {}).get("source") != "D1 TRAIN study executions only":
        raise PermissionError("fixed-step inputs are not verified as D1 TRAIN-only")
    if manifest.get("data_policy", {}).get("execution_count") != 11:
        raise ValueError("expected 11 independent D1 TRAIN executions")
    resource = _with_evaluation_cohort(
        _resource_frame(_read_csv(panel_root / "state_action_10s.csv"))
    )
    client = _with_evaluation_cohort(
        _add_action_timing_features(
            _read_csv(panel_root / "client_performance_30s.csv")
        )
    )
    if resource["execution_id"].nunique() != 11 or client["execution_id"].nunique() != 11:
        raise ValueError("panel execution identities are incomplete")
    (
        resource_metrics,
        resource_predictions,
        resource_models,
        action_support,
        test_action_support,
    ) = (
        _fit_resource_cv(resource)
    )
    client_metrics, client_predictions, client_models = _fit_client_cv(client)
    rollout_metrics, rollout_trajectories, rollout_skipped = _rollout_evaluation(
        resource, resource_models
    )
    cohort_metrics = []
    prediction_frame = pd.DataFrame(resource_predictions + client_predictions)
    if not prediction_frame.empty:
        for keys, group in prediction_frame.groupby(
            ["evaluation_cohort", "model", "target", "service"],
            dropna=False,
            sort=True,
        ):
            cohort, model, target, service = keys
            cohort_metrics.append(_score_rows(
                group["prediction"].to_numpy(),
                group["actual"].to_numpy(),
                model=model,
                target=target,
                group_type="evaluation_cohort",
                group=cohort,
                service=service if _finite(service) or isinstance(service, str) else "application",
                horizon_sec=30 if str(target).startswith("client_") else 10,
            ))
    _write_rows(output / "resource_one_step_metrics.csv", resource_metrics)
    _write_rows(output / "client_one_step_metrics.csv", client_metrics)
    _write_rows(output / "one_step_predictions.csv", resource_predictions + client_predictions)
    _write_rows(output / "one_step_cohort_metrics.csv", cohort_metrics)
    _write_rows(output / "training_action_support_by_fold.csv", action_support)
    _write_rows(output / "test_action_support_by_fold.csv", test_action_support)
    _write_rows(output / "rollout_metrics.csv", rollout_metrics)
    _write_rows(output / "rollout_trajectories.csv", rollout_trajectories)
    joblib.dump({
        "schema": "fixed-step-dynamics-ridge-bundle-v1",
        "ridge_alpha": RIDGE_ALPHA,
        "resource_models": resource_models,
        "client_models": client_models,
        "feature_definition": {
            "resource_common": COMMON_LOAD,
            "resource_action_conditioned": "common features + controlled-service desired/ready/pending + joint action vector + exact action offset within the step",
            "client_common": COMMON_CLIENT,
            "client_action_conditioned": "common features + controlled-service desired/ready/pending + joint action vector + exact action offset within the window",
        },
    }, output / "fitted_models.joblib")

    nonzero_error_windows = int(
        (
            (client["client_http_errors"] > 0)
            | (client["client_transport_errors"] > 0)
            | (client["client_timeouts"] > 0)
        ).sum()
    )
    observed_error_operations = int(
        client[[
            "client_http_errors", "client_transport_errors", "client_timeouts"
        ]].fillna(0).to_numpy().sum()
    )
    one_step_predictions = resource_predictions + client_predictions
    domain_violations = {
        "negative_cpu_core_predictions": sum(
            row["target"] == "cpu_cores" and row["prediction"] < 0
            for row in one_step_predictions
        ),
        "throttle_predictions_outside_unit_interval": sum(
            row["target"] == "cpu_throttle_ratio"
            and not 0 <= row["prediction"] <= 1
            for row in one_step_predictions
        ),
        "negative_client_p95_predictions": sum(
            row["target"] == "client_completion_cohort_p95_ms"
            and row["prediction"] < 0
            for row in one_step_predictions
        ),
        "negative_client_completion_predictions": sum(
            row["target"] == "client_completed_operations_30s"
            and row["prediction"] < 0
            for row in one_step_predictions
        ),
    }
    report = {
        "schema": "kaggle-fixed-step-action-dynamics-result-v2",
        "data_policy": {
            "source": "D1 TRAIN fixed-step panels only",
            "execution_count": 11,
            "model_fitting_performed": True,
            "independent_confirmation_performed": False,
            "sealed_test_opened": False,
            "ppo_modified_or_trained": False,
        },
        "model_specification": {
            "comparison": [
                "persistence",
                "load/history-only Ridge",
                "replica/action-conditioned Ridge",
            ],
            "ridge_alpha": RIDGE_ALPHA,
            "preprocessing": "fold-local median imputation with missingness indicators, then feature standardization",
            "evaluation": "five-fold execution-grouped CV; all rows from an execution remain together",
            "one_step_resource_interval_sec": 10,
            "one_step_client_window_sec": 30,
            "independent_unit": "execution_id, not panel row",
        },
        "measurement_contract": {
            "client_starts_are_operation_starts_not_throughput": True,
            "completed_operation_count_target": "client top-level HTTP completions by end time; not service-level throughput",
            "client_p95_target": "completion-cohort client p95; masked below the 20-latency measurement rule",
            "client_start_cohort_p95": "preserved as a distinct panel diagnostic; never substituted for the completion-cohort target",
            "future_oracle_workload_excluded_from_one_step_features": True,
            "future_ready_pending_not_used_as_features": True,
            "errors_fitted": False,
            "error_windows_with_any_observed_error": nonzero_error_windows,
            "observed_error_operation_counts_sum": observed_error_operations,
        },
        "conditional_rollouts": {
            "status": "executed where stable initial state and no recorded action occur across the 60s horizon",
            "workload_input": "externally supplied registered future designed rate; oracle/conditional, not deployable forecasting",
            "actions": "nonzero recorded actions cause rollout exclusion because lifecycle response is unsupported",
            "lagged_client_covariates": "held at the rollout origin; no future realized client counts or concurrency are consumed",
            "estimand": "factual CPU/throttle trajectories from stable no-action origins; not intervention effects",
        },
        "autonomous_rollouts": {
            "status": "no autonomous scaling rollout was performed or validated",
            "reported_scenario": "no_action_persistence_load_scenario",
            "workload_input": "last observed designed-rate value carried forward",
            "target": "CPU and throttling only",
            "limitations": "development-only no-action scenario; no scaling policy or lifecycle model",
        },
        "rollout_skipped_counts": rollout_skipped,
        "evaluation_cohorts": {
            "stable_no_action": "desired equals ready, pending is zero, and no action occurred in the preceding 60 seconds or the current interval",
            "action_adjacent": "the current interval contains an action or is within 60 seconds after its exact timestamp",
            "transient_no_action": "no action in the preceding 60 seconds or current interval, but the observed replica state is not stable",
        },
        "uncertainty": "fold/execution dispersion is reported; Ridge point predictions do not identify counterfactual uncertainty",
        "action_support_rows": len(action_support),
        "held_out_action_observations": len(test_action_support),
        "held_out_action_observations_without_exact_state_action_support": sum(
            not row["supported_by_independent_training_execution"]
            for row in test_action_support
        ),
        "model_stability": {
            "nonfinite_predictions": sum(
                not _finite(row["prediction"])
                for row in resource_predictions + client_predictions + rollout_trajectories
            ),
            "one_step_domain_violations": domain_violations,
            "rollout_physical_domain_violations_reported": True,
        },
        "limitations": [
            "Action coefficients and factual held-out prediction do not establish causal intervention validity.",
            "Observed 3-to-1 reset is unsupported as a multi-step downscale; single-step downscale coverage is absent.",
            "Pod UIDs and terminating-Pod counts are unavailable in D1 TRAIN raw snapshots.",
            "No error-rate formula is fitted because sparse failures do not support it.",
        ],
    }
    (output / "dynamics_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return report
