"""Strict real/simulator observation adapters for Feature Contract v2.

The adapters share one tensor order and reject missing or ambiguous channels.
They are software integration components, not a scientific parity certificate.
No unobserved value is replaced with zero.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = ROOT / "configs" / "gatgru" / "feature_contract_v02.json"
NODE_FEATURES = (
    "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
    "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
    "net_tx_kBps", "replicas",
)
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")
SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
    "redis-cart", "shippingservice",
)
GRAPH_EDGES = (
    ("frontend", "productcatalogservice"), ("frontend", "currencyservice"),
    ("frontend", "cartservice"), ("frontend", "recommendationservice"),
    ("frontend", "shippingservice"), ("frontend", "checkoutservice"),
    ("frontend", "adservice"), ("recommendationservice", "productcatalogservice"),
    ("checkoutservice", "paymentservice"), ("checkoutservice", "productcatalogservice"),
    ("checkoutservice", "shippingservice"), ("checkoutservice", "emailservice"),
    ("checkoutservice", "currencyservice"), ("checkoutservice", "cartservice"),
    ("cartservice", "redis-cart"),
)
SCALABLE_SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
    "shippingservice",
)
CONTROLLED_INDICES = tuple(SERVICES.index(name) for name in SCALABLE_SERVICES)
assert len(CONTROLLED_INDICES) == 10 and SERVICES.index("redis-cart") not in CONTROLLED_INDICES


class ContractV2Error(ValueError):
    """Raised when an observation cannot satisfy the v2 contract."""


def load_contract(path: str | Path = CONTRACT_PATH) -> dict:
    contract = json.loads(Path(path).read_text(encoding="utf-8"))
    node = [x["name"] for x in contract["features"]["node"]]
    edge = [x["name"] for x in contract["features"]["edge"]]
    if node != list(NODE_FEATURES) or edge != list(EDGE_FEATURES):
        raise ContractV2Error("Feature Contract v2 order or cardinality mismatch")
    if len(node) != 10 or len(edge) != 3:
        raise ContractV2Error("Feature Contract v2 must contain exactly 10+3 features")
    return contract


def _finite(value: object, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ContractV2Error(f"{label} is not numeric") from None
    if not np.isfinite(result):
        raise ContractV2Error(f"{label} is not finite")
    return result


def _matrix(rows: Sequence[Mapping[str, object]], names: Sequence[str], label: str) -> np.ndarray:
    if len(rows) == 0:
        raise ContractV2Error(f"{label} is empty")
    out = np.empty((len(rows), len(names)), dtype=np.float32)
    for i, row in enumerate(rows):
        for j, name in enumerate(names):
            if name not in row or row[name] is None:
                raise ContractV2Error(f"missing {label} feature {name} at row {i}")
            out[i, j] = _finite(row[name], f"{label}.{name}[{i}]")
    return out


class CausalHistoryV2:
    """Collect exactly 18 strictly causal, timestamped graph bins."""

    def __init__(self, services: Sequence[str] = SERVICES, edges: Sequence[tuple[str, str]] = GRAPH_EDGES):
        self.services = tuple(services)
        self.edges = tuple(tuple(e) for e in edges)
        if self.services != SERVICES or self.edges != GRAPH_EDGES:
            raise ContractV2Error("service/edge order must match the versioned graph contract")
        self._bins: list[dict] = []
        self._last_timestamp: float | None = None

    def reset(self) -> None:
        self._bins.clear()
        self._last_timestamp = None

    def append(self, timestamp: float, node_rows: Sequence[Mapping[str, object]],
               edge_rows: Sequence[Mapping[str, object]], *, provenance: str,
               action: Sequence[int] | None = None) -> None:
        ts = _finite(timestamp, "timestamp")
        if self._last_timestamp is not None and not math.isclose(ts - self._last_timestamp, 10.0, abs_tol=1e-6):
            raise ContractV2Error("history bins must be consecutive 10-second timestamps")
        if len(node_rows) != len(self.services):
            raise ContractV2Error("node service population does not match contract")
        if len(edge_rows) != len(self.edges):
            raise ContractV2Error("edge population does not match graph")
        node = _matrix(node_rows, NODE_FEATURES, "node")
        edge = _matrix(edge_rows, EDGE_FEATURES, "edge")
        for index, name in enumerate(NODE_FEATURES):
            if name != "rps_in_delta" and np.any(node[:, index] < 0):
                raise ContractV2Error(f"{name} must be non-negative")
        if np.any(edge < 0):
            raise ContractV2Error("edge rate/latency features must be non-negative")
        self._bins.append({"timestamp": ts, "node": node, "edge": edge,
                           "provenance": provenance, "action": None if action is None else tuple(action)})
        self._last_timestamp = ts
        del self._bins[:-18]

    def window(self) -> dict:
        if len(self._bins) != 18:
            raise ContractV2Error(f"need exactly 18 bins, got {len(self._bins)}")
        if any(b["provenance"] not in ("measured", "train_calibrated_validated") for b in self._bins):
            raise ContractV2Error("window contains uncertified provenance")
        timestamps = np.asarray([b["timestamp"] for b in self._bins], dtype=np.float64)
        node = np.stack([b["node"] for b in self._bins]).astype(np.float32)
        edge = np.stack([b["edge"] for b in self._bins]).astype(np.float32)
        return {"timestamp": timestamps, "node": node, "edge": edge,
                "provenance": {name: self._bins[-1]["provenance"]
                                for name in (*NODE_FEATURES, *EDGE_FEATURES)},
                "actions": [b["action"] for b in self._bins],
                "out_of_support": False}


class RealObservationAdapter:
    """Adapter for already aligned real TRAIN/VALID rows.

    Alignment and source provenance must be performed by the caller from
    Prometheus/Jaeger/Kubernetes exports. The adapter refuses to infer them.
    """

    def __init__(self, services: Sequence[str] = SERVICES, edges: Sequence[tuple[str, str]] = GRAPH_EDGES):
        self.history = CausalHistoryV2(services, edges)

    def add_aligned_bin(self, timestamp: float, node_rows, edge_rows, *, split: str,
                        source_ids: Mapping[str, str] | None = None) -> None:
        if split not in {"TRAIN", "VALID"}:
            raise ContractV2Error("only TRAIN and VALID are accepted")
        if not source_ids or set(source_ids) != set((*NODE_FEATURES, *EDGE_FEATURES)):
            raise ContractV2Error("every feature requires a source id and lineage")
        provenance = "train_calibrated_validated" if split == "TRAIN" else "measured"
        self.history.append(timestamp, node_rows, edge_rows, provenance=provenance)


class SimulatorObservationAdapter:
    """Adapter for simulator snapshots carrying v2-equivalent measurements.

    Existing request-stage snapshots do not contain all v2 channels; passing
    one therefore fails closed instead of fabricating memory/network/edges.
    """

    def __init__(self, services: Sequence[str] = SERVICES, edges: Sequence[tuple[str, str]] = GRAPH_EDGES):
        self.history = CausalHistoryV2(services, edges)

    def record_snapshot(self, snapshot: Mapping[str, object], *, action: Sequence[int] | None = None,
                        calibration_approval: Mapping[str, object] | None = None) -> None:
        timestamp = snapshot.get("time")
        nodes = snapshot.get("node_features")
        edges = snapshot.get("edge_features")
        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            raise ContractV2Error("simulator snapshot lacks explicit node_features rows")
        if not isinstance(edges, Sequence) or isinstance(edges, (str, bytes)):
            raise ContractV2Error("simulator snapshot lacks explicit edge_features rows")
        if isinstance(calibration_approval, bool):
            raise ContractV2Error("boolean calibration approval is not accepted")
        if calibration_approval is not None:
            required = {"fit_split", "evidence_sha256", "source_ids", "approved_by"}
            if set(calibration_approval) < required or calibration_approval.get("fit_split") != "TRAIN":
                raise ContractV2Error("calibration approval lacks TRAIN evidence and source lineage")
            provenance = "train_calibrated_validated"
        else:
            provenance = "simulator_unvalidated"
        self.history.append(timestamp, nodes, edges, provenance=provenance, action=action)


def run_forecast_and_build_105d(predictor, history: Mapping[str, object], current_65: Sequence[float],
                                services: Sequence[str] = SERVICES,
                                scalable_services: Sequence[str] = SCALABLE_SERVICES) -> np.ndarray:
    """Run an injected GAT-GRU predictor and form the unchanged PPO 105D vector."""
    current = np.asarray(current_65, dtype=np.float32)
    if current.shape != (65,) or not np.isfinite(current).all():
        raise ContractV2Error("current operational observation must be finite 65D")
    node = np.asarray(history["node"], dtype=np.float32)
    edge = np.asarray(history["edge"], dtype=np.float32)
    if node.shape != (18, len(services), 10) or edge.shape != (18, 15, 3):
        raise ContractV2Error("history tensor is not 18 x 11 x 10 + 18 x 15 x 3")
    if not np.isfinite(node).all() or not np.isfinite(edge).all():
        raise ContractV2Error("history contains nonfinite values")
    forecast = np.asarray(predictor.predict(node[None], edge[None]), dtype=np.float32)
    if forecast.shape != (1, 6, len(services), 2) or not np.isfinite(forecast).all():
        raise ContractV2Error("predictor output must be (1,6,11,2)")
    index = {name: i for i, name in enumerate(services)}
    tail = []
    for service in scalable_services:
        for horizon in (2, 5):
            tail.extend((forecast[0, horizon, index[service], 1], forecast[0, horizon, index[service], 0]))
    result = np.concatenate((current, np.asarray(tail, dtype=np.float32)))
    if result.shape != (105,) or not np.isfinite(result).all():
        raise ContractV2Error("PPO observation is not finite 105D")
    return result

