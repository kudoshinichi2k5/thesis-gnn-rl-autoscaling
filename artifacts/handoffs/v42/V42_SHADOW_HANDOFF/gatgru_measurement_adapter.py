"""D1 observed-span rate bridge for the frozen GAT-GRU feature contract.

IMPORTANT: The actual frozen D1 model was fitted on Jaeger *observed* span
counts divided by 10 seconds (no 10x correction by default). A mesh setting
of randomSamplingPercentage=10 does NOT prove a per-span observation factor.

`sampled` means caller supplies arrays already in the trained observed-span
units. `operational_diagnostic` is an explicit non-validated sensitivity
projection only. It can NEVER establish scientific train/serve parity.

No values here are fitted; no memory/network/latency is imputed or fabricated.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np


class MeasurementContractError(ValueError):
    """Raised for unknown sampling semantics, shapes or feature definitions."""


@dataclass(frozen=True)
class MeasurementBridgeConfig:
    """EXPLICIT, UNVERIFIED factors used only in diagnostic rate projections.

    Never treat an Istio 10% *configured* rate or a frontend client/span ratio
    as a verified factor without independent trace-propagation evidence.
    """

    c_op_global: float | None = None
    p_hop: float | None = None

    def __post_init__(self):
        for key, value in (("c_op_global", self.c_op_global), ("p_hop", self.p_hop)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                      or not math.isfinite(value) or not 0 < value <= 1):
                raise MeasurementContractError(f"{key} must be finite in (0,1] when supplied")


class TwinMeasurementAdapter:
    """Strict shape/order checks and explicit rate-domain transformations.

    The production/main PPO path must never pass simulator telemetry as
    `sampled` unless a separately verified observer supplies that provenance.
    """

    _KNOWN_NODE_FEATURES = frozenset({
        "rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
        "latency_p95_ms", "error_rate", "cpu_cores", "cpu_util_request",
        "cpu_throttle_ratio", "cpu_sidecar_cores", "mem_mib",
        "net_rx_kBps", "net_tx_kBps", "replicas", "restarts_delta",
    })
    _KNOWN_EDGE_FEATURES = frozenset({
        "call_rate", "call_ratio", "edge_error_rate", "edge_latency_p95_ms",
    })

    def __init__(self, services, edges, node_features, edge_features,
                 config: MeasurementBridgeConfig | None = None):
        self.services = tuple(services)
        self.edges = tuple(tuple(edge) for edge in edges)
        self.node_features = tuple(node_features)
        self.edge_features = tuple(edge_features)
        self.config = config
        if len(set(self.services)) != len(self.services):
            raise MeasurementContractError("duplicate services")
        if len(set(self.edges)) != len(self.edges):
            raise MeasurementContractError("duplicate edges")
        if any(a not in self.services or b not in self.services for a, b in self.edges):
            raise MeasurementContractError("edge refers to unknown service")
        if len(set(self.node_features)) != len(self.node_features):
            raise MeasurementContractError("node feature order contains duplicates")
        if len(set(self.edge_features)) != len(self.edge_features):
            raise MeasurementContractError("edge feature order contains duplicates")
        if not set(self.node_features) <= self._KNOWN_NODE_FEATURES:
            raise MeasurementContractError("unknown node feature in unit contract")
        if not set(self.edge_features) <= self._KNOWN_EDGE_FEATURES:
            raise MeasurementContractError("unknown edge feature in unit contract")
        self.last_provenance = None

    def validate_feature_order(self, node_features, edge_features):
        if tuple(node_features) != self.node_features:
            raise MeasurementContractError("node feature order mismatch")
        if tuple(edge_features) != self.edge_features:
            raise MeasurementContractError("edge feature order mismatch")

    def _validate(self, node_raw, edge_raw):
        node = np.asarray(node_raw)
        edge = np.asarray(edge_raw)
        if node.ndim != 4 or edge.ndim != 4:
            raise MeasurementContractError("node and edge inputs must be rank-4")
        if node.shape[2] != len(self.services):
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

    def _diagnostic_factors(self):
        if (self.config is None or self.config.c_op_global is None
                or self.config.p_hop is None):
            raise MeasurementContractError(
                "Unverified D1 sampling conversion: explicit diagnostic factors "
                "required; a configured Istio 10% rate is not measured parity")
        factors = np.full(len(self.services), self.config.p_hop, dtype=np.float32)
        factors[self.services.index("frontend")] = self.config.c_op_global
        return factors

    def adapt(self, node_raw, edge_raw, source_units=None):
        """Return raw checkpoint feature units, before frozen checkpoint scaler.

        sampled:       EXPLICIT identity for genuinely D1-equivalent Jaeger observed-span
                       features; the caller is responsible for source provenance.
        operational:   Forbidden; ambiguous, unsafe implicit conversion.
        operational_diagnostic: Explicit projection for sensitivity analysis,
                       NOT suitable as a parity certificate or PPO main training.
        """
        if source_units not in ("sampled", "operational_diagnostic"):
            raise MeasurementContractError(
                "Unknown/unverified source_units. Use 'sampled' only with real "
                "observed-span features, or 'operational_diagnostic' for simulations")
        node, edge = self._validate(node_raw, edge_raw)
        if source_units == "sampled":
            self.last_provenance = {"status": "CALLER_ATTESTED_SAMPLED_INPUT",
                                    "operation": "identity", "training_parity_verified": False}
            return node, edge
        factors = self._diagnostic_factors()
        # Enforce D1 feature equations, not just rate scaling.
        if "rps_in" not in self.node_features and (
                "rps_per_replica" in self.node_features or "call_ratio" in self.edge_features):
            raise MeasurementContractError("operational diagnostic requires rps_in for derived ratios")
        for name in ("rps_in", "rps_in_delta"):
            if name in self.node_features:
                node[..., self.node_features.index(name)] *= factors
        if "rps_per_replica" in self.node_features:
            if "replicas" not in self.node_features:
                raise MeasurementContractError("rps_per_replica requires replicas")
            rps = node[..., self.node_features.index("rps_in")]
            replicas = node[..., self.node_features.index("replicas")]
            node[..., self.node_features.index("rps_per_replica")] = rps / np.maximum(replicas, 1)
        if "call_rate" in self.edge_features:
            edge[..., self.edge_features.index("call_rate")] *= self.config.p_hop
        if "call_ratio" in self.edge_features:
            if "call_rate" not in self.edge_features:
                raise MeasurementContractError("call_ratio requires call_rate")
            source_idx = np.asarray([self.services.index(a) for a, _ in self.edges], dtype=int)
            sampled_caller_rps = node[..., source_idx, self.node_features.index("rps_in")]
            sampled_edge_rate = edge[..., self.edge_features.index("call_rate")]
            ratio = np.zeros_like(sampled_edge_rate)
            np.divide(sampled_edge_rate, sampled_caller_rps,
                      out=ratio, where=sampled_caller_rps > 0)
            edge[..., self.edge_features.index("call_ratio")] = ratio
        self.last_provenance = {
            "status": "UNVERIFIED_SAMPLING_PROJECTION_DIAGNOSTIC_ONLY",
            "training_parity_verified": False,
            "c_op_global": self.config.c_op_global,
            "p_hop": self.config.p_hop,
            "memory_network_latency_imputed": False,
        }
        return node, edge

    def frontend_operation_rps_to_sampled(self, operation_rps):
        """Diagnostic estimate only; NOT an observed-span rate measurement."""
        factors = self._diagnostic_factors()
        values = np.asarray(operation_rps, dtype=np.float32)
        if not np.isfinite(values).all():
            raise MeasurementContractError("operation_rps contains NaN or Inf")
        return values * factors[self.services.index("frontend")]

    def sampled_service_rps_to_operational(self, sampled_rps):
        """Diagnostic inverse only; not a scientifically identified conversion."""
        factors = self._diagnostic_factors()
        values = np.asarray(sampled_rps, dtype=np.float32)
        if values.ndim < 1 or values.shape[-1] != len(self.services):
            raise MeasurementContractError("sampled_rps must end with the checkpoint service axis")
        if not np.isfinite(values).all():
            raise MeasurementContractError("sampled_rps contains NaN or Inf")
        return values / factors
