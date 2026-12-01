"""Evidence-scoped action-conditioned observer candidate for the 105D track.

This module deliberately does not manufacture GAT-GRU tensors.  It emits a
full channel ledger with explicit unavailable/proxy states and can only read
events whose timestamps are <= the requested right boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from statistics import median
from typing import Any, Mapping

SERVICES = ("frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
            "emailservice", "paymentservice", "productcatalogservice",
            "recommendationservice", "redis-cart", "shippingservice")
EDGES = (("frontend", "productcatalogservice"), ("frontend", "currencyservice"),
         ("frontend", "cartservice"), ("frontend", "recommendationservice"),
         ("frontend", "shippingservice"), ("frontend", "checkoutservice"),
         ("frontend", "adservice"), ("recommendationservice", "productcatalogservice"),
         ("checkoutservice", "paymentservice"), ("checkoutservice", "productcatalogservice"),
         ("checkoutservice", "shippingservice"), ("checkoutservice", "emailservice"),
         ("checkoutservice", "currencyservice"), ("checkoutservice", "cartservice"),
         ("cartservice", "redis-cart"))
NODE_FEATURES = ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
                 "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
                 "net_tx_kBps", "replicas")
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")


@dataclass(frozen=True)
class Channel:
    value: float | None
    status: str
    provenance: str
    reason: str | None = None


class CandidateGATGRU10x3History:
    """Causal, resettable channel ledger; not a certified observer."""

    schema = "gd069-candidate-observer-v1"

    def __init__(self, sim=None, services=SERVICES, edges=EDGES, feature_contract=None,
                 *, window_seconds: float = 10.0) -> None:
        if window_seconds != 10.0:
            raise ValueError("the frozen contract requires 10-second bins")
        if tuple(services) != SERVICES or tuple(tuple(e) for e in edges) != EDGES:
            raise ValueError("services/edges differ from the frozen graph order")
        self.sim = sim
        self.services = tuple(services)
        self.edges = tuple(edges)
        self.feature_contract = feature_contract
        self.window_seconds = 10.0
        self.reset()

    def reset(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._resources: list[dict[str, Any]] = []
        self._actions: list[dict[str, Any]] = []
        self._fit: dict[str, Any] | None = None
        self._cursor = 0.0
        self._last_window: dict[str, Any] | None = None

    def fit_train(self, records: list[Mapping[str, Any]]) -> dict[str, Any]:
        """Fit only provenance summaries from TRAIN; no proxy converts stage to Jaeger."""
        if not isinstance(records, list) or not records:
            raise ValueError("TRAIN records are required")
        if any(r.get("split") != "TRAIN" for r in records):
            raise ValueError("fit_train accepts TRAIN records only")
        stage_rates = [float(r["stage_rate"]) for r in records
                       if isinstance(r.get("stage_rate"), (int, float)) and math.isfinite(float(r["stage_rate"]))]
        self._fit = {
            "status": "PARTIAL_TRAIN_FIT_RESOURCE_AND_STAGE_SUMMARY_ONLY",
            "records": len(records),
            "run_ids": sorted({str(r.get("run_id")) for r in records}),
            "stage_rate_median": median(stage_rates) if stage_rates else None,
            "uses_valid": False,
            "stage_to_jaeger_conversion": False,
            "provenance_sha256": hashlib.sha256(json.dumps(records, sort_keys=True, default=str).encode()).hexdigest(),
        }
        return dict(self._fit)

    def add_event(self, *, timestamp: float, service: str, duration_ms: float | None = None,
                  caller: str | None = None, provenance: str = "simulated_stage_event") -> None:
        self._check_time(timestamp)
        if service not in SERVICES or caller is not None and (caller, service) not in EDGES:
            raise ValueError("service/caller is outside frozen graph")
        if duration_ms is not None and (not math.isfinite(float(duration_ms)) or duration_ms < 0):
            raise ValueError("duration_ms must be finite and non-negative")
        self._events.append({"timestamp": float(timestamp), "service": service,
                             "duration_ms": duration_ms, "caller": caller,
                             "provenance": provenance})

    def add_resource(self, *, timestamp: float, service: str, cpu_cores: float | None = None,
                     mem_mib: float | None = None, net_rx_kBps: float | None = None,
                     net_tx_kBps: float | None = None, available_replicas: int | None = None,
                     provenance_role: str = "simulated",
                     source_id: str | None = None, clock_domain: str | None = None,
                     query_lineage: str | None = None) -> None:
        self._check_time(timestamp)
        if service not in SERVICES:
            raise ValueError("unknown service")
        values = {"cpu_cores": cpu_cores, "mem_mib": mem_mib, "net_rx_kBps": net_rx_kBps,
                  "net_tx_kBps": net_tx_kBps, "available_replicas": available_replicas}
        for key, value in values.items():
            if value is not None and (isinstance(value, bool) or not math.isfinite(float(value)) or float(value) < 0):
                raise ValueError(f"invalid {key}")
        if available_replicas is not None and int(available_replicas) != available_replicas:
            raise ValueError("available_replicas must be integral")
        allowed = {"simulated", "proxy", "measured", "train_calibrated_validated"}
        if provenance_role not in allowed:
            raise ValueError("invalid resource provenance_role")
        if provenance_role == "measured" and not all((source_id, clock_domain, query_lineage)):
            raise ValueError("measured resources require source_id, clock_domain and query_lineage")
        self._resources.append({"timestamp": float(timestamp), "service": service, **values})
        self._resources[-1].update({"provenance_role": provenance_role, "source_id": source_id,
                                    "clock_domain": clock_domain, "query_lineage": query_lineage})

    def add_action(self, *, timestamp: float, action: Mapping[str, int]) -> None:
        self._check_time(timestamp)
        if set(action) - set(SERVICES) or any(v not in (-1, 0, 1) for v in action.values()):
            raise ValueError("action must use frozen service order and deltas -1/0/1")
        self._actions.append({"timestamp": float(timestamp), "action": dict(action)})

    def emit_bin(self, *, end_timestamp: float) -> dict[str, Any]:
        """Emit [end-10,end) values; future events/resources are never visible."""
        self._check_time(end_timestamp)
        start = float(end_timestamp) - self.window_seconds
        if start < 0 or not math.isclose(end_timestamp % 10.0, 0.0, abs_tol=1e-7):
            raise ValueError("end_timestamp must be a non-negative 10-second boundary")
        events = [e for e in self._events if start <= e["timestamp"] < end_timestamp]
        resources = [r for r in self._resources if r["timestamp"] <= end_timestamp]
        nodes: dict[str, dict[str, Channel]] = {}
        for service in SERVICES:
            ev = [e for e in events if e["service"] == service]
            rs = [r for r in resources if r["service"] == service]
            latest = max(rs, key=lambda r: r["timestamp"]) if rs else {}
            rates = len(ev) / self.window_seconds
            durations = [float(e["duration_ms"]) for e in ev if e["duration_ms"] is not None]
            resource_role = latest.get("provenance_role", "simulated")
            resource_provenance = latest.get("source_id") or "simulator_resource_event"
            nodes[service] = {
                "rps_in": Channel(None, "unavailable", "simulated_stage_event", "not sampled Jaeger"),
                "rps_in_delta": Channel(None, "unavailable", "simulated_stage_event", "no prior D1-equivalent span bin"),
                "rps_per_replica": Channel(None, "unavailable", "simulated_stage_event", "depends on unavailable rps_in"),
                "latency_p50_ms": Channel(None, "unavailable", "stage_event", "not sampled server-span latency"),
                "latency_p95_ms": Channel(None, "unavailable", "stage_event", "not sampled server-span latency"),
                "cpu_cores": self._channel(latest.get("cpu_cores"), resource_role, resource_provenance),
                "mem_mib": self._channel(latest.get("mem_mib"), resource_role, resource_provenance),
                "net_rx_kBps": self._channel(latest.get("net_rx_kBps"), resource_role, resource_provenance),
                "net_tx_kBps": self._channel(latest.get("net_tx_kBps"), resource_role, resource_provenance),
                "replicas": self._channel(latest.get("available_replicas"), resource_role, resource_provenance),
                "_diagnostic_stage_rate": Channel(rates, "proxy", "simulated_stage_event", "not a frozen input"),
                "_diagnostic_stage_p95_ms": Channel(self._p95(durations), "proxy", "simulated_stage_event", "not a frozen input"),
            }
        edges = {f"{a}->{b}": {"call_rate": Channel(None, "unavailable", "no_dynamic_parent_identity", "declared stage order is insufficient"),
                               "call_ratio": Channel(None, "unavailable", "no_dynamic_parent_identity", "source sampled count unavailable"),
                               "edge_latency_p95_ms": Channel(None, "unavailable", "no_dynamic_parent_identity", "not sampled edge span")}
                for a, b in EDGES}
        return {"schema": self.schema, "start": start, "end": float(end_timestamp),
                "nodes": nodes, "edges": edges, "fit": self._fit,
                "actions_visible": [a for a in self._actions if a["timestamp"] <= end_timestamp],
                "gat_input_ready": False,
                "reason": "candidate observer preserves unavailable channels and cannot certify 105D parity"}

    def record(self, seconds: float) -> None:
        """Provider-compatible as-of capture; it never advances the simulator."""
        if seconds != 10:
            raise ValueError("record interval must be exactly 10 seconds")
        sim_time = getattr(self.sim, "time", getattr(self.sim, "time_sec", None))
        if sim_time is not None:
            sim_time = float(sim_time)
            if sim_time + 1e-9 < self._cursor:
                raise ValueError("simulator clock moved backwards")
            self._cursor = sim_time
        else:
            self._cursor += 10.0
        if self._cursor < 10 or not math.isclose(self._cursor % 10.0, 0.0, abs_tol=1e-7):
            raise ValueError("as-of clock must be on a positive 10-second boundary")

    def window(self) -> dict[str, Any]:
        """Return an explicit candidate ledger, never a finite fake tensor."""
        if self._cursor < 10:
            raise RuntimeError("record(10) is required before window()")
        current = self.emit_bin(end_timestamp=self._cursor)
        timestamps = [self._cursor - 10.0 * i for i in range(17, -1, -1)]
        current.update({"timestamp": timestamps, "node": None, "edge": None,
                        "provenance": {name: "unavailable" for name in NODE_FEATURES + EDGE_FEATURES},
                        "missingness": {name: "unavailable" for name in NODE_FEATURES + EDGE_FEATURES},
                        "history_available_bins": 1, "gat_input_ready": False})
        self._last_window = current
        return current

    @staticmethod
    def _channel(value: Any, provenance: str, source: str) -> Channel:
        if value is None:
            return Channel(None, "unavailable", source, "no value supplied")
        status = provenance if provenance in {"measured", "proxy", "train_calibrated_validated"} else "proxy"
        return Channel(float(value), status, source,
                       None if status == "measured" else "resource lineage is not D1-certified")

    @staticmethod
    def _p95(values: list[float]) -> float | None:
        if not values:
            return None
        ordered = sorted(values)
        pos = 0.95 * (len(ordered) - 1)
        low = int(pos)
        high = min(low + 1, len(ordered) - 1)
        return float(ordered[low] + (pos - low) * (ordered[high] - ordered[low]))

    @staticmethod
    def _check_time(timestamp: float) -> None:
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0:
            raise ValueError("timestamp must be finite and non-negative")
