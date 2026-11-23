#!/usr/bin/env python3
"""Compare frozen GAT-GRU measurement domains using D0/D1 TRAIN evidence only."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modeling-common"))

import forecast_data as fd  # noqa: E402
from gatgru_inference import GATGRUPredictor  # noqa: E402
from research.evaluate_gatgru_d1_train_forecasts import (  # noqa: E402
    build_aligned_windows,
    score,
)
from research.verify_gatgru_d1_train_inference import (  # noqa: E402
    ARTIFACT_ROOT,
    D1_ROOT,
    load_d1_train_runs,
    sha256_file,
    verify_candidate_inputs,
)


D0_ROOT = ROOT / "dataset" / "raw"
D0_SPLITS = ROOT / "dataset" / "splits.json"
CANDIDATE_PATH = ROOT / "research" / "p2" / "twin_candidate_v11_10.json"
CHECKPOINT = ARTIFACT_ROOT / "gatgru_selected_model_seed_4.pt"
NODE_RATE_FEATURES = ("rps_in", "rps_in_delta", "rps_per_replica")
EDGE_RATE_FEATURES = ("call_rate",)
REPORT_PATH = ROOT / "research" / "d0_d1_measurement_domain.json"


def _finite_stats(values: list[np.ndarray]) -> dict:
    data = np.concatenate(values).astype(np.float64)
    data = data[np.isfinite(data)]
    if data.size == 0:
        raise ValueError("cannot summarize an empty feature population")
    return {
        "n": int(data.size),
        "mean": float(np.mean(data)),
        "median": float(np.median(data)),
        "p95": float(np.quantile(data, 0.95)),
        "zero_fraction": float(np.mean(data == 0)),
    }


def _capture_rows(run: dict) -> list[dict]:
    path = run["dir"] / "capture_by_endpoint.csv"
    if not path.is_file():
        raise FileNotFoundError(f"missing executed capture evidence: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [
            row for row in csv.DictReader(stream)
            if row.get("record_type") == "summary"
        ]


def _feature_distributions(
    d0_runs: list[dict],
    d1_runs: list[dict],
    correction_factor: float,
) -> dict:
    node_names = [
        "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
        "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
        "net_tx_kBps", "replicas",
    ]
    edge_names = ["call_rate", "call_ratio", "edge_latency_p95_ms"]

    def collect(runs: list[dict]) -> tuple[dict, dict]:
        nodes = {service: {name: [] for name in node_names} for service in fd.SERVICES}
        edges = {edge: {name: [] for name in edge_names} for edge in fd.STATIC_EDGES}
        for run in runs:
            node, edge, _, _ = fd.build_run_arrays(
                run, fd.STATIC_EDGES, correct_coverage=False
            )
            for service_index, service in enumerate(fd.SERVICES):
                for name in node_names:
                    nodes[service][name].append(node[:, service_index, fd.NF.index(name)])
            for edge_index, edge_key in enumerate(fd.STATIC_EDGES):
                for name in edge_names:
                    edges[edge_key][name].append(edge[:, edge_index, fd.EF.index(name)])
        return nodes, edges

    d0_nodes, d0_edges = collect(d0_runs)
    d1_nodes, d1_edges = collect(d1_runs)
    result = {"node": {}, "edge": {}}
    for service in fd.SERVICES:
        result["node"][service] = {}
        for name in node_names:
            raw = d1_nodes[service][name]
            adjusted = [
                values * correction_factor if name in NODE_RATE_FEATURES else values
                for values in raw
            ]
            result["node"][service][name] = {
                "d0_train": _finite_stats(d0_nodes[service][name]),
                "d1_train_raw": _finite_stats(raw),
                "d1_train_capture_ratio_sensitivity": _finite_stats(adjusted),
            }
    for edge_key in fd.STATIC_EDGES:
        edge_name = f"{edge_key[0]}->{edge_key[1]}"
        result["edge"][edge_name] = {}
        for name in edge_names:
            raw = d1_edges[edge_key][name]
            adjusted = [
                values * correction_factor if name in EDGE_RATE_FEATURES else values
                for values in raw
            ]
            result["edge"][edge_name][name] = {
                "d0_train": _finite_stats(d0_edges[edge_key][name]),
                "d1_train_raw": _finite_stats(raw),
                "d1_train_capture_ratio_sensitivity": _finite_stats(adjusted),
            }
    return result


def _forecast_scores(
    predictor: GATGRUPredictor,
    node_input: np.ndarray,
    edge_input: np.ndarray,
    actual: np.ndarray,
    persistence: np.ndarray,
    identities: list[dict],
    factor: float,
) -> dict:
    node = node_input.copy()
    edge = edge_input.copy()
    labels = actual.copy()
    persist = persistence.copy()
    node_indices = {name: predictor.meta["node_features"].index(name)
                    for name in NODE_RATE_FEATURES
                    if name in predictor.meta["node_features"]}
    edge_indices = {name: predictor.meta["edge_features"].index(name)
                    for name in EDGE_RATE_FEATURES
                    if name in predictor.meta["edge_features"]}
    for name, index in node_indices.items():
        node[..., index] *= factor
    for name, index in edge_indices.items():
        edge[..., index] *= factor
    rps_index = predictor.meta["targets"].index("rps_in")
    labels[..., rps_index] *= factor
    persist[..., rps_index] *= factor

    prediction = predictor.predict(node, edge)
    services = predictor.meta["services"]
    targets = predictor.meta["targets"]
    result = {}
    for target_index, target in enumerate(targets):
        result[target] = {}
        for horizon_sec in (30, 60):
            horizon_index = horizon_sec // fd.STEP_SEC - 1
            service_rows = {}
            for service_index, service in enumerate(services):
                if target == "rps_in" and service == "redis-cart":
                    continue
                values = prediction[:, horizon_index, service_index, target_index]
                truth = labels[:, horizon_index, service_index, target_index]
                baseline = persist[:, service_index, target_index]
                per_run = []
                run_ids = sorted({row["run_id"] for row in identities})
                for run_id in run_ids:
                    selected = np.asarray([row["run_id"] == run_id for row in identities])
                    per_run.append(score(values[selected], truth[selected])["mae"])
                service_rows[service] = {
                    "n": int(values.size),
                    "frozen_gatgru": score(values, truth),
                    "persistence": score(baseline, truth),
                    "gatgru_mae_execution_mean": float(np.mean(per_run)),
                    "gatgru_mae_execution_sd": float(np.std(per_run, ddof=1)),
                }
            all_values = np.concatenate([
                prediction[:, horizon_index, service_index, target_index]
                for service_index, service in enumerate(services)
                if not (target == "rps_in" and service == "redis-cart")
            ])
            all_truth = np.concatenate([
                labels[:, horizon_index, service_index, target_index]
                for service_index, service in enumerate(services)
                if not (target == "rps_in" and service == "redis-cart")
            ])
            all_persist = np.concatenate([
                persist[:, service_index, target_index]
                for service_index, service in enumerate(services)
                if not (target == "rps_in" and service == "redis-cart")
            ])
            result[target][str(horizon_sec)] = {
                "pooled": {
                    "frozen_gatgru": score(all_values, all_truth),
                    "persistence": score(all_persist, all_truth),
                },
                "by_service": service_rows,
            }
    return result


def run() -> dict:
    candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
    source_hashes = verify_candidate_inputs(candidate)
    splits = json.loads(D0_SPLITS.read_text(encoding="utf-8"))
    all_d0_runs = fd.load_runs({"math-load-testing": D0_ROOT})
    current_d0_fingerprint = fd.manifest_fingerprint(fd.run_manifest(all_d0_runs))
    d0_split_labels = splits.get("runs", {})
    d0_train_runs = [run for run in all_d0_runs
                     if d0_split_labels.get(run["key"]) == "train"]
    if len(all_d0_runs) != 32 or len(d0_train_runs) != 24:
        raise ValueError("D0 raw/split population differs from the frozen 32-run contract")

    d0_capture_rows = []
    d0_capture_by_scenario = {}
    for run in d0_train_runs:
        service_rows = run["svc"]
        locust_rows = run["locust"]
        frontend_spans = float(
            service_rows.loc[service_rows["service"].eq("frontend"), "request_count"].sum()
        )
        client_requests = float(locust_rows["Total Request Count"].max())
        if client_requests <= 0:
            raise ValueError(f"{run['run_id']} has no client request denominator")
        d0_capture_rows.append({
            "run_id": run["run_id"],
            "scenario": run["scenario"],
            "frontend_server_spans": int(frontend_spans),
            "locust_http_requests": int(client_requests),
            "span_to_locust_request_ratio": frontend_spans / client_requests,
        })
    for scenario in sorted({run["scenario"] for run in all_d0_runs}):
        rows = [row for row in d0_capture_rows if row["scenario"] == scenario]
        d0_capture_by_scenario[scenario] = {
            "runs": len(rows),
            "pooled_ratio": sum(row["frontend_server_spans"] for row in rows)
            / sum(row["locust_http_requests"] for row in rows),
            "median_run_ratio": float(np.median(
                [row["span_to_locust_request_ratio"] for row in rows]
            )),
            "range_run_ratio": [
                float(min(row["span_to_locust_request_ratio"] for row in rows)),
                float(max(row["span_to_locust_request_ratio"] for row in rows)),
            ],
        }
    d0_pooled_proxy = (
        sum(row["frontend_server_spans"] for row in d0_capture_rows)
        / sum(row["locust_http_requests"] for row in d0_capture_rows)
    )

    d1_runs, provenance = load_d1_train_runs(D1_ROOT / "campaign_order.json")
    fd.prepare_runs(d0_train_runs)
    fd.prepare_runs(d1_runs)
    for run in d1_runs:
        report = run["report"]
        expected = set(fd.SERVICES) - {"redis-cart"}
        if (set(report.get("jaeger_services", {})) != expected
                or report.get("jaeger_failed_queries")
                or report.get("jaeger_truncated_windows", 0)):
            raise ValueError(f"{run['run_id']} failed D1 Jaeger coverage validation")
        if float(run["meta"]["trace_sampling_percentage"]) != 10.0:
            raise ValueError(f"{run['run_id']} does not declare 10% sampling")

    capture_rows = [row for run in d1_runs for row in _capture_rows(run)]
    d1_trials = sum(int(row["client_hops"]) for row in capture_rows)
    d1_frontend_spans = sum(int(row["frontend_spans"]) for row in capture_rows)
    if d1_trials <= 0 or d1_frontend_spans <= 0:
        raise ValueError("D1 TRAIN executed capture evidence is empty")
    d1_capture_ratio = d1_frontend_spans / d1_trials
    sensitivity_factor = d0_pooled_proxy / d1_capture_ratio

    graph_metadata = json.loads(
        (ROOT / "configs" / "gatgru" / "graph_metadata.json").read_text(
            encoding="utf-8"
        )
    )
    predictor = GATGRUPredictor(
        CHECKPOINT,
        edges_named=[tuple(edge) for edge in graph_metadata["edges"]],
        device="cpu",
    )
    node, edge, actual, persistence, identities = build_aligned_windows(d1_runs, predictor)
    if not len(identities) or len(identities) != actual.shape[0]:
        raise ValueError("D1 TRAIN forecast and label populations are not aligned")
    metrics = {
        "raw_d1_observed_units": _forecast_scores(
            predictor, node, edge, actual, persistence, identities, 1.0
        ),
        "d0_capture_ratio_sensitivity_not_adopted": _forecast_scores(
            predictor, node, edge, actual, persistence, identities, sensitivity_factor
        ),
    }

    feature_distributions = _feature_distributions(
        d0_train_runs, d1_runs, sensitivity_factor
    )
    return {
        "schema": "d0-d1-measurement-domain-v1",
        "candidate": candidate.get("candidate"),
        "checkpoint_sha256": sha256_file(CHECKPOINT),
        "candidate_source_hashes_verified": source_hashes,
        "data_policy": {
            "D0_split": "frozen D0 TRAIN labels used descriptively",
            "D0_run_count": len(all_d0_runs),
            "D0_train_run_count": len(d0_train_runs),
            "D1_run_count": len(d1_runs),
            "D1_split": "TRAIN only",
            "D1_validation_or_test_opened": False,
            "P2_outcomes_read": False,
            "model_weights_or_scalers_modified": False,
            "aligned_D1_forecast_windows": len(identities),
        },
        "sampling_contract": {
            "D0_config_history": {
                "git_config_value": (
                    "100% in cluster-setup/istio-tracing.yaml at 5f4880a "
                    "(2026-10-01; before the D0 runs)"
                ),
                "per_run_sampling_metadata": (
                    "absent in all 32 D0 meta.json and trace_meta.json"
                ),
                "raw_trace_ids_available": False,
                "effective_rate_status": (
                    "not exactly identifiable; span-to-Locust-request ratio is a "
                    "population-mismatched capture proxy, not a validated sampling probability"
                ),
                "train_span_to_locust_request_pooled_proxy": d0_pooled_proxy,
                "per_scenario_proxy": d0_capture_by_scenario,
                "per_run_proxy": d0_capture_rows,
                "jaeger_truncated_windows": 0,
            },
            "D1_train": {
                "configured_percentage": 10,
                "capture_trials_client_hops": d1_trials,
                "captured_frontend_spans": d1_frontend_spans,
                "observed_frontend_spans_per_client_hop": d1_capture_ratio,
                "query_coverage": "10/10 traced services per run; zero query failures/truncation",
            },
            "interpretation": (
                "D0's declared 100% setting is not sufficient evidence of effective 100% "
                "sampling. Its aggregate capture proxy is near D1's measured 10%, but "
                "D0 lacks request/trace identity to validate that estimate. Therefore "
                "no 10x correction is justified. The ratio-based sensitivity below is "
                "not adopted as a corrected dataset."
            ),
            "sensitivity_factor_d0_proxy_over_d1_observed": sensitivity_factor,
        },
        "feature_distributions": feature_distributions,
        "forecast_metrics": metrics,
        "d1_run_input_hashes": provenance,
        "d0_current_fingerprint": current_d0_fingerprint,
        "d0_frozen_fingerprint": splits.get("dataset_fingerprint"),
        "d0_fingerprint_matches_frozen_training_data": (
            current_d0_fingerprint == splits.get("dataset_fingerprint")
        ),
        "training_preprocessing": {
            "correct_coverage": False,
            "source": "notebooks/gatgru/preprocess_gatgru.ipynb",
            "rate_transform": "log1p/slog1p, clipped at D0 TRAIN p99.9 then standardized",
            "target_transform": "log1p for rps_in and cpu_cores; D0 TRAIN scaler inverse at inference",
        },
    }


if __name__ == "__main__":
    report = run()
    REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    forecast_summary = {}
    for case, targets in report["forecast_metrics"].items():
        forecast_summary[case] = {
            target: {
                horizon: row["pooled"]
                for horizon, row in horizons.items()
            }
            for target, horizons in targets.items()
        }
    print(json.dumps({
        "report": str(REPORT_PATH),
        "D0_capture_proxy": report["sampling_contract"]["D0_config_history"][
            "train_span_to_locust_request_pooled_proxy"
        ],
        "D1_observed_capture": report["sampling_contract"]["D1_train"][
            "observed_frontend_spans_per_client_hop"
        ],
        "sensitivity_factor": report["sampling_contract"][
            "sensitivity_factor_d0_proxy_over_d1_observed"
        ],
        "forecast_metrics": forecast_summary,
        "D0_fingerprint_matches": report["d0_fingerprint_matches_frozen_training_data"],
    }, indent=2))
