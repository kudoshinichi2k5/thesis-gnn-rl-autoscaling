#!/usr/bin/env python3
"""Execute evidence-backed offline validation without PPO/neural training."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import math
import shutil
import statistics
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np


V6_ZIP_SHA = "2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b"
V6_SIM_SHA = "db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c"
CHECKPOINT_SHA = "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c"
SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
    "redis-cart", "shippingservice",
)
CONTROLLED = tuple(service for service in SERVICES if service != "redis-cart")
EDGES = (
    ("frontend", "productcatalogservice"), ("frontend", "currencyservice"),
    ("frontend", "cartservice"), ("frontend", "recommendationservice"),
    ("frontend", "shippingservice"), ("frontend", "checkoutservice"),
    ("frontend", "adservice"), ("recommendationservice", "productcatalogservice"),
    ("checkoutservice", "paymentservice"), ("checkoutservice", "productcatalogservice"),
    ("checkoutservice", "shippingservice"), ("checkoutservice", "emailservice"),
    ("checkoutservice", "currencyservice"), ("checkoutservice", "cartservice"),
    ("cartservice", "redis-cart"),
)
NODE_FEATURES = (
    "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms", "latency_p95_ms",
    "cpu_cores", "mem_mib", "net_rx_kBps", "net_tx_kBps", "replicas",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def percentile(values, q):
    values = sorted(values)
    if not values:
        return None
    position = (len(values) - 1) * q
    lo = int(math.floor(position))
    hi = int(math.ceil(position))
    if lo == hi:
        return values[lo]
    return values[lo] + (position - lo) * (values[hi] - values[lo])


def verify_and_extract_v6(v6_zip: Path, out: Path) -> dict:
    if sha256(v6_zip) != V6_ZIP_SHA:
        raise ValueError("v6 package SHA mismatch")
    source_root = out / "corrected_source" / "frozen_v6"
    source_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(v6_zip) as archive:
        manifest = json.loads(archive.read("package_manifest.json"))
        if manifest.get("schema") != "kaggle-d1-train-only-package-v6-replay":
            raise ValueError("v6 package schema mismatch")
        if manifest.get("dataset_policy", {}).get("sealed_test_payloads_included") is not False:
            raise ValueError("v6 package does not explicitly exclude sealed TEST")
        members = [name for name in archive.namelist() if name.startswith("modeling-common/")]
        members += ["package_manifest.json", "configs/gatgru/graph_metadata.json"]
        for name in members:
            target = source_root / Path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    simulator = source_root / "modeling-common" / "request_queue_simulator.py"
    if sha256(simulator) != V6_SIM_SHA:
        raise ValueError("extracted v6 simulator SHA mismatch")
    return {
        "package_path": str(v6_zip), "package_sha256": V6_ZIP_SHA,
        "schema": manifest["schema"], "manifest_file_count": len(manifest["files_sha256"]),
        "simulator_path": str(simulator), "simulator_sha256": V6_SIM_SHA,
        "sealed_test_included": False, "source_root": str(source_root),
    }


def source_comparison(repo_root: Path, source_report: dict, out: Path) -> dict:
    frozen = Path(source_report["simulator_path"])
    current = repo_root / "modeling-common" / "request_queue_simulator.py"
    old = current.read_text(encoding="utf-8").splitlines()
    new = frozen.read_text(encoding="utf-8").splitlines()
    import difflib
    diff = list(difflib.unified_diff(old, new, fromfile="repo/66c177", tofile="frozen-v6/db36f4", lineterm=""))
    (out / "source_fingerprints" / "request_queue_simulator_repo_vs_v6.diff").parent.mkdir(parents=True, exist_ok=True)
    (out / "source_fingerprints" / "request_queue_simulator_repo_vs_v6.diff").write_text("\n".join(diff) + "\n", encoding="utf-8")
    text = "\n".join(new)
    return {
        "repo_sha256": sha256(current), "frozen_v6_sha256": sha256(frozen),
        "same_source": sha256(current) == sha256(frozen),
        "diff_lines": len(diff),
        "v6_features_detected": {
            "optional_unbounded_max_replicas": "max_replicas is None" in text,
            "atomic_joint_cpu_request_envelope": "aggregate_cpu_request" in text or "cpu_request_envelope" in text,
            "rejected_request_accounting": "rejected_requests" in text,
            "desired_ready_terminating_state": all(word in text for word in ("desired", "ready", "terminating")),
        },
        "decision": "use frozen v6 db36f4 for every corrective replay; repo 66c177 is not substituted",
    }


def readiness_reconciliation(repo_root: Path, out: Path) -> dict:
    run_id = "2d98c92cf406e07a4533"
    events_path = repo_root / "dataset/digital-twin-calibration-v2-official-v6-2-rsync" / run_id / "capacity_events.jsonl"
    fit = json.loads((repo_root / "artifacts/ppo105d_gd074/D1_READINESS_TRAIN_FIT.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    start = next(event for event in events if event.get("kind") == "start")
    origin = float(start["origin"])
    profile = start["profile"]
    snapshots = sorted((event for event in events if event.get("kind") == "snapshot"), key=lambda e: e["epoch"])
    previous = dict(profile["replicas"])
    rows = []
    for scheduled in profile["schedule"]:
        action_at = int(scheduled["at_sec"])
        target = dict(scheduled["replicas"])
        action_epoch = origin + action_at
        for service in CONTROLLED:
            before, after = int(previous[service]), int(target[service])
            if before == after:
                continue
            direction = "UP" if after > before else "DOWN"
            eligible = [s for s in snapshots if float(s["epoch"]) >= action_epoch]
            first = next((s for s in eligible if int(s["state"][service]["available"]) == after), None)
            if first is None:
                continue
            prior = [s for s in snapshots if action_epoch <= float(s["epoch"]) < float(first["epoch"])]
            lower_epoch = float(prior[-1]["epoch"]) if prior else action_epoch
            lower = max(0.0, lower_epoch - action_epoch)
            upper = float(first["epoch"]) - action_epoch
            midpoint = (lower + upper) / 2.0
            predicted = float(fit["params"][f"{service}:{direction}"]["delay_seconds"])
            rows.append({
                "execution_id": run_id, "service": service, "direction": direction,
                "action_at_sec": action_at, "from_replicas": before, "to_replicas": after,
                "last_not_target_delay_sec": lower, "first_target_delay_sec": upper,
                "interval_midpoint_sec": midpoint, "train_fit_prediction_sec": predicted,
                "abs_error_lower": abs(predicted - lower), "abs_error_upper": abs(predicted - upper),
                "abs_error_midpoint": abs(predicted - midpoint),
            })
        previous = target
    csv_path = out / "readiness" / "readiness_events_recomputed.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    summary = {
        "schema": "readiness-reconciliation-v2", "source": str(events_path),
        "source_sha256": sha256(events_path), "fit_split": "D1_TRAIN",
        "evaluation_split": "D1_VALID", "event_count": len(rows),
        "mae_by_timestamp_convention_seconds": {
            "last_not_target_lower_bound": statistics.mean(r["abs_error_lower"] for r in rows),
            "first_target_upper_bound": statistics.mean(r["abs_error_upper"] for r in rows),
            "interval_midpoint": statistics.mean(r["abs_error_midpoint"] for r in rows),
        },
        "resolution": "The three MAEs differ because they use lower bound, upper bound, or interval midpoint of sampled availability; none is exact Pod Ready/API ACK time.",
        "scientific_use": "interval-censored only; midpoint retained for descriptive comparison",
    }
    dump(out / "readiness" / "readiness_reconciliation.json", summary)
    return summary


def load_replay_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def observation_and_forecast(repo_root: Path, source_report: dict, out: Path) -> dict:
    replay_path = repo_root / "artifacts/local-evidence/replay_full/valid/observation_windows.csv"
    tensor_path = repo_root / "artifacts/ppo105d_gd074/tensors/valid/2d98c92cf406e07a4533.jsonl"
    rows = load_replay_rows(replay_path)
    paired = defaultdict(dict)
    for row in rows:
        if not row.get("real_timestamp"):
            continue
        paired[int(round(float(row["real_timestamp"])))][row["service"]] = row
    real_bins = [json.loads(line) for line in tensor_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    x_real, x_sim, e_real, timestamps = [], [], [], []
    available_pairs = []
    for item in real_bins:
        timestamp = int(round(float(item["timestamp"])))
        if timestamp not in paired or set(paired[timestamp]) != set(SERVICES):
            continue
        real = np.asarray([[0.0 if value is None else float(value) for value in row] for row in item["node"]], dtype=np.float32)
        edges = np.asarray([[0.0 if value is None else float(value) for value in row] for row in item["edge"]], dtype=np.float32)
        sim = real.copy()
        for index, service in enumerate(SERVICES):
            row = paired[timestamp][service]
            rate = float(row["sim_invocations_per_second_NOT_JAEGER"] or 0.0)
            ready = float(row["sim_ready_replicas"] or 0.0)
            sim[index, 0] = rate
            sim[index, 2] = rate / ready if ready > 0 else 0.0
            sim[index, 3] = float(row["sim_stage_p50_ms_NOT_JAEGER"] or 0.0)
            sim[index, 4] = float(row["sim_stage_p95_ms_NOT_JAEGER"] or 0.0)
            if row["sim_cpu_cores_40s"]:
                sim[index, 5] = float(row["sim_cpu_cores_40s"])
            sim[index, 9] = ready
            if row["real_cpu_cores"] and row["sim_cpu_cores_40s"]:
                available_pairs.append((service, "cpu_cores", float(row["real_cpu_cores"]), float(row["sim_cpu_cores_40s"])))
            if row["real_available_replicas"]:
                available_pairs.append((service, "replicas", float(row["real_available_replicas"]), ready))
            if row["real_Jaeger_sampled_span_rate"]:
                available_pairs.append((service, "rate_population_mismatch", float(row["real_Jaeger_sampled_span_rate"]), rate))
        x_real.append(real); x_sim.append(sim); e_real.append(edges); timestamps.append(timestamp)
    x_real, x_sim, e_real = map(np.asarray, (x_real, x_sim, e_real))
    if len(x_real) < 18:
        raise ValueError("not enough aligned bins for frozen inference")
    x_sim[1:, :, 1] = x_sim[1:, :, 0] - x_sim[:-1, :, 0]
    x_sim[0, :, 1] = x_real[0, :, 1]
    windows_real = np.stack([x_real[i-17:i+1] for i in range(17, len(x_real))])
    windows_sim = np.stack([x_sim[i-17:i+1] for i in range(17, len(x_sim))])
    windows_edge = np.stack([e_real[i-17:i+1] for i in range(17, len(e_real))])

    source_root = Path(source_report["source_root"])
    sys.path.insert(0, str(source_root / "modeling-common"))
    gatgru = importlib.import_module("gatgru_inference")
    checkpoint = repo_root / "artifacts/handoffs/gatgru-ppo105d/GATGRU_10X3_CALIBRATION_EVIDENCE/checkpoint/final_gatgru_finetuned.pt"
    if sha256(checkpoint) != CHECKPOINT_SHA:
        raise ValueError("frozen checkpoint SHA mismatch")
    predictor = gatgru.GATGRUPredictor(checkpoint, EDGES, device="cpu")
    real_forecast = predictor.predict(windows_real, windows_edge, batch_size=64)
    sim_forecast = predictor.predict(windows_sim, windows_edge, batch_size=64)
    (out / "forecast").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "forecast" / "paired_forecasts_supported_channel_hybrid.npz",
                       timestamps=np.asarray(timestamps[17:]), real_input_forecast=real_forecast,
                       simulated_supported_channel_forecast=sim_forecast)
    metric_rows = []
    for h_index, horizon in ((2, 30), (5, 60)):
        for s_index, service in enumerate(SERVICES):
            if service == "redis-cart":
                continue
            for target_index, target in enumerate(("rps_in", "cpu_cores")):
                delta = sim_forecast[:, h_index, s_index, target_index] - real_forecast[:, h_index, s_index, target_index]
                metric_rows.append({"service": service, "horizon_s": horizon, "target": target,
                                    "n_windows": len(delta), "mae": float(np.mean(np.abs(delta))),
                                    "rmse": float(np.sqrt(np.mean(delta ** 2))), "bias": float(np.mean(delta))})
    metrics_csv = out / "forecast" / "forecast_output_fidelity.csv"
    metrics_csv.parent.mkdir(parents=True, exist_ok=True)
    with metrics_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(metric_rows[0])); writer.writeheader(); writer.writerows(metric_rows)

    groups = {"rps": (0, 1, 2), "latency": (3, 4), "cpu_replicas": (5, 9), "memory_network": (6, 7, 8)}
    occlusion = []
    baseline_shift = np.mean(np.abs(sim_forecast - real_forecast))
    for name, indices in groups.items():
        ablated = windows_sim.copy()
        ablated[..., list(indices)] = windows_real[..., list(indices)]
        forecast = predictor.predict(ablated, windows_edge, batch_size=64)
        occlusion.append({"group": name, "forecast_shift_mae": float(np.mean(np.abs(forecast - real_forecast))),
                          "reduction_vs_all_supported": float(baseline_shift - np.mean(np.abs(forecast - real_forecast)))})
    occlusion.append({"group": "dynamic_edges", "forecast_shift_mae": float(baseline_shift),
                      "reduction_vs_all_supported": 0.0, "note": "simulated dynamic edges unavailable; real/model-convention edge input held fixed"})
    dump(out / "forecast" / "channel_group_occlusion.json", {"baseline_shift_mae": float(baseline_shift), "groups": occlusion})

    fidelity = []
    for service in SERVICES:
        for channel in ("cpu_cores", "replicas", "rate_population_mismatch"):
            values = [(real, sim) for s, c, real, sim in available_pairs if s == service and c == channel]
            if values:
                delta = [sim - real for real, sim in values]
                fidelity.append({"service": service, "channel": channel, "n": len(values),
                                 "mae": statistics.mean(abs(v) for v in delta),
                                 "rmse": math.sqrt(statistics.mean(v*v for v in delta)),
                                 "bias": statistics.mean(delta)})
    fidelity_csv = out / "observation_fidelity" / "node_channel_fidelity.csv"
    fidelity_csv.parent.mkdir(parents=True, exist_ok=True)
    with fidelity_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fidelity[0])); writer.writeheader(); writer.writerows(fidelity)
    summary = {
        "schema": "supported-channel-hybrid-forecast-validation-v1", "split": "D1_VALID",
        "execution_id": "2d98c92cf406e07a4533", "aligned_bins": len(x_real),
        "history_windows": len(windows_real), "forecast_rows": len(metric_rows),
        "checkpoint_sha256": CHECKPOINT_SHA, "simulator_sha256": V6_SIM_SHA,
        "full_10x3_parity": False,
        "method": "real/model-convention input baseline; replace only simulator-supported node channels; hold memory/network/dynamic edges fixed",
        "limitations": ["simulated stage rates are not sampled Jaeger rates", "missing real entries use frozen model zero-fill convention", "dynamic edges are not simulated", "one correlated VALID run"],
    }
    dump(out / "forecast" / "forecast_validation_summary.json", summary)
    return summary


def d3_action_response(repo_root: Path, out: Path) -> dict:
    root = repo_root / "artifacts/d3/B7_11001/attempt_20261124T034209Z_1271373"
    runs = {
        "INTERVENTION": root / "D3-B7_11001-INTERVENTION-0119f58b0435",
        "HOLD": root / "D3-B7_11001-MATCHED_HOLD-993f769e2117",
    }
    results = {}
    raw_hashes = {}
    for label, folder in runs.items():
        receipt = json.loads((folder / "start_receipt.json").read_text(encoding="utf-8"))
        anchor = __import__("datetime").datetime.fromisoformat(receipt["verified_start_utc"]).timestamp()
        records = load_replay_rows(folder / "client_requests.csv")
        raw_hashes[label] = sha256(folder / "client_requests.csv")
        windows = {}
        for name, low, high in (("pre_0_240", 0, 240), ("transition_240_300", 240, 300), ("post_300_600", 300, 600)):
            cohort = [r for r in records if low <= float(r["t_start"]) - anchor < high and not r.get("censored_at")]
            latencies = [float(r["latency_ms"]) for r in cohort]
            errors = sum(int(float(r["status"])) >= 400 or bool(r.get("error")) for r in cohort)
            windows[name] = {"requests": len(cohort), "throughput_rps": len(cohort)/(high-low),
                             "p95_ms": percentile(latencies, .95), "mean_ms": statistics.mean(latencies),
                             "errors": errors, "error_fraction": errors/len(cohort) if cohort else None}
        results[label] = windows
    comparison = {}
    for window in results["INTERVENTION"]:
        a, b = results["INTERVENTION"][window], results["HOLD"][window]
        comparison[window] = {
            "intervention_minus_hold_p95_ms": a["p95_ms"] - b["p95_ms"],
            "intervention_minus_hold_error_fraction": a["error_fraction"] - b["error_fraction"],
            "intervention_minus_hold_throughput_rps": a["throughput_rps"] - b["throughput_rps"],
        }
    report = {"schema": "d3-action-response-recomputed-v2", "pair_id": "B7_11001",
              "raw_sha256": raw_hashes, "runs": results, "descriptive_comparison": comparison,
              "causal_generalization": False, "limitations": ["single matched pair", "order/carryover not identified", "no counterfactual ground truth"]}
    dump(out / "action_response" / "d3_action_response_recomputed.json", report)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--v6-zip", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    repo, out = args.repo.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    source = verify_and_extract_v6(args.v6_zip.resolve(), out)
    dump(out / "source_fingerprints" / "frozen_v6_source.json", source)
    comparison = source_comparison(repo, source, out)
    dump(out / "source_fingerprints" / "simulator_source_comparison.json", comparison)
    readiness = readiness_reconciliation(repo, out)
    forecast = observation_and_forecast(repo, source, out)
    d3 = d3_action_response(repo, out)
    dump(out / "execution_summary.json", {"source": source, "comparison": comparison, "readiness": readiness,
                                           "forecast": forecast, "d3": d3, "decision": "PARTIAL_SUPPORT"})
    print(json.dumps({"status": "PARTIAL_SUPPORT", "out": str(out), "forecast_windows": forecast["history_windows"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
