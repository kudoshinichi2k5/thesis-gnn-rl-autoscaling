#!/usr/bin/env python3
"""Evaluate the frozen GAT-GRU on aligned D1 TRAIN future labels."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modeling-common"))

import forecast_data as fd  # noqa: E402
from gatgru_inference import GATGRUPredictor  # noqa: E402
from gatgru_inference_projection import SCHEMA as PROJECTION_SCHEMA  # noqa: E402
from gatgru_inference_projection import project_nonnegative  # noqa: E402
from research.verify_gatgru_d1_train_inference import (  # noqa: E402
    CHECKPOINT_PATH,
    D1_ROOT,
    GRAPH_METADATA_PATH,
    load_d1_train_runs,
    sha256_file,
    verify_candidate_inputs,
)


REPORT_SCHEMA = "gatgru-d1-train-aligned-forecast-evaluation-v1"
UNTRACED_SERVICE = "redis-cart"
NEGATIVE_TOLERANCE = {"rps_in": 0.1, "cpu_cores": 0.01}


def build_aligned_windows(runs: list[dict], predictor: GATGRUPredictor) -> tuple:
    node_indices = [
        fd.NF.index(name) for name in predictor.meta["node_features"]
    ]
    edge_indices = [
        fd.EF.index(name) for name in predictor.meta["edge_features"]
    ]
    target_indices = [fd.NF.index(name) for name in predictor.meta["targets"]]
    node_windows, edge_windows, all_targets, persistence, identities = [], [], [], [], []
    for run in runs:
        node, edge, _, _ = fd.build_run_arrays(
            run, fd.STATIC_EDGES, correct_coverage=False
        )
        grid = run["node"].groupby(["t", "service"])["cpu_cores"].mean()
        start = fd.WARMUP_DROP
        stop = len(node) - predictor.window - predictor.horizon + 1
        if stop <= 0:
            raise ValueError(f"{run['run_id']} has no complete future-label windows")
        for offset in range(stop):
            first_target = offset + predictor.window
            last_target = first_target + predictor.horizon
            raw_ticks = range(start + first_target, start + last_target)
            if any(
                (tick, service) not in grid.index or not np.isfinite(grid.loc[(tick, service)])
                for tick in raw_ticks for service in fd.SERVICES
            ):
                raise ValueError(f"{run['run_id']} has missing future CPU telemetry")
            node_windows.append(node[offset:offset + predictor.window, :, node_indices])
            edge_windows.append(edge[offset:offset + predictor.window, :, edge_indices])
            all_targets.append(np.take(
                node[first_target:last_target], target_indices, axis=2
            ))
            persistence.append(np.take(
                node[offset + predictor.window - 1], target_indices, axis=1
            ))
            identities.append({
                "run_id": run["run_id"],
                "scenario": run["scenario"],
                "window_start_after_warmup": offset,
            })
    return (
        np.asarray(node_windows, dtype=np.float32),
        np.asarray(edge_windows, dtype=np.float32),
        np.asarray(all_targets, dtype=np.float32),
        np.asarray(persistence, dtype=np.float32),
        identities,
    )


def score(prediction: np.ndarray, actual: np.ndarray) -> dict:
    error = prediction.astype(np.float64) - actual.astype(np.float64)
    return {
        "mae": float(np.mean(np.abs(error))),
        "rmse": float(np.sqrt(np.mean(np.square(error)))),
        "bias": float(np.mean(error)),
    }


def group_rows(
    raw: np.ndarray,
    projected: np.ndarray,
    actual: np.ndarray,
    persistence: np.ndarray,
    identities: list[dict],
    predictor: GATGRUPredictor,
) -> dict[str, list[dict]]:
    services = predictor.meta["services"]
    targets = predictor.meta["targets"]
    groupings = {
        "all_d1_train_executions": lambda _: "D1_TRAIN",
        "by_workload": lambda identity: identity["scenario"],
        "by_execution": lambda identity: identity["run_id"],
    }
    output = {}
    for name, category in groupings.items():
        rows = []
        categories = sorted({category(identity) for identity in identities})
        for target_index, target in enumerate(targets):
            tolerance = NEGATIVE_TOLERANCE[target]
            for horizon_index in range(predictor.horizon):
                for service_index, service in enumerate(services):
                    if target == "rps_in" and service == UNTRACED_SERVICE:
                        continue
                    for label in categories:
                        selected = np.asarray([
                            category(identity) == label for identity in identities
                        ])
                        values = raw[selected, horizon_index, service_index, target_index]
                        truth = actual[selected, horizon_index, service_index, target_index]
                        bounded = projected[selected, horizon_index, service_index, target_index]
                        persistence_values = persistence[
                            selected, service_index, target_index
                        ]
                        negative = values < 0
                        negative_magnitude = np.abs(values[negative])
                        rows.append({
                            "group": label,
                            "target": target,
                            "service": service,
                            "horizon_sec": (horizon_index + 1) * fd.STEP_SEC,
                            "sample_count": int(values.size),
                            "raw": score(values, truth),
                            "nonnegative_projection": score(bounded, truth),
                            "persistence": score(persistence_values, truth),
                            "raw_negative_count": int(np.count_nonzero(negative)),
                            "raw_negative_fraction": float(np.mean(negative)),
                            "raw_min": float(np.min(values)),
                            "negative_magnitude_mean": (
                                float(np.mean(negative_magnitude))
                                if negative_magnitude.size else 0.0
                            ),
                            "negative_magnitude_max": (
                                float(np.max(negative_magnitude))
                                if negative_magnitude.size else 0.0
                            ),
                            "negative_magnitude_over_tolerance_count": int(
                                np.count_nonzero(negative_magnitude > tolerance)
                            ),
                            "negative_magnitude_tolerance": tolerance,
                        })
        output[name] = rows
    return output


def evaluate() -> tuple[dict, dict]:
    started = time.perf_counter()
    candidate_path = ROOT / "research" / "p2" / "twin_candidate_v11_10.json"
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    source_hashes = verify_candidate_inputs(candidate)
    graph_metadata = json.loads(GRAPH_METADATA_PATH.read_text(encoding="utf-8"))
    edges = [tuple(edge) for edge in graph_metadata["edges"]]
    runs, provenance = load_d1_train_runs(D1_ROOT / "campaign_order.json")
    fd.prepare_runs(runs)
    for run in runs:
        report = run["report"]
        expected_traced = set(fd.SERVICES) - {UNTRACED_SERVICE}
        if (
            set(report.get("jaeger_services", {})) != expected_traced
            or report.get("jaeger_failed_queries")
            or report.get("jaeger_truncated_windows", 0)
        ):
            raise ValueError(f"{run['run_id']} has incomplete Jaeger query coverage")
        if float(run["meta"]["trace_sampling_percentage"]) != 10.0:
            raise ValueError(f"{run['run_id']} trace sampling differs from 10%")
        node = run["node"]
        cpu_coverage = node.dropna(subset=["cpu_cores"]).groupby(
            ["t", "service"]
        ).ngroups
        required_ticks = run["T"] * len(fd.SERVICES)
        if cpu_coverage != required_ticks:
            raise ValueError(f"{run['run_id']} CPU target telemetry is incomplete")

    predictor = GATGRUPredictor(
        CHECKPOINT_PATH,
        edges_named=edges,
        device="cpu",
    )
    node_features, edge_features, actual, persistence, identities = (
        build_aligned_windows(runs, predictor)
    )
    if node_features.shape[0] != len(identities) or actual.shape[0] != len(identities):
        raise ValueError("forecast and future-label populations differ")
    infer_started = time.perf_counter()
    raw = predictor.predict(node_features, edge_features)
    inference_seconds = time.perf_counter() - infer_started
    projected_result = project_nonnegative(raw, predictor.meta["targets"])
    projected = projected_result["projected_predictions"]
    raw_eval = raw
    projected_eval = projected
    array_bundle = {
        "raw_predictions": raw_eval,
        "nonnegative_projected_predictions": projected_eval,
        "actual_future_targets": actual,
        "persistence_predictions": persistence,
        "run_id": np.asarray([item["run_id"] for item in identities]),
        "scenario": np.asarray([item["scenario"] for item in identities]),
        "window_start_after_warmup": np.asarray([
            item["window_start_after_warmup"] for item in identities
        ], dtype=np.int32),
        "services": np.asarray(predictor.meta["services"]),
        "targets": np.asarray(predictor.meta["targets"]),
        "horizon_sec": np.arange(1, predictor.horizon + 1, dtype=np.int32) * fd.STEP_SEC,
    }
    scores = group_rows(
        raw_eval, projected_eval, actual, persistence, identities[:len(actual)], predictor
    )
    horizons_of_interest = [30, 60]
    selected_rows = [
        row for row in scores["all_d1_train_executions"]
        if row["horizon_sec"] in horizons_of_interest
    ]
    report = {
        "schema": REPORT_SCHEMA,
        "candidate": candidate.get("candidate"),
        "candidate_p2_outcomes_used": candidate.get("p2_outcomes_used"),
        "checkpoint_sha256": sha256_file(
            CHECKPOINT_PATH
        ),
        "candidate_source_hashes_verified": source_hashes,
        "data_policy": {
            "source": "D1 TRAIN study executions only",
            "run_count": len(runs),
            "forecast_windows_with_complete_future_labels": len(actual),
            "sealed_validation_or_test_opened": False,
            "p2_outcomes_read": False,
            "model_weights_or_scalers_modified": False,
            "evaluation_status": "development-domain-transfer diagnostic, not independent test",
        },
        "target_and_timing_contract": {
            "input_history_sec": predictor.window * fd.STEP_SEC,
            "forecast_horizon_sec": predictor.horizon * fd.STEP_SEC,
            "labels": {
                "rps_in": (
                    "10%-sampled Jaeger inbound server-span counts per second; "
                    "zero when successful, complete queries returned no sampled spans"
                ),
                "cpu_cores": "Prometheus service CPU cores at future 10-second grid points",
            },
            "rps_in_excluded_service": {
                "service": UNTRACED_SERVICE,
                "reason": "Redis is plain TCP and is not an Envoy/Jaeger traced service.",
            },
            "query_and_cpu_coverage": (
                "All ten traced Jaeger services queried with no failed/truncated windows; "
                "CPU telemetry complete for every service/timestep in D1 TRAIN."
            ),
            "sampling_percentage": 10,
            "target_availability_note": (
                "Forecasting sampled server spans is not forecasting unsampled client "
                "operation starts; no universal span-to-operation conversion is applied."
            ),
        },
        "negative_output_diagnosis": {
            "inverse_scaling_round_trip_verified_by_existing_evaluator": True,
            "checkpoint_feature_and_target_order_verified": True,
            "output_head": "unconstrained linear layer in scaled target space",
            "mechanism": (
                "The linear head can emit scaled target values that invert through "
                "log1p/expm1 to negative native values; not an observed inverse-order "
                "or scaler-round-trip defect."
            ),
            "distribution_shift_or_model_error": (
                "Cannot be excluded as a contributor; this D1 TRAIN transfer evaluation "
                "tests accuracy but does not identify the cause of each negative."
            ),
        },
        "projection_boundary": {
            "schema": PROJECTION_SCHEMA,
            "preserves_raw_outputs": True,
            "projection": "elementwise max(raw, 0), separately returned",
            "interpretation": (
                "Enforces only physical non-negativity. It is not a calibrated forecast, "
                "does not cap CPU at an unverified per-service limit, and does not imply "
                "improved accuracy."
            ),
        },
        "evaluation": {
            "metrics_by_target_service_horizon_execution_workload": scores,
            "all_execution_pooled_horizons_30s_60s": selected_rows,
            "persistence": (
                "Repeats the last observed target value in the input window across all "
                "future horizons; scored on exactly the same aligned target population."
            ),
            "overlap_warning": (
                "Sliding windows overlap and are not independent; report per-execution "
                "results, not window-count-based confidence intervals."
            ),
        },
        "runtime": {
            "cpu_inference_seconds": inference_seconds,
            "total_evaluation_seconds": time.perf_counter() - started,
        },
        "raw_inputs": provenance,
    }
    return report, array_bundle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research" / "gatgru_d1_train_forecast_eval.json",
    )
    parser.add_argument(
        "--arrays-output",
        type=Path,
        default=ROOT / "research" / "gatgru_d1_train_forecast_arrays.npz",
    )
    args = parser.parse_args(argv)
    if args.output.exists() or args.arrays_output.exists():
        raise FileExistsError("refusing to overwrite forecast evaluation artifacts")
    report, arrays = evaluate()
    args.arrays_output.parent.mkdir(parents=True, exist_ok=True)
    with args.arrays_output.open("xb") as stream:
        np.savez_compressed(stream, **arrays)
    report["forecast_arrays"] = {
        "path": args.arrays_output.name,
        "sha256": sha256_file(args.arrays_output),
        "keys": sorted(arrays),
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(json.dumps({
        "report": str(args.output),
        "arrays": str(args.arrays_output),
        "windows": report["data_policy"]["forecast_windows_with_complete_future_labels"],
        "p30_p60_rows": len(report["evaluation"]["all_execution_pooled_horizons_30s_60s"]),
        "runtime_sec": report["runtime"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
