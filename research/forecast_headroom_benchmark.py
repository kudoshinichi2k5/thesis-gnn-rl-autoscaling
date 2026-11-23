"""Lightweight paired headroom benchmark; no PPO/DL training.

The controller forecast is deliberately about exogenous arrival events only.
Session operations created after a response are simulated for client metrics but
are never exposed to EWMA/oracle forecasts.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import math
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))

from boutique_request_paths import operation_stages  # noqa: E402
from control_oriented_simulator import CONTROLLED_SERVICES, SERVICES, ServiceSpec  # noqa: E402
from request_queue_simulator import CONTROLLED, RequestQueueSimulator  # noqa: E402
from session_workload import SessionWorkload  # noqa: E402

CONTROL_SECONDS = 30
COOLDOWN_SECONDS = 90
MAX_CONTROLLED_REPLICAS = 3
POD_BUDGET = 17
SLO_MS = 300.0
SEEDS = (101, 202, 303)
FAMILIES = ("nhpp", "mmpp", "onoff", "pareto")
STRATEGIES = ("HOLD", "REACTIVE", "EWMA", "ORACLE")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_v10_nominal() -> dict:
    """Read the frozen nominal JSON already embedded in the V10 notebook."""
    text = (ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb").read_text(encoding="utf-8")
    match = re.search(r"NOMINAL_JSON\s*=\s*('(?:\\.|[^'])*')", text)
    if not match:
        raise RuntimeError("V10 NOMINAL_JSON was not found")
    return json.loads(ast.literal_eval(match.group(1)))


def load_parameters() -> dict:
    config = json.loads((ROOT / "research" / "control_simulator_defaults_v1.json").read_text(encoding="utf-8"))
    nominal = load_v10_nominal()
    specs = {
        service: ServiceSpec(float(item["cpu_request_cores"]), float(item["cpu_limit_cores"]))
        for service, item in config["service_specs"].items()
    }
    capacity = {
        service: min(float(nominal["effective_capacity_cores_per_ready_replica"][service]), specs[service].cpu_limit_cores)
        for service in SERVICES
    }
    return {
        "specs": specs,
        "demand_core_seconds": {s: float(nominal["cpu_demand_core_seconds_per_invocation"][s]) for s in SERVICES},
        "effective_capacity_cores": capacity,
        "startup_seconds": {s: float(nominal["startup_seconds"][s]) for s in SERVICES},
        "drain_seconds": {s: float(nominal["termination_drain_seconds"][s]) for s in SERVICES},
        "initial_replicas": {s: 1 for s in SERVICES},
        "min_replicas": {s: 1 for s in SERVICES},
        "max_replicas": {s: 1 if s == "redis-cart" else MAX_CONTROLLED_REPLICAS for s in SERVICES},
        "tick_seconds": 1.0,
        "queue_limits": 10_000,
    }


def load_trace(family: str, run_id: str = "run_01") -> tuple[list[dict], str]:
    path = ROOT / "dataset" / "raw" / family / run_id / "arrival_trace.csv"
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    events = [{"t": float(r["t"]), "kind": r["kind"], "source": int(r["source"]), "size": int(r["size"])} for r in rows]
    if any(events[i]["t"] > events[i + 1]["t"] for i in range(len(events) - 1)):
        raise ValueError(f"arrival trace is not sorted: {path}")
    return events, _sha256(path)


def _counts(events: list[dict], now: float, horizon: float) -> tuple[int, int]:
    past = sum(now - CONTROL_SECONDS < event["t"] <= now for event in events)
    future = sum(now < event["t"] <= min(now + CONTROL_SECONDS, horizon) for event in events)
    return past, future


def _forecast(strategy: str, history: list[float], current_rate: float, future_rate: float) -> float | None:
    if strategy == "HOLD" or strategy == "REACTIVE":
        return None
    if strategy == "ORACLE":
        return future_rate
    values = history + [current_rate]
    estimate = values[0] if values else current_rate
    for value in values[1:]:
        estimate = 0.5 * value + 0.5 * estimate
    return estimate


def _budgeted_action(sim: RequestQueueSimulator, desired: dict[str, int], last_action: dict[str, float], now: float, direction: int, preferred: str) -> dict[str, int]:
    actions = {service: 0 for service in CONTROLLED}
    if now - last_action[preferred] < COOLDOWN_SECONDS:
        return actions
    snapshot = sim.snapshot()["services"]
    total_desired = sum(int(item["desired"]) for item in sim.snapshot()["services"].values())
    if direction > 0:
        if desired[preferred] >= MAX_CONTROLLED_REPLICAS or total_desired >= POD_BUDGET:
            return actions
        actions[preferred] = 1
    elif direction < 0:
        if desired[preferred] <= 1 or snapshot[preferred]["queued_invocations"] or snapshot[preferred]["active_invocations"]:
            return actions
        actions[preferred] = -1
    applied = sim.scale(actions)
    if applied:
        last_action[preferred] = now
        desired[preferred] += applied[preferred]
    return actions


def _choose_service(sim: RequestQueueSimulator, direction: int) -> str:
    snapshot = sim.snapshot()["services"]
    if direction > 0:
        return max(CONTROLLED, key=lambda s: (snapshot[s]["queued_invocations"] + snapshot[s]["active_invocations"], -CONTROLLED.index(s)))
    return next((s for s in reversed(CONTROLLED) if snapshot[s]["desired"] > 1), CONTROLLED[-1])


def run_episode(family: str, events: list[dict], trace_sha: str, seed: int, strategy: str, horizon: int = 600) -> dict:
    params = load_parameters()
    clipped = [dict(event) for event in events if 0 <= event["t"] < horizon]
    sim = RequestQueueSimulator(**params)
    workload = SessionWorkload(simulator=sim, events=clipped, model=family, seed=seed, think_mean_sec=1.0)
    desired = {s: 1 for s in CONTROLLED}
    last_action = {s: -float("inf") for s in CONTROLLED}
    history_rates: list[float] = []
    action_count = 0
    now = 0.0
    while now < horizon:
        current_count, future_count = _counts(clipped, now, horizon)
        current_rate = current_count / CONTROL_SECONDS
        future_rate = future_count / CONTROL_SECONDS
        forecast = _forecast(strategy, history_rates, current_rate, future_rate)
        if strategy == "REACTIVE":
            snapshot = sim.snapshot()["services"]
            pressure = max((snapshot[s]["queued_invocations"] + snapshot[s]["active_invocations"] - snapshot[s]["ready"] for s in CONTROLLED), default=0)
            if pressure > 0:
                action_count += sum(bool(value) for value in _budgeted_action(sim, desired, last_action, now, 1, _choose_service(sim, 1)).values())
            else:
                action_count += sum(bool(value) for value in _budgeted_action(sim, desired, last_action, now, -1, _choose_service(sim, -1)).values())
        elif forecast is not None:
            direction = 1 if forecast > current_rate else (-1 if forecast < current_rate else 0)
            if direction:
                action_count += sum(bool(value) for value in _budgeted_action(sim, desired, last_action, now, direction, _choose_service(sim, direction)).values())
        for _ in range(CONTROL_SECONDS):
            workload.before_tick()
            sim.advance(1)
            workload.after_tick()
        history_rates.append(current_rate)
        now += CONTROL_SECONDS
    latencies = [1000.0 * (request.completed_at - request.arrival) for request in sim.requests.values() if request.status == "completed" and request.completed_at is not None]
    latencies.sort()
    p95 = latencies[min(len(latencies) - 1, int(math.ceil(0.95 * len(latencies))) - 1)] if latencies else None
    snapshot = sim.snapshot()
    completed = int(workload.counts["operations_completed"])
    return {
        "family": family, "seed": seed, "strategy": strategy, "trace_sha256": trace_sha,
        "horizon_sec": horizon, "exogenous_arrivals": len(clipped),
        "response_dependent_operations_started": int(workload.counts["operations_started"]),
        "response_dependent_operations_completed": completed,
        "client_slo_p95_ms": p95, "client_slo_violation_rate": (sum(value > SLO_MS for value in latencies) / len(latencies)) if latencies else None,
        "throughput_operations_rps": completed / horizon,
        "replica_usage_pod_seconds": snapshot["allocated_pod_seconds"],
        "replica_usage_mean_pods": snapshot["allocated_pod_seconds"] / horizon,
        "active_request_seconds": snapshot["active_request_seconds"],
        "unfinished_requests": snapshot["unfinished_requests"],
        "scale_actions": action_count,
    }


def run_benchmark(horizon: int = 600) -> tuple[list[dict], list[dict]]:
    rows, paired = [], []
    for family in FAMILIES:
        events, trace_sha = load_trace(family)
        for seed in SEEDS:
            baseline = None
            for strategy in STRATEGIES:
                row = run_episode(family, events, trace_sha, seed, strategy, horizon)
                rows.append(row)
                if strategy == "HOLD":
                    baseline = row
                else:
                    paired.append({"family": family, "seed": seed, "strategy": strategy,
                                   "delta_slo_p95_ms": (row["client_slo_p95_ms"] or 0) - (baseline["client_slo_p95_ms"] or 0),
                                   "delta_violation_rate": (row["client_slo_violation_rate"] or 0) - (baseline["client_slo_violation_rate"] or 0),
                                   "delta_throughput_operations_rps": row["throughput_operations_rps"] - baseline["throughput_operations_rps"],
                                   "delta_replica_usage_mean_pods": row["replica_usage_mean_pods"] - baseline["replica_usage_mean_pods"],
                                   "delta_active_request_seconds": row["active_request_seconds"] - baseline["active_request_seconds"]})
    return rows, paired


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--horizon", type=int, default=600)
    parser.add_argument("--output", type=Path, default=ROOT / "research" / "forecast_headroom_benchmark_v1")
    args = parser.parse_args()
    rows, paired = run_benchmark(args.horizon)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    with (args.output / "paired_differences.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(paired[0])); writer.writeheader(); writer.writerows(paired)
    summary = {"schema": "forecast-headroom-benchmark-v1", "scientific_status": "SIMULATOR_DIAGNOSTIC_ONLY", "horizon_sec": args.horizon, "seeds": list(SEEDS), "strategies": list(STRATEGIES), "control_seconds": CONTROL_SECONDS, "cooldown_seconds": COOLDOWN_SECONDS, "pod_budget": POD_BUDGET, "slo_ms": SLO_MS, "forecast_source": "exogenous arrival_trace events only; session operations are response-dependent and excluded", "rows": rows, "paired_differences": paired}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"rows": len(rows), "paired_rows": len(paired), "output": str(args.output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
