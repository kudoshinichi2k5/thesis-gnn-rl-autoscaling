"""Read-only simulated measurement stream shared by DL/RL observation builders.

Important distinctions:
* per-service events are simulated *stage invocations*, not sampled Jaeger spans;
* latency is simulated enqueue-to-completion time, not Jaeger server-span p50/p95;
* caller/callee and memory/network measurements are UNAVAILABLE, never filled with 0.

Attach this optional ledger to RequestQueueSimulator(observation_ledger=ledger) for
an instrumented factual-replay diagnostic.  It does not alter simulator physics.
"""
from __future__ import annotations

from collections import defaultdict, deque
import math
from typing import Any, Mapping

SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "paymentservice", "productcatalogservice",
    "recommendationservice", "redis-cart", "shippingservice",
)


class ObservationError(ValueError):
    pass


class SharedObservationLedger:
    """Event-time ledger; bins may be read without consuming them.

    Use a separate instance per simulator reset.  All timestamps are *simulated*
    seconds. The implementation stores only aggregates and in-flight identities.
    """

    def __init__(self, window_seconds: float = 10.0) -> None:
        if float(window_seconds) != 10.0:
            raise ObservationError("Frozen checkpoint uses 10-second bins")
        self.window_seconds = 10.0
        self._active: dict[int, tuple[str, float]] = {}
        self._bins: dict[int, dict[str, dict[str, Any]]] = defaultdict(dict)
        self._cpu_history: deque[tuple[float, dict[str, float]]] = deque(maxlen=5)
        self._last_capture: float | None = None
        self.total_started = dict.fromkeys(SERVICES, 0)
        self.total_completed = dict.fromkeys(SERVICES, 0)
        self.total_cancelled = dict.fromkeys(SERVICES, 0)
        self.total_rejected = dict.fromkeys(SERVICES, 0)

    def _get_bin(self, service: str, at: float) -> dict[str, Any]:
        if service not in SERVICES or not math.isfinite(float(at)) or at < 0:
            raise ObservationError("Unknown service / invalid event time")
        index = int(math.floor((float(at) + 1e-9) / self.window_seconds))
        return self._bins[index].setdefault(
            service, {"started": 0, "completed": 0, "cancelled": 0,
                      "rejected": 0, "enqueue_to_completion_ms": []})

    def start_job(self, job_id: int, service: str, at: float) -> None:
        if job_id in self._active:
            raise ObservationError("Duplicate invocation identity")
        b = self._get_bin(service, at)
        self._active[job_id] = (service, float(at))
        b["started"] += 1
        self.total_started[service] += 1

    def finish_job(self, job_id: int, service: str, at: float) -> None:
        stored = self._active.get(job_id)
        if stored is None or stored[0] != service or float(at) < stored[1]:
            raise ObservationError("Unknown/invalid completion")
        b = self._get_bin(service, at)
        del self._active[job_id]
        b["completed"] += 1
        b["enqueue_to_completion_ms"].append((float(at) - stored[1]) * 1000.0)
        self.total_completed[service] += 1

    def remove_job(self, job_id: int, service: str, at: float, outcome: str) -> None:
        if outcome not in ("cancelled", "rejected"):
            raise ObservationError("Only cancelled/rejected outcomes supported")
        stored = self._active.get(job_id)
        if stored is None or stored[0] != service or float(at) < stored[1]:
            raise ObservationError("Unknown/invalid removal")
        b = self._get_bin(service, at)
        del self._active[job_id]
        b[outcome] += 1
        if outcome == "cancelled": self.total_cancelled[service] += 1
        else: self.total_rejected[service] += 1

    def capture_snapshot(self, snapshot: Mapping[str, Any]) -> None:
        t = float(snapshot["time"])
        if self._last_capture is not None and not math.isclose(t - self._last_capture, 10.0, abs_tol=1e-6):
            raise ObservationError("Capture exactly once per 10-second boundary")
        if self._last_capture is None and t < 0:
            raise ObservationError("Negative simulation time")
        cp = {s: float(snapshot["services"][s]["cpu_core_seconds"]) for s in SERVICES}
        if not all(math.isfinite(v) and v >= 0 for v in cp.values()):
            raise ObservationError("Invalid CPU core-seconds")
        if self._cpu_history and any(cp[s] + 1e-9 < self._cpu_history[-1][1][s] for s in SERVICES):
            raise ObservationError("Non-monotone CPU core-seconds")
        self._cpu_history.append((t, cp))
        self._last_capture = t

    def window(self, start: float, snapshot: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Summarize a *completed* [start, start+10) bin; no edge/source fabrication.

        Optional current snapshot contributes ready replicas for the bin endpoint.
        CPU cores requires 40s history and reports unavailable until sufficient.
        """
        start = float(start)
        if start < 0 or not math.isclose(start % 10.0, 0.0, abs_tol=1e-6):
            raise ObservationError("Start must be a nonnegative 10s boundary")
        end = start+10.0
        if self._last_capture is None or self._last_capture + 1e-6 < end:
            raise ObservationError("Cannot read a window before its right boundary is captured")
        if snapshot is not None and not math.isclose(float(snapshot["time"]), end, abs_tol=1e-6):
            raise ObservationError("Snapshot must represent the bin right boundary")
        idx = int(start // 10)
        rows = self._bins.get(idx,{})
        cpu = None
        if len(self._cpu_history)==5 and math.isclose(self._cpu_history[-1][0],end,abs_tol=1e-6):
            old=self._cpu_history[0][1];new=self._cpu_history[-1][1]
            cpu={s:max(0.0,new[s]-old[s])/40.0 for s in SERVICES}
        nodes={}
        for s in SERVICES:
            b=rows.get(s,{})
            durations=b.get("enqueue_to_completion_ms",[])
            nodes[s]={
                "simulated_invocations_per_second":int(b.get("started",0))/10.0,
                "completed":int(b.get("completed",0)),
                "cancelled":int(b.get("cancelled",0)),
                "rejected":int(b.get("rejected",0)),
                "simulated_stage_p50_ms":_linear_percentile(durations, .50),
                "simulated_stage_p95_ms":_linear_percentile(durations, .95),
                "cpu_cores_trailing_40s":cpu[s] if cpu is not None else None,
                "ready_replicas":snapshot["services"][s]["ready"] if snapshot is not None else None,
                "mem_mib":None, "net_rx_kBps":None, "net_tx_kBps":None,
                "jaeger_rps_in":None, "jaeger_latency_p50_ms":None,
                "jaeger_latency_p95_ms":None,
            }
        return {
            "start":start,"end":end,"nodes":nodes,
            "edges":None,
            "provenance":"SIMULATED_STAGE_EVENTS_NOT_JAEGER",
            "dl_10x3_ready":False,
            "unavailable":["rps_in","rps_in_delta","rps_per_replica",
                           "latency_p50_ms","latency_p95_ms","mem_mib",
                           "net_rx_kBps","net_tx_kBps","call_rate",
                           "call_ratio","edge_latency_p95_ms"],
        }

    def assert_conservation(self) -> bool:
        for s in SERVICES:
            active=sum(v[0]==s for v in self._active.values())
            if self.total_started[s] != (self.total_completed[s]+self.total_cancelled[s]
                                         +self.total_rejected[s]+active):
                raise ObservationError(f"Invocation conservation failed for {s}")
        return True


def _linear_percentile(values: list[float], q:float) -> float | None:
    if not values:return None
    sorted_values=sorted(values)
    pos=(len(values)-1)*q; low=int(pos); high=min(low+1,len(values)-1)
    return float(sorted_values[low]+(pos-low)*(sorted_values[high]-sorted_values[low]))
