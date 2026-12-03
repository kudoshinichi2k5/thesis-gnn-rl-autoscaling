"""Smallest shared D1 TRAIN/RL feature contract.

The contract deliberately separates workflow operation starts from exogenous
demand. It uses only measurements available in both sources: exogenous arrival
trace events, service CPU and AVAILABLE replicas. The Online Boutique graph is kept
as static topology; no dynamic edge tensor is manufactured.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np


STEP_SEC = 10.0
D1_CPU_RATE_WINDOW_SEC = 40.0
NODE_FEATURES = ("exogenous_arrival_rps", "cpu_cores", "replicas")
TARGETS = ("exogenous_arrival_rps", "cpu_cores")
# exogenous_arrival_rps is one graph-level signal repeated on the node axis.
# Future DL adaptation must score it once via graph readout, not 11 times.
GLOBAL_TARGETS = ("exogenous_arrival_rps",)
NODE_TARGETS = ("cpu_cores",)
EDGE_FEATURES: tuple[str, ...] = ()


class SharedFeatureContractError(ValueError):
    """Raised when a source cannot satisfy the causal shared contract."""


def rps_in_delta(current_rps: float, previous_rps: float) -> float:
    """Return the signed causal delta; never reuse the current rate itself."""
    current = _number(current_rps, "current RPS")
    previous = _number(previous_rps, "previous RPS")
    if current < 0 or previous < 0:
        raise SharedFeatureContractError("RPS must be non-negative")
    return current - previous


def compare_demand_sources(
    arrival_trace_csv: str | Path, client_requests_csv: str | Path,
) -> dict[str, object]:
    """Classify D1 demand sources without treating workflow starts as exogenous.

    `arrival_trace.csv` is the externally scheduled workload.  A
    `client_requests.csv` row is an operation emitted by the client workflow;
    later operations can follow a completed response and think time.  The
    simulator has the same distinction: `arrivals_started` consumes trace
    events, while `operations_started` is response-dependent.
    """
    with Path(arrival_trace_csv).open(newline="", encoding="utf-8") as f:
        arrivals = list(csv.DictReader(f))
    with Path(client_requests_csv).open(newline="", encoding="utf-8") as f:
        operations = list(csv.DictReader(f))
    if not arrivals or not operations:
        raise SharedFeatureContractError("demand provenance files are empty")
    if "t" not in arrivals[0] or "t_start" not in operations[0]:
        raise SharedFeatureContractError("demand provenance headers are incomplete")
    return {
        "arrival_trace_events": len(arrivals),
        "client_operation_starts": len(operations),
        "same_causal_demand_process": False,
        "arrival_trace_is_exogenous": True,
        "client_operation_starts_response_dependent": True,
        "simulator_operations_started_response_dependent": True,
        "simulator_arrivals_started_is_exogenous": True,
        "shared_demand_source": "arrival_trace_events / SessionWorkload.arrivals_started",
        "client_requests_role": "diagnostic_only_not_shared_exogenous_target",
    }


def _number(value: object, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise SharedFeatureContractError(f"{name} is not numeric") from None
    if not math.isfinite(result):
        raise SharedFeatureContractError(f"{name} is not finite")
    return result


def _bin_start(timestamp: float, origin: float) -> float:
    index = math.floor((timestamp - origin) / STEP_SEC + 1e-9)
    return origin + index * STEP_SEC


class SharedFeatureAdapter:
    """Build the same raw feature/target semantics from TRAIN or simulator data."""

    def __init__(self, services: Sequence[str], graph_edges: Sequence[tuple[str, str]]):
        self.services = tuple(services)
        self.graph_edges = tuple(tuple(edge) for edge in graph_edges)
        if len(set(self.services)) != len(self.services):
            raise SharedFeatureContractError("duplicate service ordering")
        if any(a not in self.services or b not in self.services for a, b in self.graph_edges):
            raise SharedFeatureContractError("graph edge refers to unknown service")

    def validate_order(self, node_features=NODE_FEATURES, targets=TARGETS, edge_features=EDGE_FEATURES):
        if tuple(node_features) != NODE_FEATURES:
            raise SharedFeatureContractError("shared node feature order mismatch")
        if tuple(targets) != TARGETS:
            raise SharedFeatureContractError("shared target order mismatch")
        if tuple(edge_features) != EDGE_FEATURES:
            raise SharedFeatureContractError("shared edge feature order mismatch")

    def checkpoint_compatibility(self, checkpoint_meta: Mapping[str, object]) -> dict[str, object]:
        """Report compatibility without mutating or adapting frozen weights."""
        observed_nodes = tuple(checkpoint_meta.get("node_features", ()))
        observed_edges = tuple(checkpoint_meta.get("edge_features", ()))
        observed_targets = tuple(checkpoint_meta.get("targets", ()))
        return {
            "compatible": (observed_nodes == NODE_FEATURES and observed_edges == EDGE_FEATURES
                           and observed_targets == TARGETS),
            "checkpoint_node_features": observed_nodes,
            "checkpoint_edge_features": observed_edges,
            "checkpoint_targets": observed_targets,
            "shared_node_features": NODE_FEATURES,
            "shared_edge_features": EDGE_FEATURES,
            "shared_targets": TARGETS,
            "requires_single_dl_adaptation_run": not (
                observed_nodes == NODE_FEATURES and observed_edges == EDGE_FEATURES
                and observed_targets == TARGETS
            ),
        }

    def from_simulator_snapshots(
        self, previous: Mapping[str, object], current: Mapping[str, object], *,
        previous_arrivals: int, current_arrivals: int,
        cpu_window_previous: Mapping[str, object] | None = None,
        seconds: float = STEP_SEC,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return ``node_x``, one global demand target and node CPU targets."""
        dt = _number(current.get("time"), "current time") - _number(previous.get("time"), "previous time")
        if not math.isclose(dt, seconds, abs_tol=1e-6):
            raise SharedFeatureContractError("simulator bin must be exactly 10 seconds")
        demand_delta = current_arrivals - previous_arrivals
        if type(demand_delta) is not int or demand_delta < 0:
            raise SharedFeatureContractError("exogenous arrival counter must be monotonic")
        demand_rps = demand_delta / dt
        states = current.get("services")
        if cpu_window_previous is None:
            raise SharedFeatureContractError(
                "40-second CPU counter history required; 10-second CPU is not D1 parity"
            )
        cpu_dt = _number(current.get("time"), "current time") - _number(
            cpu_window_previous.get("time"), "CPU baseline time"
        )
        if not math.isclose(cpu_dt, D1_CPU_RATE_WINDOW_SEC, abs_tol=1e-6):
            raise SharedFeatureContractError("CPU baseline must be 40 seconds earlier")
        old_states = cpu_window_previous.get("services")
        if not isinstance(states, Mapping) or not isinstance(old_states, Mapping):
            raise SharedFeatureContractError("missing simulator service states")
        x = np.empty((len(self.services), len(NODE_FEATURES)), dtype=np.float32)
        demand_target = np.asarray([demand_rps], dtype=np.float32)
        cpu_target = np.empty((len(self.services), 1), dtype=np.float32)
        for i, service in enumerate(self.services):
            now, old = states.get(service), old_states.get(service)
            if not isinstance(now, Mapping) or not isinstance(old, Mapping):
                raise SharedFeatureContractError(f"missing simulator state: {service}")
            ready = _number(now.get("ready"), f"{service} available replicas")
            # Zero available Pods is a real startup/failure state, not missing.
            if ready < 0 or ready != math.floor(ready):
                raise SharedFeatureContractError(f"invalid available replicas: {service}")
            cpu_now = _number(now.get("cpu_core_seconds"), f"{service} CPU")
            cpu_old = _number(old.get("cpu_core_seconds"), f"{service} previous CPU")
            cpu = (cpu_now - cpu_old) / cpu_dt
            if cpu < 0:
                raise SharedFeatureContractError(f"CPU counter decreased: {service}")
            x[i] = (demand_rps, cpu, ready)
            cpu_target[i, 0] = cpu
        return x, demand_target, cpu_target

    def from_d1_train_csv(
        self, arrival_trace_csv: str | Path, node_metrics_csv: str | Path, *,
        observation_start: float | None = None, observation_end: float | None = None,
        cpu_rate_window_sec: float = D1_CPU_RATE_WINDOW_SEC,
        trace_epoch_origin: float | None = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Align D1 exogenous arrivals and 40-second Prometheus CPU metrics.

        Each output row is timestamped at observation end t. Arrival-trace
        events are counted in [t-10,t); CPU and available replicas are measured
        at t. The first argument is intentionally named historically for API
        compatibility; it must now be an ``arrival_trace.csv`` file.
        D1 `cpu_cores` is already a historical 40-second Prometheus rate.
        """
        if not math.isclose(cpu_rate_window_sec, D1_CPU_RATE_WINDOW_SEC, abs_tol=1e-9):
            raise SharedFeatureContractError("D1 CPU aggregation must use the 40-second rate window")
        with Path(arrival_trace_csv).open(newline="", encoding="utf-8") as f:
            arrival_rows = list(csv.DictReader(f))
        with Path(node_metrics_csv).open(newline="", encoding="utf-8") as f:
            node_rows = list(csv.DictReader(f))
        if not arrival_rows or not node_rows:
            raise SharedFeatureContractError("D1 evidence files are empty")
        if "t" not in arrival_rows[0] or "kind" not in arrival_rows[0]:
            raise SharedFeatureContractError(
                "client_requests.t_start is response-dependent; use exogenous arrival_trace.csv"
            )
        arrival_times = [_number(row.get("t"), "arrival t") for row in arrival_rows]
        node_times = [_number(row.get("timestamp"), "node timestamp") for row in node_rows]
        first_node_time = min(node_times)
        # D1 arrival_trace.t is elapsed from run start; node timestamps are epoch.
        # The first Prometheus grid point can precede meta.start, so using it as
        # an origin can leak arrivals into the wrong causal bin.
        if max(arrival_times) < first_node_time - STEP_SEC:
            if trace_epoch_origin is None:
                meta_path = Path(arrival_trace_csv).with_name("meta.json")
                if not meta_path.is_file():
                    raise SharedFeatureContractError(
                        "elapsed D1 arrival timestamps require meta.json:start or explicit trace_epoch_origin; "
                        "first node timestamp must not be used as a guessed epoch origin"
                    )
                try:
                    run_meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError) as exc:
                    raise SharedFeatureContractError("D1 run metadata unreadable") from exc
                if "start" not in run_meta:
                    raise SharedFeatureContractError("D1 meta.json missing authoritative start")
                trace_epoch_origin = _number(run_meta["start"], "D1 meta.start")
                if "wall_start" in run_meta and abs(
                    _number(run_meta["wall_start"], "D1 meta.wall_start") - trace_epoch_origin
                ) > 1:
                    raise SharedFeatureContractError("Conflicting D1 start and wall_start epochs")
            else:
                trace_epoch_origin = _number(trace_epoch_origin, "trace_epoch_origin")
            arrival_times = [t + trace_epoch_origin for t in arrival_times]
        elif trace_epoch_origin is not None:
            raise SharedFeatureContractError(
                "trace_epoch_origin must not be applied to already epoch-aligned arrival timestamps"
            )
        start = (first_node_time + STEP_SEC if observation_start is None else
                 _number(observation_start, "observation_start"))
        end = max(node_times) + STEP_SEC if observation_end is None else _number(observation_end, "observation_end")
        if start < first_node_time + STEP_SEC - 1e-6:
            raise SharedFeatureContractError("need one full preceding arrival bin for causal alignment")
        if end <= start:
            raise SharedFeatureContractError("invalid D1 observation interval")
        timestamps = [start + i * STEP_SEC for i in range(max(0, math.ceil((end - start) / STEP_SEC)))]
        arrival_counts = {t: 0 for t in timestamps}
        for t in arrival_times:
            if start - STEP_SEC <= t < end - STEP_SEC:
                bucket_end = _bin_start(t, start - STEP_SEC) + STEP_SEC
                if bucket_end in arrival_counts:
                    arrival_counts[bucket_end] += 1
        node_by_key: dict[tuple[float, str], list[dict[str, str]]] = {}
        for row in node_rows:
            t = _number(row.get("timestamp"), "node timestamp")
            if start <= t < end:
                key = (t, str(row.get("service")))
                node_by_key.setdefault(key, []).append(row)
        x = np.empty((len(timestamps), len(self.services), len(NODE_FEATURES)), dtype=np.float32)
        demand_target = np.empty((len(timestamps), 1), dtype=np.float32)
        cpu_target = np.empty((len(timestamps), len(self.services), 1), dtype=np.float32)
        for ti, timestamp in enumerate(timestamps):
            demand_rps = arrival_counts[timestamp] / STEP_SEC
            for si, service in enumerate(self.services):
                rows = node_by_key.get((timestamp, service), [])
                if not rows:
                    raise SharedFeatureContractError(f"missing D1 node row: {timestamp},{service}")
                if len(rows) != 1:
                    raise SharedFeatureContractError(
                        f"ambiguous duplicate D1 measurement at {timestamp},{service}"
                    )
                cpu = _number(rows[0].get("cpu_cores"), "cpu_cores")
                replicas = _number(rows[0].get("replicas"), "available replicas")
                if cpu < 0 or replicas < 0 or replicas != math.floor(replicas):
                    raise SharedFeatureContractError(f"invalid D1 measured state: {timestamp},{service}")
                x[ti, si] = (demand_rps, cpu, replicas)
                cpu_target[ti, si, 0] = cpu
            demand_target[ti, 0] = demand_rps
        return np.asarray(timestamps, dtype=np.float64), x, demand_target, cpu_target
