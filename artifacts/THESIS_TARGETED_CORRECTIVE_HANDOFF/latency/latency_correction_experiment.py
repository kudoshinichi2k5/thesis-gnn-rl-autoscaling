"""Offline latency root-cause experiment; no training or cluster mutation.

The immutable v6 simulator already computes intra-tick completion times.  This
experiment changes only arrival/readiness cadence and compares a 1.0 s baseline
with a 0.1 s candidate on identical deterministic requests.  It therefore
tests whether tick quantization alone explains the D1 latency residual.
"""
from __future__ import annotations

import importlib.util
import json
import statistics
from pathlib import Path


SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
    "redis-cart", "shippingservice",
)


def load_simulator(source: Path):
    root = source.resolve()
    spec_path = root / "control_oriented_simulator.py"
    simulator_path = root / "request_queue_simulator.py"
    control_spec = importlib.util.spec_from_file_location("control_oriented_simulator", spec_path)
    control = importlib.util.module_from_spec(control_spec)
    assert control_spec and control_spec.loader
    import sys
    sys.modules["control_oriented_simulator"] = control
    control_spec.loader.exec_module(control)
    simulator_spec = importlib.util.spec_from_file_location("request_queue_simulator", simulator_path)
    simulator = importlib.util.module_from_spec(simulator_spec)
    assert simulator_spec and simulator_spec.loader
    sys.modules["request_queue_simulator"] = simulator
    simulator_spec.loader.exec_module(simulator)
    return control, simulator.RequestQueueSimulator


def run_case(source: Path, tick_seconds: float) -> dict:
    control, simulator_type = load_simulator(source)
    specs = {service: control.ServiceSpec(1.0, 1.0) for service in SERVICES}
    positive = dict.fromkeys(SERVICES, 0.05)
    one = dict.fromkeys(SERVICES, 1)
    no_delay = dict.fromkeys(SERVICES, 0.0)
    sim = simulator_type(
        specs=specs, demand_core_seconds=positive, effective_capacity_cores=one,
        startup_seconds=no_delay, drain_seconds=no_delay, initial_replicas=one,
        min_replicas=one, max_replicas=one, tick_seconds=tick_seconds,
        queue_limits=10000,
    )
    for index in range(100):
        sim.schedule(index * 0.37, (("frontend",),))
    sim.advance(500)
    completed = [
        (request.completed_at - request.arrival) * 1000.0
        for request in sim.requests.values() if request.completed_at is not None
    ]
    ordered = sorted(completed)
    percentile = lambda q: ordered[min(len(ordered) - 1, round((len(ordered) - 1) * q))]
    return {
        "tick_seconds": tick_seconds, "offered": sim.snapshot()["offered_requests"],
        "completed": len(completed), "unfinished": sim.snapshot()["unfinished_requests"],
        "conserved": sim.snapshot()["offered_requests"] == len(completed) + sim.snapshot()["unfinished_requests"],
        "p50_ms": percentile(0.50), "p95_ms": percentile(0.95),
        "mean_ms": statistics.mean(completed),
    }


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = {
        "schema": "latency-cadence-isolation-v1",
        "hypothesis": "arrival/readiness tick quantization is the sole source of D1 client-p95 residual",
        "cases": [run_case(args.source, 1.0), run_case(args.source, 0.1)],
        "interpretation": "A small cadence delta does not identify missing RPC/network wall time, concurrency, topology, or cohort semantics.",
        "decision": "tick cadence alone is not an evidence-backed latency correction",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
