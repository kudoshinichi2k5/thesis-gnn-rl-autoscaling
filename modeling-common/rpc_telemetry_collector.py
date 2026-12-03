"""Event-sourced observer for explicitly identified simulated RPCs.

The output is simulated telemetry, not a Jaeger trace or a validated GAT-GRU
input. Callers must provide the actual caller/callee pair when known; an
unattributed call records node-level activity only.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from typing import Optional

import numpy as np


@dataclass(frozen=True)
class RPCHandle:
    identifier: int
    caller: Optional[str]
    callee: str
    start_time: float


class SimulatedRPCObserver:
    """Accumulate per-window starts and completed simulated RPC durations."""

    def __init__(
        self,
        services: tuple[str, ...],
        edges: tuple[tuple[str, str], ...],
        window_seconds: float = 10.0,
        start_time: float = 0.0,
    ) -> None:
        if not services or len(set(services)) != len(services):
            raise ValueError("services must be non-empty and unique")
        if any(not isinstance(service, str) or not service for service in services):
            raise ValueError("services must be non-empty strings")
        if len(set(edges)) != len(edges) or any(
            len(edge) != 2 or edge[0] not in services or edge[1] not in services
            for edge in edges
        ):
            raise ValueError("edges must be unique and use canonical services")
        if (
            isinstance(window_seconds, bool)
            or not isinstance(window_seconds, (int, float))
            or isinstance(start_time, bool)
            or not isinstance(start_time, (int, float))
            or not math.isfinite(window_seconds)
            or window_seconds <= 0
            or not math.isfinite(start_time)
        ):
            raise ValueError("invalid window or start time")

        self.services = tuple(services)
        self.edges = tuple(tuple(edge) for edge in edges)
        self.window_seconds = float(window_seconds)
        self.window_start = float(start_time)
        self._next_identifier = 0
        self._active: dict[int, RPCHandle] = {}
        self._node_starts: dict[str, int] = defaultdict(int)
        self._edge_starts: dict[tuple[str, str], int] = defaultdict(int)
        self._node_durations: dict[str, list[float]] = defaultdict(list)
        self._edge_durations: dict[tuple[str, str], list[float]] = defaultdict(list)
        self._node_cancelled: dict[str, int] = defaultdict(int)
        self._edge_cancelled: dict[tuple[str, str], int] = defaultdict(int)
        self._started_totals: dict[str, int] = defaultdict(int)
        self._completed_totals: dict[str, int] = defaultdict(int)
        self._cancelled_totals: dict[str, int] = defaultdict(int)

    def start_rpc(
        self, at: float, *, caller: Optional[str], callee: str
    ) -> RPCHandle:
        self._check_event_time(at)
        if callee not in self.services or (
            caller is not None and (caller, callee) not in self.edges
        ):
            raise ValueError("RPC caller/callee not in declared service graph")

        handle = RPCHandle(
            self._next_identifier, caller, callee, float(at)
        )
        self._next_identifier += 1
        self._active[handle.identifier] = handle
        self._node_starts[callee] += 1
        self._started_totals[callee] += 1
        if caller is not None:
            self._edge_starts[(caller, callee)] += 1
        return handle

    def finish_rpc(self, at: float, handle: RPCHandle) -> None:
        self._check_event_time(at)
        saved = self._active.get(handle.identifier)
        if saved != handle:
            raise ValueError("unknown, duplicated or modified RPC handle")
        if at < handle.start_time:
            raise ValueError("RPC completed before start")

        del self._active[handle.identifier]
        elapsed_ms = (float(at) - handle.start_time) * 1000.0
        self._node_durations[handle.callee].append(elapsed_ms)
        self._completed_totals[handle.callee] += 1
        if handle.caller is not None:
            self._edge_durations[(handle.caller, handle.callee)].append(elapsed_ms)

    def cancel_rpc(self, at: float, handle: RPCHandle) -> None:
        """Cancel an in-flight call without manufacturing a latency sample."""
        self._check_event_time(at)
        saved = self._active.get(handle.identifier)
        if saved != handle:
            raise ValueError("unknown, duplicated or modified RPC handle")
        if at < handle.start_time:
            raise ValueError("RPC cancelled before start")

        del self._active[handle.identifier]
        self._node_cancelled[handle.callee] += 1
        self._cancelled_totals[handle.callee] += 1
        if handle.caller is not None:
            self._edge_cancelled[(handle.caller, handle.callee)] += 1

    def close_window(self, end_time: float) -> dict:
        if (
            isinstance(end_time, bool)
            or not isinstance(end_time, (int, float))
            or not math.isfinite(end_time)
            or not math.isclose(
                end_time - self.window_start,
                self.window_seconds,
                rel_tol=0.0,
                abs_tol=1e-7,
            )
        ):
            raise ValueError("window boundary mismatch")

        def quantile(values: list[float], probability: float) -> Optional[float]:
            return float(np.quantile(values, probability)) if values else None

        nodes = {
            service: {
                "simulated_invocation_rps":
                    self._node_starts[service] / self.window_seconds,
                "simulated_invocation_p50_ms":
                    quantile(self._node_durations[service], 0.50),
                "simulated_invocation_p95_ms":
                    quantile(self._node_durations[service], 0.95),
                "started": self._node_starts[service],
                "finished": len(self._node_durations[service]),
                "cancelled": self._node_cancelled[service],
                "mem_mib": None,
                "net_rx_kBps": None,
                "net_tx_kBps": None,
            }
            for service in self.services
        }
        edges = {
            f"{caller}->{callee}": {
                "simulated_edge_invocation_rps":
                    self._edge_starts[(caller, callee)] / self.window_seconds,
                "simulated_edge_invocation_p95_ms":
                    quantile(self._edge_durations[(caller, callee)], 0.95),
                "started": self._edge_starts[(caller, callee)],
                "finished": len(self._edge_durations[(caller, callee)]),
                "cancelled": self._edge_cancelled[(caller, callee)],
            }
            for caller, callee in self.edges
        }
        result = {
            "window_start": self.window_start,
            "window_end": float(end_time),
            "nodes": nodes,
            "edges": edges,
            "measurement_contract": "UNSAMPLED_SIMULATED_RPC_EVENTS_NOT_JAEGER",
            "gat_input_ready": False,
            "not_ready_reasons": [
                "Simulated invocation counts are not calibrated sampled-span rates",
                "Simulated durations are not validated Jaeger latency populations",
                "Memory and network are not modeled by this observer",
                "Only explicitly supplied caller-callee pairs produce edge events",
            ],
            "inflight_rpc_count": len(self._active),
        }
        self.window_start = float(end_time)
        self._node_starts.clear()
        self._edge_starts.clear()
        self._node_durations.clear()
        self._edge_durations.clear()
        self._node_cancelled.clear()
        self._edge_cancelled.clear()
        return result

    def request_invariant(self) -> bool:
        """Check cumulative starts = completed + cancelled + in-flight."""
        for service in self.services:
            inflight = sum(
                handle.callee == service for handle in self._active.values()
            )
            if self._started_totals[service] != (
                self._completed_totals[service]
                + self._cancelled_totals[service]
                + inflight
            ):
                raise AssertionError(f"RPC conservation failed for {service}")
        return True

    def _check_event_time(self, at: float) -> None:
        if (
            isinstance(at, bool)
            or not isinstance(at, (int, float))
            or not math.isfinite(at)
            or at < self.window_start - 1e-8
            or at >= self.window_start + self.window_seconds - 1e-8
        ):
            raise ValueError(
                "event timestamp is invalid or outside the open telemetry window"
            )
