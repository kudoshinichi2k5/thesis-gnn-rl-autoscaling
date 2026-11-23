"""Convert Digital Twin measurements to the frozen GAT-GRU input contract."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


class MeasurementContractError(ValueError):
    """Raised when Twin measurements do not match the checkpoint contract."""


@dataclass(frozen=True)
class MeasurementBridgeConfig:
    """Global TRAIN-fitted bridge; it is deliberately not workload-labelled."""

    c_op_global: float = 0.12527599
    p_hop: float = 0.10

    def __post_init__(self):
        if not 0 < self.c_op_global <= 1:
            raise MeasurementContractError("c_op_global must be in (0, 1]")
        if not 0 < self.p_hop <= 1:
            raise MeasurementContractError("p_hop must be in (0, 1]")


class TwinMeasurementAdapter:
    """Adapt operational Twin rates to sampled-span rates before checkpoint scaling.

    The adapter never changes CPU, memory, latency, ratio, error, or replica
    features. D0 data must use ``source_units='sampled'`` and is copied
    unchanged.
    """

    _NODE_RATE_FEATURES = frozenset(
        {"rps_in", "rps_in_delta", "rps_per_replica"}
    )
    _KNOWN_NODE_FEATURES = frozenset(
        {
            "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
            "latency_p95_ms", "error_rate", "cpu_cores", "cpu_util_request",
            "cpu_throttle_ratio", "cpu_sidecar_cores", "mem_mib",
            "net_rx_kBps", "net_tx_kBps", "replicas", "restarts_delta",
        }
    )
    _KNOWN_EDGE_FEATURES = frozenset(
        {"call_rate", "call_ratio", "edge_error_rate", "edge_latency_p95_ms"}
    )

    def __init__(
        self,
        services,
        edges,
        node_features,
        edge_features,
        config: MeasurementBridgeConfig | None = None,
    ):
        self.services = tuple(services)
        self.edges = tuple(tuple(edge) for edge in edges)
        self.node_features = tuple(node_features)
        self.edge_features = tuple(edge_features)
        self.config = config or MeasurementBridgeConfig()
        if len(set(self.node_features)) != len(self.node_features):
            raise MeasurementContractError("node feature order contains duplicates")
        if len(set(self.edge_features)) != len(self.edge_features):
            raise MeasurementContractError("edge feature order contains duplicates")
        if not set(self.node_features) <= self._KNOWN_NODE_FEATURES:
            raise MeasurementContractError("unknown node feature in unit contract")
        if not set(self.edge_features) <= self._KNOWN_EDGE_FEATURES:
            raise MeasurementContractError("unknown edge feature in unit contract")

    def validate_feature_order(self, node_features, edge_features):
        """Validate names supplied by a Twin serializer against the checkpoint."""
        if tuple(node_features) != self.node_features:
            raise MeasurementContractError("node feature order mismatch")
        if tuple(edge_features) != self.edge_features:
            raise MeasurementContractError("edge feature order mismatch")

    def _validate(self, node_raw, edge_raw, source_units):
        if source_units not in {"operational", "sampled"}:
            raise MeasurementContractError(
                "source_units must be 'operational' or 'sampled'"
            )
        node = np.asarray(node_raw)
        edge = np.asarray(edge_raw)
        if node.ndim != 4 or edge.ndim != 4:
            raise MeasurementContractError("node and edge inputs must be rank-4")
        if node.shape[0:3] != (node.shape[0], node.shape[1], len(self.services)):
            raise MeasurementContractError("node service axis does not match contract")
        if edge.shape[:2] != node.shape[:2]:
            raise MeasurementContractError("node and edge batch/time axes differ")
        if edge.shape[2] != len(self.edges):
            raise MeasurementContractError("edge axis does not match contract")
        if node.shape[-1] != len(self.node_features):
            raise MeasurementContractError("node feature axis does not match contract")
        if edge.shape[-1] != len(self.edge_features):
            raise MeasurementContractError("edge feature axis does not match contract")
        if not np.isfinite(node).all() or not np.isfinite(edge).all():
            raise MeasurementContractError("Twin measurements contain NaN or Inf")
        if "frontend" not in self.services:
            raise MeasurementContractError("contract is missing frontend")
        return node.astype(np.float32, copy=True), edge.astype(np.float32, copy=True)

    def adapt(self, node_raw, edge_raw, source_units="operational"):
        """Return raw sampled-scale arrays, ready for ``GATGRUPredictor.predict``."""
        node, edge = self._validate(node_raw, edge_raw, source_units)
        if source_units == "sampled":
            return node, edge

        service_factors = np.full(
            len(self.services), self.config.p_hop, dtype=np.float32
        )
        service_factors[self.services.index("frontend")] = self.config.c_op_global
        for index, name in enumerate(self.node_features):
            if name in self._NODE_RATE_FEATURES:
                node[..., index] *= service_factors
        if "call_rate" in self.edge_features:
            edge[..., self.edge_features.index("call_rate")] *= self.config.p_hop
        return node, edge

    def frontend_operation_rps_to_sampled(self, operation_rps):
        """Convert Twin offered frontend operation RPS without an oracle label."""
        values = np.asarray(operation_rps, dtype=np.float32)
        if not np.isfinite(values).all():
            raise MeasurementContractError("operation_rps contains NaN or Inf")
        return values * self.config.c_op_global

    def sampled_service_rps_to_operational(self, sampled_rps):
        """Convert sampled service RPS back to operational service-operation RPS."""
        values = np.asarray(sampled_rps, dtype=np.float32)
        if values.ndim < 1 or values.shape[-1] != len(self.services):
            raise MeasurementContractError(
                "sampled_rps must end with the checkpoint service axis"
            )
        if not np.isfinite(values).all():
            raise MeasurementContractError("sampled_rps contains NaN or Inf")
        factors = np.full(len(self.services), self.config.p_hop, dtype=np.float32)
        factors[self.services.index("frontend")] = self.config.c_op_global
        return values / factors
