"""Isolated physical Pod request accounting for later simulator integration.

Forecasting, service pressure and legacy E48 observation logic continue to use
their existing app request vectors. This module only computes physical resource
occupancy from an explicitly observed replica trajectory.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Mapping, Iterable
import json
import math
from pathlib import Path


@dataclass(frozen=True)
class PodRequest:
    app_cpu_cores: float
    full_cpu_cores: float
    app_memory_bytes: float
    full_memory_bytes: float

    def __post_init__(self):
        values = (self.app_cpu_cores, self.full_cpu_cores,
                  self.app_memory_bytes, self.full_memory_bytes)
        if any(not math.isfinite(value) or value < 0 for value in values):
            raise ValueError("invalid Pod request")
        if self.full_cpu_cores < self.app_cpu_cores or self.full_memory_bytes < self.app_memory_bytes:
            raise ValueError("effective request below app request")


def from_kubernetes_spec(spec: Mapping) -> PodRequest:
    """Use the existing R30 native-sidecar effective-request calculation."""
    from integrated_pipeline import effective_request, e24
    full = effective_request(spec)
    app = {}
    for resource in ("cpu", "memory"):
        values = [container.get("resources", {}).get("requests", {}).get(resource)
                  for container in spec.get("containers", [])]
        if not values or any(v is None for v in values):
            raise ValueError("missing app container request")
        app[resource] = sum(e24.quantity(value) for value in values)
    return PodRequest(app["cpu"], full["cpu"], app["memory"], full["memory"])


def integrate_physical_request_cost(
    intervals: Iterable[tuple[float, float, Mapping[str, int]]],
    requests: Mapping[str, PodRequest],
) -> dict[str, float]:
    """Integrate physical Pod counts, including startup and draining lifetimes.

    Each interval is [start,end) with its actual physical Pod count by service.
    Missing services, overlapping intervals and unknown counts fail closed.
    """
    ordered = sorted(intervals, key=lambda x: x[0])
    result = {"app_cpu_core_seconds": 0.0, "full_pod_cpu_core_seconds": 0.0,
              "app_memory_byte_seconds": 0.0, "full_pod_memory_byte_seconds": 0.0,
              "physical_replica_seconds": 0.0}
    previous_end = None
    for start, end, counts in ordered:
        if not end > start or (previous_end is not None and start < previous_end):
            raise ValueError("invalid or overlapping physical intervals")
        if set(counts) != set(requests): raise ValueError("incomplete service count vector")
        if any(type(n) is not int or n < 0 for n in counts.values()):
            raise ValueError("invalid physical Pod count")
        duration = end - start
        for service, n in counts.items():
            req = requests[service]
            result["app_cpu_core_seconds"] += req.app_cpu_cores * n * duration
            result["full_pod_cpu_core_seconds"] += req.full_cpu_cores * n * duration
            result["app_memory_byte_seconds"] += req.app_memory_bytes * n * duration
            result["full_pod_memory_byte_seconds"] += req.full_memory_bytes * n * duration
            result["physical_replica_seconds"] += n * duration
        previous_end = end
    result["additional_full_pod_cpu_core_seconds"] = (
        result["full_pod_cpu_core_seconds"] - result["app_cpu_core_seconds"])
    result["additional_full_pod_memory_byte_seconds"] = (
        result["full_pod_memory_byte_seconds"] - result["app_memory_byte_seconds"])
    return result


def fixed_trajectory_full_pod_cost(app_core_seconds: float, physical_replica_seconds: float,
                                   additional_cpu_request_per_pod: float) -> float:
    """Algebraic cost rescore only; leaves policy and dynamics untouched."""
    if min(app_core_seconds, physical_replica_seconds, additional_cpu_request_per_pod) < 0:
        raise ValueError("negative cost input")
    return app_core_seconds + physical_replica_seconds * additional_cpu_request_per_pod


def integrate_sampled_pod_occupancy(
    samples: Iterable[tuple[float, Mapping[str, PodRequest]]], start: float, end: float,
) -> dict:
    """Bound physical Pod request cost from observed UID membership.

    A UID present at both ends of a sample interval contributes to the lower
    bound; one present at either end contributes to the upper bound. At window
    edges with no bracketing sample, only the upper bound is extended. This
    uses actual Pod membership, including startup and drain overlap, and never
    substitutes desired replicas for physical Pods.
    """
    if not all(math.isfinite(x) for x in (start, end)) or end <= start:
        raise ValueError("invalid occupancy window")
    ordered = sorted(samples, key=lambda item: item[0])
    if len(ordered) < 2: raise ValueError("insufficient Pod samples")
    if any(not math.isfinite(t) for t, _ in ordered) or any(
        ordered[i][0] <= ordered[i-1][0] for i in range(1, len(ordered))):
        raise ValueError("duplicate or invalid Pod sample time")
    fields = ("app_cpu_core_seconds", "full_pod_cpu_core_seconds",
              "app_memory_byte_seconds", "full_pod_memory_byte_seconds",
              "physical_replica_seconds")
    lower, upper = ({key: 0.0 for key in fields} for _ in range(2))
    def add(target, pods, duration):
        for req in pods.values():
            target["app_cpu_core_seconds"] += req.app_cpu_cores * duration
            target["full_pod_cpu_core_seconds"] += req.full_cpu_cores * duration
            target["app_memory_byte_seconds"] += req.app_memory_bytes * duration
            target["full_pod_memory_byte_seconds"] += req.full_memory_bytes * duration
            target["physical_replica_seconds"] += duration
    for (a, left), (b, right) in zip(ordered, ordered[1:]):
        duration = min(end, b) - max(start, a)
        if duration <= 0: continue
        for uid in left.keys() & right.keys():
            if left[uid] != right[uid]: raise ValueError("Pod UID request changed")
        add(lower, {uid: left[uid] for uid in left.keys() & right.keys()}, duration)
        add(upper, {**left, **right}, duration)
    uncovered = []
    for a, b, pods in ((start, min(end, ordered[0][0]), ordered[0][1]),
                       (max(start, ordered[-1][0]), end, ordered[-1][1])):
        if b > a:
            uncovered.append((a, b))
            add(upper, pods, b - a)
    return {"lower": lower, "upper": upper, "boundary_unobserved": uncovered,
            "sample_count": len(ordered), "window_start": start, "window_end": end,
            "method": "observed_UID_intersection_lower_union_upper",
            "limitation": "Pods born and deleted entirely between samples are unobservable; upper applies only to observed UIDs"}


def occupancy_from_state_journal(path: Path, start: float, end: float) -> dict:
    """Adapter for controller STATE_SAMPLE evidence; no remote calls."""
    samples = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("event") != "STATE_SAMPLE": continue
        pods = {}
        for pod in row["state"]["pods"]:
            uid = pod.get("pod_uid")
            if not uid: raise ValueError("Pod UID missing")
            if uid in pods: raise ValueError("duplicate Pod UID")
            full, app = pod.get("effective_request"), pod.get("app_only_request")
            if not full or not app: raise ValueError("Pod request missing")
            pods[uid] = PodRequest(app["cpu"], full["cpu"], app["memory"], full["memory"])
        samples.append((float(row["sample_epoch"]), pods))
    return integrate_sampled_pod_occupancy(samples, start, end)
