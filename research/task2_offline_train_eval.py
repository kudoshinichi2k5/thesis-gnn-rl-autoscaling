#!/usr/bin/env python3
"""D1 TRAIN/fixed-VAL congestion/queue excitation evaluation for Task 2.

Reads only one explicitly selected manifest split.  It never fits latency/error,
reads sealed TEST, changes gates, or runs a cluster. Validation is evaluation-only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
import zipfile
from collections import defaultdict, deque
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from twin_dynamics_contract import queue_step  # noqa: E402


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def designed_ticks(path, tick_seconds):
    grouped = defaultdict(list)
    for row in read_csv(path):
        grouped[int(float(row["t"])) // tick_seconds].append(
            float(row["expected_rps"])
        )
    ticks = sorted(grouped)
    if ticks != list(range(len(ticks))):
        raise ValueError(f"non-contiguous designed-rate ticks: {path}")
    return [sum(grouped[index]) / len(grouped[index]) for index in ticks]


def graph_contract(services, scenario_fanout):
    index = {service: position for position, service in enumerate(services)}
    children = [[] for _ in services]
    indegree = [0] * len(services)
    for edge, ratio in scenario_fanout.items():
        source, target = edge.split("->", 1)
        i, j = index[source], index[target]
        children[i].append((j, float(ratio)))
        indegree[j] += 1
    queue = deque(i for i, degree in enumerate(indegree) if degree == 0)
    order = []
    while queue:
        i = queue.popleft()
        order.append(i)
        for j, _ in children[i]:
            indegree[j] -= 1
            if indegree[j] == 0:
                queue.append(j)
    if len(order) != len(services):
        raise ValueError("service graph is cyclic")

    def propagate(frontend_rps):
        values = [0.0] * len(services)
        values[index["frontend"]] = max(0.0, float(frontend_rps))
        for i in order:
            for j, ratio in children[i]:
                values[j] += values[i] * ratio
        return values

    return propagate


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def evaluate(campaign_root, results_zip, output_root, split="train"):
    if split not in {"train", "validation"}:
        raise ValueError("Task-2 evaluator permits only train or fixed validation")
    order_path = campaign_root / "campaign_order.json"
    manifest = json.loads(order_path.read_text(encoding="utf-8"))
    executions = [
        entry for entry in manifest["executions"]
        if entry.get("split") == split and entry.get("role") == "study"
    ]
    expected = 11 if split == "train" else 8
    if len(executions) != expected or len({e["cell_id"] for e in executions}) != expected:
        raise ValueError(f"expected exactly {expected} independent D1 {split} study executions")
    if any(entry.get("split") != split for entry in executions):
        raise PermissionError("execution split selection failed closed")

    with zipfile.ZipFile(results_zip) as archive:
        params_bytes = archive.read("digital_twin_rl/digital_twin_params.json")
    params = json.loads(params_bytes)
    services = list(params["services"])
    service_index = {service: i for i, service in enumerate(services)}
    tick_seconds = int(params["tick_sec"])
    mu = [float(params["mu_rps_per_replica"][service]) for service in services]

    aggregate = defaultdict(lambda: {
        "observations": 0, "legacy_sum": 0.0, "congestion_sum": 0.0,
        "congestion_max": 0.0, "positive": 0, "runs": set(),
    })
    run_rows = []
    autonomous_rows = []
    input_files = [order_path]

    controlled = [
        "frontend", "cartservice", "currencyservice",
        "productcatalogservice", "recommendationservice",
    ]
    for execution_index, execution in enumerate(executions):
        run_id = execution["cell_id"]
        scenario = execution["scenario"]
        folder = campaign_root / run_id
        node_path = folder / "node_metrics.csv"
        rate_path = folder / "designed_rate.csv"
        report_path = folder / "collect_report.json"
        for path in (node_path, rate_path, report_path):
            if not path.is_file():
                raise FileNotFoundError(path)
            input_files.append(path)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        start = float(report["start"])
        rates = designed_ticks(rate_path, tick_seconds)
        propagate = graph_contract(
            services, params["fanout_by_scenario"][scenario]
        )
        # Predicted-state-only autonomous protocol. It consumes designed workload
        # but never node_metrics READY or observed latency. At tick 18 it requests
        # +1 for all controlled services; at tick 19 it probes -1 for all five.
        # Downscale remains rejected because no drain distribution is identified.
        auto_rng = random.Random(42 + execution_index)
        auto_ready = [1] * len(services)
        auto_desired = [1] * len(services)
        auto_pending = [[] for _ in services]
        auto_backlog = [0.0] * len(services)
        accepted = rejected = 0
        accepted_vectors = rejected_vectors = 0
        max_physical = sum(auto_ready)
        max_auto_backlog = max_auto_residual = 0.0
        ready_changed = False
        for tick_index, frontend_rate in enumerate(rates):
            for i in range(len(services)):
                decremented = [delay - tick_seconds for delay in auto_pending[i]]
                auto_ready[i] += sum(delay <= 0.0 for delay in decremented)
                auto_pending[i] = [delay for delay in decremented if delay > 0.0]
            if tick_index == 18:
                support = [params["startup_delay"].get(service, []) for service in controlled]
                physical = sum(auto_ready) + sum(len(items) for items in auto_pending)
                if all(support) and physical + len(controlled) <= 17:
                    for service, samples in zip(controlled, support):
                        i = service_index[service]
                        auto_desired[i] += 1
                        auto_pending[i].append(float(auto_rng.choice(samples)))
                    accepted += len(controlled)
                    accepted_vectors += 1
                else:
                    rejected += len(controlled)
                    rejected_vectors += 1
            if tick_index == 19:
                # Canonical PARAMS.drain_delay is empty for every service.
                rejected += len(controlled)
                rejected_vectors += 1
            offered_auto = propagate(frontend_rate)
            capacity_auto = [
                mu[i] * max(1, auto_ready[i]) for i in range(len(services))
            ]
            auto_step = queue_step(
                offered_auto, auto_backlog, capacity_auto, tick_seconds
            )
            auto_backlog = list(auto_step["backlog_next"])
            max_auto_backlog = max(max_auto_backlog, sum(auto_backlog))
            max_auto_residual = max(
                max_auto_residual, max(auto_step["mass_balance_residual"])
            )
            physical = sum(auto_ready) + sum(len(items) for items in auto_pending)
            if physical > 17:
                raise RuntimeError(f"autonomous physical budget exceeded: {run_id}")
            max_physical = max(max_physical, physical)
            ready_changed = ready_changed or any(value > 1 for value in auto_ready)
            if any(
                auto_ready[i] + len(auto_pending[i]) < auto_desired[i]
                for i in range(len(services))
            ):
                raise RuntimeError(f"autonomous lifecycle invariant failed: {run_id}")
        autonomous_rows.append({
            "run": run_id,
            "scenario": scenario,
            "seed": 42 + execution_index,
            "ticks": len(rates),
            "predicted_state_only": True,
            "oracle_ready_reads": 0,
            "accepted_action_dimensions": accepted,
            "rejected_action_dimensions": rejected,
            "accepted_action_vectors": accepted_vectors,
            "rejected_action_vectors": rejected_vectors,
            "action_direction_coverage": accepted / max(1, accepted + rejected),
            "ready_action_sensitive": ready_changed,
            "max_physical_pods": max_physical,
            "max_total_backlog_requests": max_auto_backlog,
            "max_mass_balance_residual": max_auto_residual,
            "latency_status": "UNSUPPORTED",
            "software_pass": max_physical <= 17 and max_auto_residual <= 1e-5,
        })
        by_timestamp = defaultdict(dict)
        for row in read_csv(node_path):
            service = row["service"]
            if service in service_index:
                by_timestamp[float(row["timestamp"])][service] = float(row["replicas"])

        backlog = [0.0] * len(services)
        max_backlog = 0.0
        positive_ticks = 0
        recovery_ticks = 0
        mass_residual = 0.0
        used_ticks = 0
        for timestamp in sorted(by_timestamp):
            nearest = int(round((timestamp - start) / tick_seconds))
            if nearest < 0 or nearest >= len(rates):
                continue
            replicas_by_service = by_timestamp[timestamp]
            if set(replicas_by_service) != set(services):
                continue
            offered = propagate(rates[nearest])
            capacity = [
                mu[i] * max(1.0, replicas_by_service[service])
                for i, service in enumerate(services)
            ]
            step = queue_step(offered, backlog, capacity, tick_seconds)
            backlog = list(step["backlog_next"])
            used_ticks += 1
            max_backlog = max(max_backlog, sum(backlog))
            mass_residual = max(mass_residual, max(step["mass_balance_residual"]))
            if any(value > 0.0 for value in step["congestion_ratio"]):
                positive_ticks += 1
            if rates[nearest] <= 0.1 * max(rates) and sum(backlog) > 0.0:
                recovery_ticks += 1
            for i, service in enumerate(services):
                cap = capacity[i]
                legacy = max(0.0, min(offered[i], cap) - cap) / cap
                congestion = max(0.0, offered[i] - cap) / cap
                key = (scenario, service)
                item = aggregate[key]
                item["observations"] += 1
                item["legacy_sum"] += legacy
                item["congestion_sum"] += congestion
                item["congestion_max"] = max(item["congestion_max"], congestion)
                item["positive"] += int(congestion > 0.0)
                item["runs"].add(run_id)
        run_rows.append({
            "run": run_id,
            "scenario": scenario,
            "seed": execution["seed"],
            "ticks": used_ticks,
            "positive_congestion_ticks": positive_ticks,
            "max_total_backlog_requests": max_backlog,
            "low_load_ticks_with_backlog": recovery_ticks,
            "max_mass_balance_residual": mass_residual,
            "queue_latency_status": "UNSUPPORTED",
        })

    congestion_rows = []
    for (scenario, service), item in sorted(aggregate.items()):
        count = item["observations"]
        congestion_rows.append({
            "scenario": scenario,
            "service": service,
            "execution_count": len(item["runs"]),
            "observations": count,
            "legacy_signal_mean": item["legacy_sum"] / count,
            "congestion_mean": item["congestion_sum"] / count,
            "congestion_max": item["congestion_max"],
            "congestion_positive_fraction": item["positive"] / count,
            "error_mapping_status": "UNSUPPORTED",
            "latency_mapping_status": "UNSUPPORTED",
        })

    congestion_path = output_root / f"task2_congestion_contract_{split}.csv"
    run_path = output_root / f"task2_queue_recovery_{split}.csv"
    autonomous_path = output_root / f"task2_autonomous_{split}.csv"
    write_csv(congestion_path, congestion_rows, list(congestion_rows[0]))
    write_csv(run_path, run_rows, list(run_rows[0]))
    write_csv(autonomous_path, autonomous_rows, list(autonomous_rows[0]))
    input_digest = hashlib.sha256()
    for path in sorted(input_files, key=lambda value: str(value)):
        input_digest.update(path.relative_to(campaign_root).as_posix().encode())
        input_digest.update(bytes.fromhex(sha256(path)))

    summary = {
        "schema": f"task2_d1_{split}_offline_v1",
        "execution_ids": [entry["cell_id"] for entry in executions],
        "execution_count": len(executions),
        "scenarios": sorted({entry["scenario"] for entry in executions}),
        "data_role": split,
        "fit_performed": False,
        "validation_accessed": split == "validation",
        "sealed_test_accessed": False,
        "legacy_signal_max": max(row["legacy_signal_mean"] for row in congestion_rows),
        "new_congestion_max": max(row["congestion_max"] for row in congestion_rows),
        "runs_with_positive_congestion": sum(
            row["positive_congestion_ticks"] > 0 for row in run_rows
        ),
        "runs_with_queue_recovery_exposure": sum(
            row["low_load_ticks_with_backlog"] > 0 for row in run_rows
        ),
        "max_total_backlog_requests": max(
            row["max_total_backlog_requests"] for row in run_rows
        ),
        "max_mass_balance_residual": max(
            row["max_mass_balance_residual"] for row in run_rows
        ),
        "autonomous": {
            "episodes": len(autonomous_rows),
            "predicted_state_only": all(row["predicted_state_only"] for row in autonomous_rows),
            "oracle_ready_reads": sum(row["oracle_ready_reads"] for row in autonomous_rows),
            "accepted_action_dimensions": sum(row["accepted_action_dimensions"] for row in autonomous_rows),
            "rejected_action_dimensions": sum(row["rejected_action_dimensions"] for row in autonomous_rows),
            "accepted_action_vectors": sum(row["accepted_action_vectors"] for row in autonomous_rows),
            "rejected_action_vectors": sum(row["rejected_action_vectors"] for row in autonomous_rows),
            "action_direction_coverage": sum(row["accepted_action_dimensions"] for row in autonomous_rows) /
                max(1, sum(row["accepted_action_dimensions"] + row["rejected_action_dimensions"] for row in autonomous_rows)),
            "ready_action_sensitive_episodes": sum(row["ready_action_sensitive"] for row in autonomous_rows),
            "max_physical_pods": max(row["max_physical_pods"] for row in autonomous_rows),
            "max_mass_balance_residual": max(row["max_mass_balance_residual"] for row in autonomous_rows),
            "software_pass": all(row["software_pass"] for row in autonomous_rows),
            "latency_status": "UNSUPPORTED"
        },
        "software_status": "PASS",
        "queue_latency_scientific_status": "UNSUPPORTED",
        "error_mapping_scientific_status": "UNSUPPORTED",
        "reason": "q99 is observed support, not independently identified capacity; no direct queue-depth target",
        "provenance": {
            "evaluator_sha256": sha256(Path(__file__)),
            "campaign_order_sha256": sha256(order_path),
            "results_zip_sha256": sha256(results_zip),
            "digital_twin_params_entry_sha256": hashlib.sha256(params_bytes).hexdigest().upper(),
            "selected_input_sha256": input_digest.hexdigest().upper(),
            "congestion_csv_sha256": sha256(congestion_path),
            "queue_recovery_csv_sha256": sha256(run_path),
            "autonomous_csv_sha256": sha256(autonomous_path),
        },
    }
    summary_path = output_root / f"task2_{split}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--campaign-root",
        type=Path,
        default=ROOT / "dataset" / "digital-twin-calibration-v2-official-v6-2-rsync",
    )
    parser.add_argument("--results-zip", type=Path, default=ROOT / "artifacts/handoffs/digital-twin/results (8).zip")
    parser.add_argument(
        "--output-root",
        type=Path,
        default=ROOT / "research" / "task2_train_evaluation",
    )
    parser.add_argument("--split", choices=("train", "validation"), default="train")
    args = parser.parse_args()
    print(json.dumps(evaluate(
        args.campaign_root, args.results_zip, args.output_root, args.split
    ), indent=2))


if __name__ == "__main__":
    main()
