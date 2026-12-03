"""Causal bridge for the frozen GAT-GRU v01 interface.

The bridge deliberately exposes two boundaries:

* ``scientific_window`` accepts only measured or explicitly calibrated channels;
* ``engineering_window`` may use the original model's missing-value convention,
  but labels every imputed channel and is never a scientific parity certificate.

The simulator snapshot contains lifecycle/resource state, not Jaeger spans,
Prometheus memory/network gauges, or dynamic RPC identity.  This module never
silently treats those absent measurements as physical zeros.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

from .observation_adapters import EDGE_FEATURES, GRAPH_EDGES, NODE_FEATURES, SERVICES


class FrozenV01BridgeError(ValueError):
    pass


SCIENTIFIC_PROVENANCE = {"measured", "train_calibrated_validated"}
ENGINEERING_PROVENANCE = SCIENTIFIC_PROVENANCE | {"simulator_proxy", "imputed_model_only"}


def load_authoritative_interface(path: str | Path | None = None) -> dict:
    root = Path(__file__).resolve().parents[2]
    target = Path(path) if path is not None else root / "configs/gatgru/authoritative_gatgru_interface.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    graph = data["graph"]
    if tuple(graph["services"]) != SERVICES:
        raise FrozenV01BridgeError("authoritative service order differs from runtime order")
    if tuple(tuple(e) for e in graph["edges"]) != GRAPH_EDGES:
        raise FrozenV01BridgeError("authoritative edge order differs from runtime order")
    if data["model"]["input_shape"] != [18, 11, 10] or data["model"]["edge_input_shape"] != [18, 15, 3]:
        raise FrozenV01BridgeError("frozen model input shape mismatch")
    return data


def _finite(value: object, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise FrozenV01BridgeError(f"{label} is not numeric") from None
    if not math.isfinite(result):
        raise FrozenV01BridgeError(f"{label} is not finite")
    return result


def _nonnegative(value: object, label: str) -> float:
    result = _finite(value, label)
    if result < 0:
        raise FrozenV01BridgeError(f"{label} must be non-negative")
    return result


class FrozenV01ObservationBridge:
    """Resettable 10-second bridge attached to a real candidate simulator.

    ``record_snapshot`` accepts an optional explicit ``measurement`` packet:
    ``{"node": {service: {feature: value}}, "edge": {"a->b": {...}},
    "provenance": {feature: source}}``.  Without it only lifecycle/resource
    proxies are produced.  The engineering path can run with those proxies;
    the scientific path fails closed when any channel is not measured.
    """

    def __init__(self, services: Sequence[str] = SERVICES, edges: Sequence[tuple[str, str]] = GRAPH_EDGES,
                 *, max_bins: int = 18):
        if tuple(services) != SERVICES or tuple(tuple(e) for e in edges) != GRAPH_EDGES:
            raise FrozenV01BridgeError("service/edge order is not the frozen v01 order")
        if max_bins != 18:
            raise FrozenV01BridgeError("frozen checkpoint requires exactly 18 history bins")
        self.services = SERVICES
        self.edges = GRAPH_EDGES
        self.max_bins = max_bins
        self.reset()

    def reset(self) -> None:
        self._bins: list[dict] = []
        self._snapshots: list[dict] = []
        self._last_action = None

    @staticmethod
    def _edge_key(edge: tuple[str, str]) -> str:
        return f"{edge[0]}->{edge[1]}"

    def _proxy_nodes(self, snapshot: Mapping[str, object], previous: Mapping[str, object] | None,
                     cpu_baseline: Mapping[str, object] | None) -> tuple[dict[str, dict[str, float]], dict[str, str]]:
        states = snapshot.get("services")
        if not isinstance(states, Mapping):
            raise FrozenV01BridgeError("snapshot.services is required")
        now = _finite(snapshot.get("time"), "snapshot.time")
        if previous is None:
            raise FrozenV01BridgeError("first snapshot cannot establish a causal rate")
        dt = now - _finite(previous.get("time"), "previous.time")
        if not math.isclose(dt, 10.0, abs_tol=1e-6):
            raise FrozenV01BridgeError("simulator snapshots must be exactly 10 seconds apart")
        cur_counts = snapshot.get("invocations_enqueued")
        old_counts = previous.get("invocations_enqueued")
        if not isinstance(cur_counts, Mapping) or not isinstance(old_counts, Mapping):
            raise FrozenV01BridgeError("invocations_enqueued counters are required")
        nodes: dict[str, dict[str, float]] = {}
        provenance: dict[str, str] = {}
        for service in self.services:
            state = states.get(service)
            old_state = previous.get("services", {}).get(service) if isinstance(previous.get("services"), Mapping) else None
            if not isinstance(state, Mapping) or not isinstance(old_state, Mapping):
                raise FrozenV01BridgeError(f"missing service state: {service}")
            count_delta = _finite(cur_counts.get(service), f"{service}.invocations_enqueued") - _finite(old_counts.get(service), f"{service}.previous_invocations")
            if count_delta < 0:
                raise FrozenV01BridgeError(f"non-monotone invocation counter: {service}")
            rate = count_delta / dt
            ready = _nonnegative(state.get("ready"), f"{service}.ready")
            if ready != math.floor(ready):
                raise FrozenV01BridgeError(f"{service}.ready is not integral")
            if cpu_baseline is not None:
                base_state = cpu_baseline.get("services", {}).get(service) if isinstance(cpu_baseline.get("services"), Mapping) else None
                base_time = _finite(cpu_baseline.get("time"), "cpu_baseline.time")
                cpu_now = _finite(state.get("cpu_core_seconds"), f"{service}.cpu_core_seconds")
                cpu_old = _finite(base_state.get("cpu_core_seconds"), f"{service}.baseline_cpu_core_seconds") if isinstance(base_state, Mapping) else None
                if cpu_old is None or now - base_time < 40.0 - 1e-6:
                    raise FrozenV01BridgeError("cpu baseline must be at least 40 seconds causal")
                cpu = (cpu_now - cpu_old) / (now - base_time)
                if cpu < 0:
                    raise FrozenV01BridgeError(f"CPU counter decreased: {service}")
                cpu_source = "simulator_proxy"
            else:
                cpu = None
                cpu_source = "missing"
            nodes[service] = {
                "rps_in": rate,
                "rps_in_delta": rate - self._previous_rates.get(service, rate),
                "rps_per_replica": rate / ready if ready > 0 else 0.0,
                "cpu_cores": 0.0 if cpu is None else cpu,
                "replicas": ready,
            }
            provenance.update({
                "rps_in": "simulator_proxy", "rps_in_delta": "simulator_proxy",
                "rps_per_replica": "simulator_proxy", "cpu_cores": cpu_source if cpu is not None else "imputed_model_only",
                "replicas": "simulator_proxy",
            })
        return nodes, provenance

    def record_snapshot(self, snapshot: Mapping[str, object], *, action: Sequence[int] | None = None,
                        measurement: Mapping[str, object] | None = None,
                        cpu_baseline: Mapping[str, object] | None = None) -> None:
        timestamp = _finite(snapshot.get("time"), "snapshot.time")
        if self._snapshots and not math.isclose(timestamp - _finite(self._snapshots[-1].get("time"), "previous.time"), 10.0, abs_tol=1e-6):
            raise FrozenV01BridgeError("history timestamps must be consecutive 10-second bins")
        previous = self._snapshots[-1] if self._snapshots else None
        if previous is None:
            self._snapshots.append(dict(snapshot))
            self._previous_rates = {s: 0.0 for s in self.services}
            return
        nodes, provenance = self._proxy_nodes(snapshot, previous, cpu_baseline)
        explicit_nodes = measurement.get("node", {}) if isinstance(measurement, Mapping) else {}
        explicit_edges = measurement.get("edge", {}) if isinstance(measurement, Mapping) else {}
        explicit_provenance = measurement.get("provenance", {}) if isinstance(measurement, Mapping) else {}
        for service in self.services:
            supplied = explicit_nodes.get(service, {}) if isinstance(explicit_nodes, Mapping) else {}
            if not isinstance(supplied, Mapping):
                supplied = {}
            for name in ("latency_p50_ms", "latency_p95_ms", "mem_mib", "net_rx_kBps", "net_tx_kBps"):
                if name in supplied:
                    nodes[service][name] = _nonnegative(supplied[name], f"{service}.{name}")
                    provenance[name] = str(explicit_provenance.get(name, "measured"))
                else:
                    nodes[service][name] = 0.0
                    provenance[name] = "imputed_model_only"
            for name in NODE_FEATURES:
                if name not in nodes[service]:
                    raise FrozenV01BridgeError(f"bridge failed to produce {service}.{name}")
        edges = {}
        for edge in self.edges:
            key = self._edge_key(edge)
            supplied = explicit_edges.get(key, {}) if isinstance(explicit_edges, Mapping) else {}
            if not isinstance(supplied, Mapping):
                supplied = {}
            edges[key] = {}
            for name in EDGE_FEATURES:
                if name in supplied:
                    edges[key][name] = _nonnegative(supplied[name], f"{key}.{name}")
                    provenance[name] = str(explicit_provenance.get(name, "measured"))
                else:
                    edges[key][name] = 0.0
                    provenance[name] = "imputed_model_only"
        node_rows = [{name: nodes[s][name] for name in NODE_FEATURES} for s in self.services]
        edge_rows = [{name: edges[self._edge_key(e)][name] for name in EDGE_FEATURES} for e in self.edges]
        self._bins.append({"timestamp": timestamp, "node": node_rows, "edge": edge_rows,
                           "provenance": provenance, "action": None if action is None else tuple(action)})
        self._bins = self._bins[-self.max_bins:]
        self._snapshots.append(dict(snapshot))
        self._previous_rates = {s: nodes[s]["rps_in"] for s in self.services}

    def _window(self, allowed: set[str]) -> dict:
        if len(self._bins) != self.max_bins:
            raise FrozenV01BridgeError(f"need 18 complete bins, got {len(self._bins)}")
        provenance = {}
        for name in (*NODE_FEATURES, *EDGE_FEATURES):
            values = {b["provenance"].get(name, "missing") for b in self._bins}
            if not values.issubset(allowed):
                raise FrozenV01BridgeError(f"channel {name} has unsupported provenance: {sorted(values)}")
            provenance[name] = sorted(values)[0] if len(values) == 1 else "mixed"
        timestamps = np.asarray([b["timestamp"] for b in self._bins], dtype=np.float64)
        if not np.allclose(np.diff(timestamps), 10.0, atol=1e-6):
            raise FrozenV01BridgeError("window timestamps are not causal 10-second bins")
        node = np.asarray([[[row[name] for name in NODE_FEATURES] for row in b["node"]] for b in self._bins], dtype=np.float32)
        edge = np.asarray([[[row[name] for name in EDGE_FEATURES] for row in b["edge"]] for b in self._bins], dtype=np.float32)
        if node.shape != (18, 11, 10) or edge.shape != (18, 15, 3) or not np.isfinite(node).all() or not np.isfinite(edge).all():
            raise FrozenV01BridgeError("v01 bridge tensor shape or finiteness failure")
        return {"timestamp": timestamps, "node": node, "edge": edge,
                "provenance": provenance, "actions": [b["action"] for b in self._bins],
                "out_of_support": allowed != SCIENTIFIC_PROVENANCE}

    def engineering_window(self) -> dict:
        return self._window(ENGINEERING_PROVENANCE)

    def scientific_window(self) -> dict:
        return self._window(SCIENTIFIC_PROVENANCE)


class RealV01ObservationBridge:
    """Pass-through adapter for rows already produced by original v01 code.

    It performs only order, timestamp, finiteness and provenance checks.  It
    does not recompute Jaeger semantics or refit scalers, which makes it usable
    for a golden regression against the original preprocessed D1 arrays.
    """

    def __init__(self):
        self._bins: list[dict] = []

    def reset(self) -> None:
        self._bins.clear()

    def record_preprocessed_bin(self, timestamp: float, node_rows: Sequence[Mapping[str, object]],
                                edge_rows: Sequence[Mapping[str, object]], *, provenance: str = "measured",
                                action: Sequence[int] | None = None) -> None:
        if len(node_rows) != 11 or len(edge_rows) != 15:
            raise FrozenV01BridgeError("real rows must contain 11 nodes and 15 edges")
        ts = _finite(timestamp, "real.timestamp")
        if self._bins and not math.isclose(ts - self._bins[-1]["timestamp"], 10.0, abs_tol=1e-6):
            raise FrozenV01BridgeError("real bins must be consecutive 10-second timestamps")
        node = []
        for row in node_rows:
            if set(row) != set(NODE_FEATURES):
                raise FrozenV01BridgeError("real node feature names/order do not match v01")
            node.append({name: _finite(row[name], f"real.node.{name}") for name in NODE_FEATURES})
        edge = []
        for row in edge_rows:
            if set(row) != set(EDGE_FEATURES):
                raise FrozenV01BridgeError("real edge feature names/order do not match v01")
            edge.append({name: _nonnegative(row[name], f"real.edge.{name}") for name in EDGE_FEATURES})
        self._bins.append({"timestamp": ts, "node": node, "edge": edge,
                           "provenance": {name: provenance for name in (*NODE_FEATURES, *EDGE_FEATURES)},
                           "action": None if action is None else tuple(action)})
        self._bins = self._bins[-18:]

    def window(self) -> dict:
        if len(self._bins) != 18:
            raise FrozenV01BridgeError(f"need 18 real bins, got {len(self._bins)}")
        timestamps = np.asarray([b["timestamp"] for b in self._bins], dtype=np.float64)
        node = np.asarray([[[row[name] for name in NODE_FEATURES] for row in b["node"]] for b in self._bins], dtype=np.float32)
        edge = np.asarray([[[row[name] for name in EDGE_FEATURES] for row in b["edge"]] for b in self._bins], dtype=np.float32)
        if node.shape != (18, 11, 10) or edge.shape != (18, 15, 3):
            raise FrozenV01BridgeError("real v01 window shape mismatch")
        return {"timestamp": timestamps, "node": node, "edge": edge,
                "provenance": {name: "measured" for name in (*NODE_FEATURES, *EDGE_FEATURES)},
                "actions": [b["action"] for b in self._bins], "out_of_support": False}


class SimulatorEngineeringProvider:
    """Notebook-compatible provider for explicitly research-only smoke runs."""

    def __init__(self, *, sim, services=SERVICES, edges=GRAPH_EDGES, feature_contract=None):
        self.sim = sim
        self.bridge = FrozenV01ObservationBridge(services, edges)
        self.bridge.record_snapshot(sim.snapshot())

    def record(self, seconds: float) -> None:
        if not math.isclose(float(seconds), 10.0, abs_tol=1e-6):
            raise FrozenV01BridgeError("engineering provider samples only 10-second bins")
        self.bridge.record_snapshot(self.sim.snapshot())

    def window(self) -> dict:
        return self.bridge.engineering_window()

