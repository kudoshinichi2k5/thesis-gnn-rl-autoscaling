#!/usr/bin/env python3
"""Analyze an exported expanded-dynamics v2 result ZIP without fitting models."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pandas as pd


REQUIRED_FILES = (
    "export_manifest.json",
    "dynamics_report.json",
    "rollout_diagnostics.json",
    "out_of_fold_predictions.csv",
    "action_support_by_service.csv",
    "action_vs_load_uncertainty.csv",
    "matched_effect_signs.csv",
)
PREDICTION_COLUMNS = (
    "sample_id",
    "target_id",
    "service",
    "model",
    "fold_id",
    "execution_id",
    "workload_trace_group",
    "evaluation_cohort",
    "actual",
    "raw_prediction",
    "transform",
    "target_unit",
    "lookup_supported",
    "conditional_action_effect_raw",
)
CORE_MODELS = ("persistence", "load_history", "action_response")
ALL_MODELS = CORE_MODELS + ("local_interpolation",)
SUPPORT_COLUMNS = (
    "service",
    "from_replicas",
    "to_replicas",
    "direction",
    "service_command_events",
    "action_group_count",
    "execution_count",
    "workload_trace_group_count",
    "joint_action_group_count",
    "split_counts",
    "definitive_budget_violation_observable",
    "budget_validity",
)
UNCERTAINTY_COLUMNS = (
    "target_id",
    "evaluation_cohort",
    "paired_sample_count",
    "trace_group_count",
    "mean_load_minus_action_absolute_error",
    "cluster_bootstrap_95pct_low",
    "cluster_bootstrap_95pct_high",
    "bootstrap_replicates",
)


class ResultsContractError(ValueError):
    """Raised when an export is incomplete, inconsistent, or not development-only."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ResultBundle:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if self.path.is_dir():
            self.root = self.path
            self.archive = None
            return
        if not self.path.is_file() or self.path.suffix.lower() != ".zip":
            raise FileNotFoundError("results input must be an existing ZIP or directory")
        self.archive = zipfile.ZipFile(self.path)
        names = set()
        for item in self.archive.infolist():
            member = PurePosixPath(item.filename)
            mode = item.external_attr >> 16
            if (
                member.is_absolute()
                or ".." in member.parts
                or stat.S_ISLNK(mode)
                or item.filename in names
            ):
                self.archive.close()
                raise ResultsContractError(
                    "archive contains an unsafe or duplicate member"
                )
            names.add(item.filename)
        self.names = tuple(names)
        self.root = None

    def close(self):
        if self.archive is not None:
            self.archive.close()

    def _member(self, filename: str) -> str:
        matches = [
            name for name in self.names
            if PurePosixPath(name).name == filename
        ]
        if len(matches) != 1:
            raise ResultsContractError(
                f"expected exactly one {filename}; found {len(matches)}"
            )
        return matches[0]

    def read_json(self, filename: str) -> dict[str, Any]:
        if self.root is not None:
            path = self.root / filename
            if not path.is_file():
                raise ResultsContractError(f"missing result file: {filename}")
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ResultsContractError(f"invalid JSON in {filename}") from exc
        else:
            member = self._member(filename)
            try:
                value = json.loads(self.archive.read(member).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ResultsContractError(f"invalid JSON in {filename}") from exc
        if not isinstance(value, dict):
            raise ResultsContractError(f"{filename} must contain a JSON object")
        return value

    def read_csv(self, filename: str, *, allow_empty: bool = False) -> pd.DataFrame:
        try:
            if self.root is not None:
                path = self.root / filename
                if not path.is_file():
                    raise ResultsContractError(f"missing result file: {filename}")
                return pd.read_csv(path)
            return pd.read_csv(self.archive.open(self._member(filename)))
        except pd.errors.EmptyDataError as exc:
            if allow_empty:
                return pd.DataFrame()
            raise ResultsContractError(f"{filename} is empty") from exc


def _require_columns(frame: pd.DataFrame, required: tuple[str, ...], filename: str):
    missing = sorted(set(required) - set(frame.columns))
    if missing:
        raise ResultsContractError(f"{filename} missing required columns: {missing}")


def _verify_metadata(bundle: ResultBundle) -> tuple[dict[str, Any], dict[str, Any]]:
    exported = bundle.read_json("export_manifest.json")
    report = bundle.read_json("dynamics_report.json")
    rollout = bundle.read_json("rollout_diagnostics.json")
    if (
        report.get("schema") != "expanded-dynamics-kaggle-results-v1"
        or report.get("status") != "COMPLETED"
        or exported.get("mandatory_status") != "COMPLETED"
    ):
        raise ResultsContractError("result archive is not a completed v2 mandatory export")
    if (
        exported.get("PPO_training") is not False
        or exported.get("sealed_TEST_opened") is not False
        or report.get("measurement_semantics", {}).get("test_opened") is not False
        or report.get("measurement_semantics", {}).get(
            "historical_validation_is_independent_confirmation"
        ) is not False
    ):
        raise ResultsContractError("export violates the development-only/sealed-TEST contract")
    if (
        rollout.get("autonomous_action_rollout_executed") is not False
        or rollout.get("candidate_models_authorized_for_PPO_environment") is not False
    ):
        raise ResultsContractError("rollout status claims unsupported authorization")
    return exported, report


def _validate_predictions(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(frame, PREDICTION_COLUMNS, "out_of_fold_predictions.csv")
    if frame.empty:
        raise ResultsContractError("out_of_fold_predictions.csv contains no rows")
    frame = frame.copy()
    for column in ("sample_id", "target_id", "service", "model",
                   "execution_id", "workload_trace_group", "evaluation_cohort"):
        if frame[column].isna().any():
            raise ResultsContractError(f"prediction identity column {column} contains missing values")
    if not set(frame["model"].unique()) == set(ALL_MODELS):
        raise ResultsContractError("prediction models differ from the frozen four-model comparison")
    identity = ["target_id", "service", "sample_id"]
    if frame.duplicated(identity + ["model"]).any():
        raise ResultsContractError("duplicate target/service/sample/model prediction rows")
    frame["actual"] = pd.to_numeric(frame["actual"], errors="coerce")
    frame["raw_prediction"] = pd.to_numeric(frame["raw_prediction"], errors="coerce")
    frame["conditional_action_effect_raw"] = pd.to_numeric(
        frame["conditional_action_effect_raw"], errors="coerce"
    )
    if not np.isfinite(frame["actual"].to_numpy(float)).all():
        raise ResultsContractError("actual target values must be finite")
    if np.isinf(frame["raw_prediction"].to_numpy(float)).any() or np.isinf(
        frame["conditional_action_effect_raw"].to_numpy(float)
    ).any():
        raise ResultsContractError("raw prediction/effect columns contain Inf")

    common = frame[frame["model"].isin(CORE_MODELS)]
    for (target_id, service), selected in common.groupby(["target_id", "service"], sort=True):
        sets = {
            model: set(selected.loc[selected["model"] == model, "sample_id"])
            for model in CORE_MODELS
        }
        if not sets[CORE_MODELS[0]] or any(
            sample_ids != sets[CORE_MODELS[0]] for sample_ids in sets.values()
        ):
            raise ResultsContractError(
                f"primary model comparison lacks a common population for {target_id}/{service}"
            )
    identities = frame.groupby(identity, sort=False)
    for field in ("actual", "execution_id", "fold_id", "workload_trace_group",
                  "evaluation_cohort", "transform", "target_unit"):
        if identities[field].nunique(dropna=False).gt(1).any():
            raise ResultsContractError(f"models disagree on sample identity field {field}")
    return frame


def _paired_error_table(frame: pd.DataFrame) -> pd.DataFrame:
    main = frame[frame["model"].isin(CORE_MODELS)].copy()
    identity = ["target_id", "service", "sample_id"]
    valid = main.groupby(identity)["raw_prediction"].transform(
        lambda values: values.notna().all()
    )
    main = main[valid]
    main["absolute_error"] = (main["raw_prediction"] - main["actual"]).abs()
    main["squared_error"] = (main["raw_prediction"] - main["actual"]) ** 2
    main["signed_error"] = main["raw_prediction"] - main["actual"]
    keys = [
        "target_id",
        "service",
        "evaluation_cohort",
        "workload_trace_group",
    ]
    rows = []
    for identity, selected in main.groupby(keys, dropna=False, sort=True):
        record = dict(zip(keys, identity))
        record["trace_group_sample_count"] = int(selected["sample_id"].nunique())
        for model in CORE_MODELS:
            model_rows = selected[
                (selected["model"] == model) & selected["raw_prediction"].notna()
            ]
            record[f"{model}_n"] = int(model_rows["sample_id"].nunique())
            record[f"{model}_mae"] = (
                float(model_rows["absolute_error"].mean())
                if not model_rows.empty else None
            )
            record[f"{model}_rmse"] = (
                float(math.sqrt(model_rows["squared_error"].mean()))
                if not model_rows.empty else None
            )
            record[f"{model}_bias"] = (
                float(model_rows["signed_error"].mean())
                if not model_rows.empty else None
            )
        for challenger, baseline in (
            ("action_response", "load_history"),
            ("action_response", "persistence"),
            ("load_history", "persistence"),
        ):
            left = record[f"{challenger}_mae"]
            right = record[f"{baseline}_mae"]
            record[f"delta_mae_{challenger}_minus_{baseline}"] = (
                left - right if left is not None and right is not None else None
            )
        rows.append(record)
    return pd.DataFrame(rows)


def _lookup_coverage(frame: pd.DataFrame) -> pd.DataFrame:
    lookup = frame[frame["model"] == "local_interpolation"].copy()
    lookup["lookup_supported_bool"] = (
        lookup["lookup_supported"].astype(str).str.strip().str.lower().eq("true")
    )
    identity = ["target_id", "service", "sample_id"]
    predictions = frame.pivot(index=identity, columns="model", values="raw_prediction")
    lookup = lookup.join(predictions, on=identity, rsuffix="_model")
    rows = []
    for keys, selected in lookup.groupby(
        ["target_id", "service", "evaluation_cohort"], dropna=False, sort=True
    ):
        rows.append({
            "target_id": keys[0],
            "service": keys[1],
            "evaluation_cohort": keys[2],
            "eligible_samples": int(selected["sample_id"].nunique()),
            "supported_samples": int(
                selected.loc[selected["lookup_supported_bool"], "sample_id"].nunique()
            ),
            "supported_with_prediction_samples": int(
                selected.loc[
                    selected["lookup_supported_bool"]
                    & selected["raw_prediction"].notna(),
                    "sample_id",
                ].nunique()
            ),
            "coverage_fraction": float(selected["lookup_supported_bool"].mean()),
            "identical_supported_population_count": int(
                (selected["lookup_supported_bool"]
                 & selected[list(ALL_MODELS)].notna().all(axis=1)).sum()
            ),
            "supported_population_mae": {
                model: (
                    float((comparable[model] - comparable["actual"]).abs().mean())
                    if len(comparable) else None
                )
                for comparable in [selected[
                    selected["lookup_supported_bool"]
                    & selected[list(ALL_MODELS)].notna().all(axis=1)
                ]]
                for model in ALL_MODELS
            },
        })
    return pd.DataFrame(rows)


def _physical_domain(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for keys, selected in frame.groupby(
        ["target_id", "service", "model"], dropna=False, sort=True
    ):
        raw = selected["raw_prediction"].dropna().to_numpy(float)
        transform = str(selected["transform"].iloc[0])
        if transform == "logit":
            outside = (raw < 0.0) | (raw > 1.0)
            domain = "[0,1]"
        elif transform == "log1p":
            outside = raw < 0.0
            domain = "[0,+inf)"
        else:
            outside = np.zeros(len(raw), dtype=bool)
            domain = "not declared by target transform"
        rows.append({
            "target_id": keys[0],
            "service": keys[1],
            "model": keys[2],
            "raw_prediction_count": int(len(raw)),
            "physical_domain": domain,
            "raw_domain_violation_count": int(np.count_nonzero(outside)),
            "raw_domain_violation_fraction": (
                float(np.mean(outside)) if len(raw) else None
            ),
            "interpretation": "Giữ output thô; utility này không cắt giá trị theo miền vật lý",
        })
    return pd.DataFrame(rows)


def _zeroed_action_contrast(frame: pd.DataFrame) -> list[dict[str, Any]]:
    selected = frame[
        (frame["model"] == "action_response")
        & frame["conditional_action_effect_raw"].notna()
    ]
    rows = []
    for keys, group in selected.groupby(
        ["target_id", "service", "evaluation_cohort"], dropna=False, sort=True
    ):
        values = group["conditional_action_effect_raw"].to_numpy(float)
        rows.append({
            "target_id": keys[0],
            "service": keys[1],
            "evaluation_cohort": keys[2],
            "n": int(len(values)),
            "mean": float(np.mean(values)),
            "median": float(np.median(values)),
            "q05": float(np.quantile(values, 0.05)),
            "q95": float(np.quantile(values, 0.95)),
            "interpretation": (
                "Đối chiếu mô hình sau khi đặt action feature bằng 0; không phải hiệu ứng đo trực tiếp hoặc nhân quả"
            ),
        })
    return rows


def _validate_support(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(frame, SUPPORT_COLUMNS, "action_support_by_service.csv")
    support = frame.copy()
    for column in (
        "service_command_events",
        "action_group_count",
        "execution_count",
        "workload_trace_group_count",
        "joint_action_group_count",
    ):
        support[column] = pd.to_numeric(support[column], errors="coerce")
        if (
            support[column].isna().any()
            or (support[column] < 0).any()
            or (support[column] % 1 != 0).any()
        ):
            raise ResultsContractError(f"invalid action support count: {column}")
    split_counts = []
    for value in support["split_counts"]:
        try:
            if isinstance(value, str):
                try:
                    parsed = json.loads(value)
                except json.JSONDecodeError:
                    parsed = ast.literal_eval(value)
            else:
                parsed = value
        except (ValueError, SyntaxError) as exc:
            raise ResultsContractError("invalid action-support split_counts JSON") from exc
        if not isinstance(parsed, dict) or not {"train", "validation", "control"} <= set(parsed):
            raise ResultsContractError("action-support split_counts lacks role counts")
        if any(
            isinstance(parsed[key], bool)
            or not isinstance(parsed[key], (int, float))
            or int(parsed[key]) != parsed[key]
            or parsed[key] < 0
            for key in ("train", "validation", "control")
        ):
            raise ResultsContractError("action-support split_counts contains invalid values")
        split_counts.append({
            key: int(parsed[key]) for key in ("train", "validation", "control")
        })
    support["split_counts_parsed"] = split_counts
    return support


def _support_summary(support: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for _, row in support.sort_values(
        ["service", "direction", "from_replicas", "to_replicas"]
    ).iterrows():
        roles = row["split_counts_parsed"]
        rows.append({
            "service": str(row["service"]),
            "from_replicas": int(row["from_replicas"]),
            "to_replicas": int(row["to_replicas"]),
            "direction": str(row["direction"]),
            "service_command_events": int(row["service_command_events"]),
            "action_group_count": int(row["action_group_count"]),
            "execution_count": int(row["execution_count"]),
            "workload_trace_group_count": int(row["workload_trace_group_count"]),
            "joint_action_group_count": int(row["joint_action_group_count"]),
            "primary_train_plus_historical_validation_execution_counts": (
                roles["train"] + roles["validation"]
            ),
            "control_execution_count": roles["control"],
            "definitive_budget_violation_observable": str(
                row["definitive_budget_violation_observable"]
            ).strip().lower() == "true",
            "budget_validity": str(row["budget_validity"]),
            "count_interpretation": (
                "Command/action group gộp study và CONTROL; split_counts chỉ đếm "
                "execution theo split, không tách được số command theo role. Không "
                "số nào là cỡ mẫu can thiệp độc lập"
            ),
        })
    return rows


def _matched_effect_summary(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty and len(frame.columns) == 0:
        return []
    _require_columns(
        frame,
        ("service", "delta_replicas", "effect_sign_match", "workload_trace_group"),
        "matched_effect_signs.csv",
    )
    selected = frame.copy()
    if selected.empty:
        return []
    if selected[["service", "delta_replicas", "workload_trace_group"]].isna().any().any():
        raise ResultsContractError("matched effects contain missing identity or delta")
    if not pd.to_numeric(selected["delta_replicas"], errors="coerce").isin((-1, 1)).all():
        raise ResultsContractError("matched effects require one-step actions")
    matches = selected["effect_sign_match"].dropna().astype(str).str.lower()
    if not matches.isin(("true", "false")).all():
        raise ResultsContractError("matched effect_sign_match must be boolean or missing")
    selected["direction"] = np.where(
        pd.to_numeric(selected["delta_replicas"], errors="coerce") > 0,
        "up",
        np.where(
            pd.to_numeric(selected["delta_replicas"], errors="coerce") < 0,
            "down",
            "zero_or_missing",
        ),
    )
    values = selected["effect_sign_match"].astype(str).str.strip().str.lower()
    selected["scored"] = values.isin(("true", "false"))
    selected["matched"] = values.eq("true")
    rows = []
    for keys, group in selected.groupby(["service", "direction"], dropna=False, sort=True):
        scored = group[group["scored"]]
        rows.append({
            "service": keys[0],
            "direction": keys[1],
            "matched_rows": int(len(group)),
            "sign_scored_rows": int(len(scored)),
            "sign_agreement_count": int(scored["matched"].sum()),
            "sign_agreement_fraction": (
                float(scored["matched"].mean()) if len(scored) else None
            ),
            "interpretation": "Đồng thuận hướng trên factual ghép cặp; không phải quan hệ nhân quả ngẫu nhiên hóa",
        })
    return rows


def _model_contribution_summary(paired: pd.DataFrame) -> list[dict[str, Any]]:
    keys = ["target_id", "service", "evaluation_cohort"]
    result = []
    for identity, selected in paired.groupby(keys, dropna=False, sort=True):
        record = dict(zip(keys, identity))
        record["trace_group_count"] = int(selected["workload_trace_group"].nunique())
        for label, column in (
            ("load_history_direct_vs_persistence_delta_mae",
             "delta_mae_load_history_minus_persistence"),
            ("action_residual_vs_load_direct_delta_mae",
             "delta_mae_action_response_minus_load_history"),
            ("combined_action_model_vs_persistence_delta_mae",
             "delta_mae_action_response_minus_persistence"),
        ):
            values = pd.to_numeric(selected[column], errors="coerce").dropna().to_numpy(float)
            record[label] = float(np.mean(values)) if len(values) else None
            record[label + "_trace_group_q10"] = (
                float(np.quantile(values, 0.10)) if len(values) else None
            )
            record[label + "_trace_group_q90"] = (
                float(np.quantile(values, 0.90)) if len(values) else None
            )
        result.append(record)
    return result


def analyze_results(
    results_path: str | Path,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    bundle = ResultBundle(results_path)
    temporary_output = None
    try:
        exported, report = _verify_metadata(bundle)
        predictions = _validate_predictions(
            bundle.read_csv("out_of_fold_predictions.csv")
        )
        support = _validate_support(
            bundle.read_csv("action_support_by_service.csv")
        )
        uncertainty = bundle.read_csv("action_vs_load_uncertainty.csv")
        _require_columns(
            uncertainty, UNCERTAINTY_COLUMNS, "action_vs_load_uncertainty.csv"
        )
        if bundle.archive is not None:
            archive_hash = _sha256_file(bundle.path)
        else:
            archive_hash = None

        paired = _paired_error_table(predictions)
        lookup = _lookup_coverage(predictions)
        physical = _physical_domain(predictions)
        matched = bundle.read_csv("matched_effect_signs.csv", allow_empty=True)
        matched_summary = _matched_effect_summary(matched)
        effect_report = report.get("action_effect_sign", {})
        if effect_report.get("matched_rows") != len(matched):
            raise ResultsContractError("matched effect count differs from dynamics report")
        if "sign_scored_rows" in effect_report:
            scored = int(matched["effect_sign_match"].notna().sum()) if len(matched) else 0
            if effect_report["sign_scored_rows"] != scored:
                raise ResultsContractError("matched effect sign count differs from dynamics report")
        report_data = {
            "schema": "expanded-dynamics-results-analysis-v1",
            "input": {
                "path": str(bundle.path.resolve()),
                "archive_sha256": archive_hash,
                "kaggle_export_status": exported["mandatory_status"],
            },
            "development_scope": {
                "primary_fit_population": report.get("primary_fit_population"),
                "primary_execution_count": report.get("primary_execution_count"),
                "primary_trace_group_count": report.get("primary_trace_group_count"),
                "historical_validation_is_independent_confirmation": False,
                "sealed_TEST_opened": False,
            },
            "paired_error_by_trace_group": {
                "rows": paired.to_dict(orient="records"),
                "delta_definition": "MAE mô hình challenger trừ baseline; giá trị âm có lợi cho challenger",
                "unit": "Workload trace group, không phải từng dòng telemetry",
            },
            "model_contribution": {
                "by_target_service_cohort": _model_contribution_summary(paired),
                "interpretation": {
                    "load_history_direct_vs_persistence": (
                        "Baseline load/history trừ persistence"
                    ),
                    "action_residual_vs_load_direct": (
                        "Khác cả mục tiêu direct/residual lẫn đặc trưng action; "
                        "không được quy chênh lệch riêng cho action"
                    ),
                    "sign": "Delta MAE âm có lợi cho mô hình đứng trước trong phép trừ",
                    "uncertainty": (
                        "Quantile mô tả biến thiên giữa trace group; dùng bảng "
                        "cluster-bootstrap cho khoảng mô tả đã đăng ký"
                    ),
                },
            },
            "action_support_by_service": _support_summary(support),
            "case_coverage": {
                cohort: {
                    "sample_count": int(
                        predictions.loc[
                            predictions["evaluation_cohort"] == cohort,
                            ["target_id", "service", "sample_id"],
                        ].drop_duplicates().shape[0]
                    ),
                    "trace_group_count": int(
                        predictions.loc[
                            predictions["evaluation_cohort"] == cohort,
                            "workload_trace_group",
                        ].nunique()
                    ),
                }
                for cohort in sorted(predictions["evaluation_cohort"].unique())
            },
            "lookup_coverage": lookup.to_dict(orient="records"),
            "physical_domain_diagnostics": physical.to_dict(orient="records"),
            "action_information": {
                "conditional_zeroed_action_effect": _zeroed_action_contrast(predictions),
                "matched_effect_signs": matched_summary,
                "uncertainty_rows": uncertainty.astype(object).where(
                    pd.notna(uncertainty), None
                ).to_dict(orient="records"),
                "limitations": [
                    "Đối chiếu action feature bằng 0 chỉ là chẩn đoán mô hình, không phải hiệu ứng nhân quả",
                    "Action feature backend gộp nhóm service và có thể mất định danh event",
                    "VALIDATION lịch sử là bằng chứng fitting/phát triển, không phải xác nhận độc lập",
                    "Số execution và command không phải cỡ mẫu can thiệp độc lập",
                ],
            },
            "rollout": {
                "diagnostics": bundle.read_json("rollout_diagnostics.json"),
                "authorization": "Chỉ phân tích factual OOF; không cấp quyền conditional/autonomous rollout",
            },
            "provenance": {
                "dynamics_report_schema": report.get("schema"),
                "source_panel_manifest_sha256": report.get("source_panel_manifest_sha256"),
                "PPO_training": False,
                "sealed_TEST_opened": False,
            },
        }
        if output_dir is not None:
            destination = Path(output_dir)
            if destination.exists():
                raise FileExistsError(
                    f"refusing to overwrite existing analysis output: {destination}"
                )
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary_output = Path(
                tempfile.mkdtemp(
                    prefix=destination.name + ".tmp-",
                    dir=str(destination.parent),
                )
            )
            (temporary_output / "analysis_report.json").write_text(
                json.dumps(report_data, indent=2, sort_keys=True, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            paired.to_csv(temporary_output / "paired_errors_by_trace_group.csv", index=False)
            lookup.to_csv(temporary_output / "lookup_coverage.csv", index=False)
            physical.to_csv(
                temporary_output / "physical_domain_violations.csv", index=False
            )
            temporary_output.replace(destination)
            temporary_output = None
        return report_data
    finally:
        bundle.close()
        if temporary_output is not None and temporary_output.exists():
            shutil.rmtree(temporary_output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, help="Kaggle ZIP or extracted results directory")
    parser.add_argument("--output", help="new directory for analysis JSON and CSV summaries")
    args = parser.parse_args(argv)
    result = analyze_results(args.results, args.output)
    print(json.dumps({
        "schema": result["schema"],
        "input": result["input"],
        "output": str(Path(args.output).resolve()) if args.output else None,
        "primary_fit_population": result["development_scope"]["primary_fit_population"],
        "trace_group_rows": len(result["paired_error_by_trace_group"]["rows"]),
        "PPO_training": False,
        "sealed_TEST_opened": False,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
