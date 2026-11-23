#!/usr/bin/env python3
"""Verify frozen GAT-GRU inference on D1 TRAIN raw inputs without fitting."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = ROOT / "artifacts" / "gatgru" / "v05_selected_features_final"
D1_ROOT = Path(os.environ.get(
    "KAGGLE_D1_CAMPAIGN_ROOT",
    ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync",
))
CODE_ROOT = Path(os.environ.get(
    "KAGGLE_GATGRU_CODE_ROOT",
    ROOT / "modeling-common" if (ROOT / "modeling-common").is_dir() else ROOT,
))
CHECKPOINT_PATH = Path(os.environ.get(
    "KAGGLE_GATGRU_CHECKPOINT",
    ARTIFACT_ROOT / "gatgru_selected_model_seed_4.pt",
))
if os.environ.get("KAGGLE_GATGRU_GRAPH_METADATA"):
    GRAPH_METADATA_PATH = Path(os.environ["KAGGLE_GATGRU_GRAPH_METADATA"])
else:
    _graph_candidates = (
        ROOT / "configs" / "gatgru" / "graph_metadata.json",
        CODE_ROOT / "graph_metadata.json",
    )
    GRAPH_METADATA_PATH = next(
        (path for path in _graph_candidates if path.is_file()),
        _graph_candidates[0],
    )
sys.path.insert(0, str(CODE_ROOT))

import forecast_data as fd  # noqa: E402
from gatgru_inference import GATGRUPredictor  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_candidate_inputs(candidate: dict) -> dict[str, str]:
    if candidate.get("p2_outcomes_used") is not False:
        raise ValueError("the frozen candidate must declare p2_outcomes_used=false")
    expected_files = candidate.get("files")
    if not isinstance(expected_files, dict):
        raise ValueError("candidate source hashes are missing")
    required = (
        "modeling-common/gatgru_inference.py",
        "modeling-common/forecast_data.py",
        "modeling-common/forecast_torch.py",
        "modeling-common/gatgru_measurement_adapter.py",
        "configs/gatgru/graph_metadata.json",
        "artifacts/gatgru/v05_selected_features_final/gatgru_selected_model_seed_4.pt",
    )
    actual = {}
    for relative in required:
        if relative.startswith("modeling-common/"):
            path = CODE_ROOT / Path(relative).name
        elif relative == "configs/gatgru/graph_metadata.json":
            path = GRAPH_METADATA_PATH
        elif relative == "artifacts/gatgru/v05_selected_features_final/gatgru_selected_model_seed_4.pt":
            path = CHECKPOINT_PATH
        else:
            path = ROOT / relative
        expected = expected_files.get(relative)
        if expected is None or not path.is_file():
            raise ValueError(f"candidate does not bind required inference input: {relative}")
        digest = sha256_file(path)
        if digest.lower() != str(expected).lower():
            raise ValueError(f"frozen candidate hash mismatch: {relative}")
        actual[relative] = digest
    return actual


def load_d1_train_runs(manifest_path: Path) -> tuple[list[dict], list[dict]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    executions = [
        row for row in manifest.get("executions", [])
        if row.get("split") == "train" and row.get("role") == "study"
    ]
    if len(executions) != 11 or len({row.get("cell_id") for row in executions}) != 11:
        raise ValueError("expected exactly 11 unique D1 TRAIN study executions")
    runs = []
    provenance = []
    for entry in executions:
        run_id = entry["cell_id"]
        folder = D1_ROOT / run_id
        meta_path = folder / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if (
            meta.get("run_id") != run_id
            or meta.get("profiling", {}).get("split") != "train"
            or meta.get("profiling", {}).get("role") != "study"
            or meta.get("scenario") != entry.get("scenario")
        ):
            raise PermissionError(f"{run_id} does not match the D1 TRAIN manifest")
        inputs = {
            "meta.json": meta_path,
            "node_metrics.csv": folder / "node_metrics.csv",
            "service_metrics.csv": folder / "service_metrics.csv",
            "edge_metrics.csv": folder / "edge_metrics.csv",
            "locust_stats_history.csv": folder / "locust_stats_history.csv",
            "collect_report.json": folder / "collect_report.json",
        }
        missing = [str(path) for path in inputs.values() if not path.is_file()]
        if missing:
            raise FileNotFoundError("missing D1 TRAIN model inputs: " + ", ".join(missing))
        runs.append({
            "key": f"d1_train/{entry['scenario']}/{run_id}",
            "source": "D1_TRAIN",
            "scenario": entry["scenario"],
            "run_id": run_id,
            "dir": folder,
            "meta": meta,
            "node": pd.read_csv(inputs["node_metrics.csv"]),
            "svc": pd.read_csv(inputs["service_metrics.csv"]),
            "edge": pd.read_csv(inputs["edge_metrics.csv"]),
            "locust": pd.read_csv(inputs["locust_stats_history.csv"]),
            "report": json.loads(inputs["collect_report.json"].read_text(encoding="utf-8")),
        })
        provenance.append({
            "run_id": run_id,
            "scenario": entry["scenario"],
            "split": "TRAIN",
            "raw_input_sha256": {
                name: sha256_file(path) for name, path in inputs.items()
            },
        })
    return runs, provenance


def build_raw_windows(
    runs: list[dict],
    predictor: GATGRUPredictor,
) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    node_indices = [
        fd.NF.index(name) for name in predictor.meta["node_features"]
    ]
    edge_indices = [
        fd.EF.index(name) for name in predictor.meta["edge_features"]
    ]
    node_windows = []
    edge_windows = []
    identities = []
    for run in runs:
        node, edge, _, _ = fd.build_run_arrays(
            run, fd.STATIC_EDGES, correct_coverage=False
        )
        if len(node) < predictor.window:
            raise ValueError(f"{run['run_id']} has insufficient history")
        for start in range(len(node) - predictor.window + 1):
            node_windows.append(
                node[start : start + predictor.window, :, node_indices]
            )
            edge_windows.append(
                edge[start : start + predictor.window, :, edge_indices]
            )
            identities.append({
                "run_id": run["run_id"],
                "scenario": run["scenario"],
                "window_start_after_warmup": start,
            })
    return (
        np.asarray(node_windows, dtype=np.float32),
        np.asarray(edge_windows, dtype=np.float32),
        identities,
    )


def evaluate() -> dict:
    candidate_path = ROOT / "research" / "p2" / "twin_candidate_v11_10.json"
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    source_hashes = verify_candidate_inputs(candidate)
    graph_metadata = json.loads(GRAPH_METADATA_PATH.read_text(encoding="utf-8"))
    edges = [tuple(edge) for edge in graph_metadata["edges"]]
    if edges != [tuple(edge) for edge in fd.STATIC_EDGES]:
        raise ValueError("graph metadata differs from the frozen forecast graph")
    predictor = GATGRUPredictor(CHECKPOINT_PATH, edges_named=edges, device="cpu")
    runs, run_provenance = load_d1_train_runs(
        D1_ROOT / "campaign_order.json"
    )
    fd.prepare_runs(runs)
    raw_node, raw_edge, identities = build_raw_windows(runs, predictor)
    if (
        raw_node.shape[2] != len(predictor.meta["services"])
        or raw_edge.shape[2] != len(edges)
        or raw_node.shape[1] != predictor.window
        or raw_edge.shape[1] != predictor.window
    ):
        raise ValueError("D1 TRAIN raw windows violate the checkpoint shape contract")
    scaled = predictor.predict_scaled(raw_node, raw_edge)
    native = predictor.predict(raw_node, raw_edge)
    reconstructed = fd.invert_scaler(scaled, predictor.meta["scalers"]["target"])
    expected_shape = (
        len(identities),
        predictor.horizon,
        len(predictor.meta["services"]),
        len(predictor.meta["targets"]),
    )
    if native.shape != expected_shape:
        raise ValueError(f"unexpected forecast shape: {native.shape} != {expected_shape}")
    if not np.isfinite(native).all():
        raise ValueError("GAT-GRU produced non-finite forecast values")
    if not np.allclose(native, reconstructed, rtol=1e-6, atol=1e-6):
        raise ValueError("native-unit forecast differs from one target inverse-scaling")
    prediction_summary = {}
    for target_index, target in enumerate(predictor.meta["targets"]):
        values = native[..., target_index]
        prediction_summary[target] = {
            "min": float(values.min()),
            "max": float(values.max()),
            "negative_count": int(np.count_nonzero(values < 0)),
            "total_count": int(values.size),
            "negative_physical_values_observed": bool(np.any(values < 0)),
        }
    return {
        "schema": "gatgru-d1-train-inference-contract-v1",
        "candidate": candidate.get("candidate"),
        "candidate_frozen_epoch": candidate.get("frozen_epoch"),
        "candidate_p2_outcomes_used": candidate.get("p2_outcomes_used"),
        "checkpoint_seed": 4,
        "checkpoint_sha256": sha256_file(CHECKPOINT_PATH),
        "source_hashes_verified_against_frozen_candidate": source_hashes,
        "data_policy": {
            "source": "D1 TRAIN study raw inputs only",
            "run_count": len(runs),
            "window_count": len(identities),
            "D1_validation_read": False,
            "D1_test_read": False,
            "P2_outcomes_read": False,
            "model_fit_or_scaler_refit": False,
            "operational_to_sampled_bridge_applied": False,
        },
        "checkpoint_contract": {
            "services": predictor.meta["services"],
            "node_features": predictor.meta["node_features"],
            "edge_features": predictor.meta["edge_features"],
            "targets": predictor.meta["targets"],
            "input_window_steps": predictor.window,
            "output_horizon_steps": predictor.horizon,
            "step_sec": fd.STEP_SEC,
            "graph_edge_count": len(edges),
        },
        "runtime_contract": {
            "raw_node_shape": list(raw_node.shape),
            "raw_edge_shape": list(raw_edge.shape),
            "native_output_shape": list(native.shape),
            "all_outputs_finite": True,
            "single_target_inverse_scaling_verified": True,
            "raw_units": (
                "sampled server-span features and Prometheus resource features; "
                "the provisional operational-rate bridge was not applied"
            ),
        },
        "native_output_ranges": prediction_summary,
        "raw_d1_train_provenance": run_provenance,
        "interpretation": (
            "Inference shape, service/feature order, finite values, and scaler "
            "round-trip were verified. Negative rate/CPU forecasts remain "
            "physically invalid and are not clipped or authorized for control use."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research" / "gatgru_d1_train_inference_contract.json",
    )
    args = parser.parse_args(argv)
    payload = evaluate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(json.dumps({
        "output": str(args.output),
        "d1_train_runs": payload["data_policy"]["run_count"],
        "windows": payload["data_policy"]["window_count"],
        "forecast_ranges": payload["native_output_ranges"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
