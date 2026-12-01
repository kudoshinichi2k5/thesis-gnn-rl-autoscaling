"""Tick-based request-stage queue simulation, with explicit hypothetical inputs.

This is a software mechanism, not a calibrated Online Boutique Digital Twin.
Only ready replicas take new work; terminating replicas drain their current job.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import heapq
import math
from typing import Mapping

from control_oriented_simulator import SERVICES, SERVICE_EDGES, ServiceSpec

CONTROLLED = tuple(s for s in SERVICES if s != "redis-cart")


@dataclass
class _Request:
    identifier: int
    arrival: float
    groups: tuple[tuple[str, ...], ...]
    group_index: int = 0
    outstanding: int = 0
    status: str = "waiting"
    admitted: bool = False
    completed_at: float | None = None
    # Optional caller-declared semantics, NOT inferred from stage order.
    callers_by_group: tuple[tuple[str | None, ...], ...] | None = None
    caller_provenance: str | None = None


@dataclass
class _Job:
    request: _Request
    service: str
    remaining: float
    enqueued_at: float


@dataclass
class _Replica:
    phase: str
    timer: float = 0.0
    job: _Job | None = None


class RequestQueueSimulator:
    """FIFO queues and per-replica CPU work in core-seconds.

    All arrivals, completions, readiness and drain events are quantized to the
    tick. Work spent during synchronous RPC waiting consumes no caller CPU.
    """

    def __init__(
        self, *, specs: Mapping[str, ServiceSpec], demand_core_seconds: Mapping[str, float],
        effective_capacity_cores: Mapping[str, float],
        startup_seconds: Mapping[str, float], drain_seconds: Mapping[str, float],
        initial_replicas: Mapping[str, int], min_replicas: Mapping[str, int],
        max_replicas: Mapping[str, int | None],
        tick_seconds: float = 1.0,
        queue_limits: Mapping[str, int] | int | None = None,
        observation_ledger=None,  # optional simulated event sink; no physical-state changes
        cpu_request_budget_cores: float | None = None,  # optional experiment capacity envelope
    ) -> None:
        maps = (specs, demand_core_seconds, effective_capacity_cores, startup_seconds, drain_seconds,
                initial_replicas, min_replicas, max_replicas)
        if any(set(value) != set(SERVICES) for value in maps):
            raise ValueError("all parameter maps must cover the eleven canonical services")
        if not math.isfinite(tick_seconds) or tick_seconds <= 0:
            raise ValueError("tick_seconds must be finite and positive")
        for service in SERVICES:
            if not isinstance(specs[service], ServiceSpec):
                raise ValueError(f"{service}: invalid resource specification")
            for name, value, strictly_positive in (
                ("demand", demand_core_seconds[service], True),
                ("capacity", effective_capacity_cores[service], True),
                ("startup", startup_seconds[service], False),
                ("drain", drain_seconds[service], False),
            ):
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or value < 0 or (strictly_positive and value == 0)):
                    raise ValueError(f"{service}: invalid {name}")
            if effective_capacity_cores[service] > specs[service].cpu_limit_cores:
                raise ValueError(f"{service}: effective capacity exceeds CPU limit")
            initial, minimum, maximum = initial_replicas[service], min_replicas[service], max_replicas[service]
            if (type(initial) is not int or type(minimum) is not int
                    or not 1 <= minimum <= initial
                    or (maximum is not None and (type(maximum) is not int or maximum < initial))):
                raise ValueError(f"{service}: invalid replica bounds")
        if initial_replicas["redis-cart"] != 1 or max_replicas["redis-cart"] != 1:
            raise ValueError("redis-cart must remain at one replica")
        self.specs = dict(specs)
        self.demand = dict(demand_core_seconds)
        self.capacity = dict(effective_capacity_cores)
        self.startup = dict(startup_seconds)
        self.drain = dict(drain_seconds)
        self.maximum = dict(max_replicas)
        self.minimum = dict(min_replicas)
        self.tick_seconds = float(tick_seconds)
        if cpu_request_budget_cores is not None:
            if (isinstance(cpu_request_budget_cores, bool) or
                not isinstance(cpu_request_budget_cores, (int, float)) or
                not math.isfinite(cpu_request_budget_cores) or cpu_request_budget_cores <= 0):
                raise ValueError("cpu_request_budget_cores must be positive finite or None")
            baseline = sum(initial_replicas[x]*specs[x].cpu_request_cores for x in SERVICES)
            if baseline > cpu_request_budget_cores + 1e-9:
                raise ValueError("Baseline replicas exceed the declared CPU request envelope")
        self.cpu_request_budget_cores = (None if cpu_request_budget_cores is None
                                          else float(cpu_request_budget_cores))
        self.last_scale_rejection = None
        if queue_limits is None:
            self.queue_limits = dict.fromkeys(SERVICES, 10_000)
        elif isinstance(queue_limits, Mapping):
            if set(queue_limits) != set(SERVICES):
                raise ValueError("queue_limits must cover the eleven canonical services")
            self.queue_limits = {}
            for service in SERVICES:
                limit = queue_limits[service]
                if type(limit) is not int or limit < 1:
                    raise ValueError(f"{service}: invalid queue limit")
                self.queue_limits[service] = limit
        else:
            if type(queue_limits) is not int or queue_limits < 1:
                raise ValueError("queue_limits must be a positive integer or a complete mapping")
            self.queue_limits = dict.fromkeys(SERVICES, queue_limits)
        self.observation_ledger = observation_ledger
        self.time = 0.0
        self.replicas = {s: [_Replica("ready") for _ in range(initial_replicas[s])] for s in SERVICES}
        self.queues = {s: deque() for s in SERVICES}
        self.requests: dict[int, _Request] = {}
        # Performance-only: update request state counts on transitions instead
        # of rescanning all historical requests at every tick/snapshot.
        self.request_counts = dict.fromkeys(
            ("waiting", "active", "completed", "cancelled", "rejected"), 0
        )
        self.arrivals: list[tuple[float, int]] = []
        self.next_id = 0
        self.cpu_core_seconds = dict.fromkeys(SERVICES, 0.0)
        self.allocated_pod_seconds = 0.0
        self.active_request_seconds = 0.0
        self.invocations_enqueued = dict.fromkeys(SERVICES, 0)
        self.invocations_completed = dict.fromkeys(SERVICES, 0)
        self.invocations_cancelled = dict.fromkeys(SERVICES, 0)
        self.invocations_rejected = dict.fromkeys(SERVICES, 0)
        self.offered_requests = 0
        self.admitted_requests = 0
        self.rejected_requests = 0

    def schedule(
        self, arrival: float, groups: tuple[tuple[str, ...], ...], *,
        callers_by_group: tuple[tuple[str | None, ...], ...] | None = None,
        caller_provenance: str | None = None,
    ) -> int:
        """Schedule simulated CPU stages; optional caller metadata is diagnostic ONLY.

        A caller annotation must be provided explicitly per job and supported by
        an independent code/trace provenance. Neither stage ordering nor static
        topology is sufficient to infer an RPC parent. No attribution is emitted
        when this metadata is absent. It does not modify simulator dynamics.
        """
        if (isinstance(arrival, bool) or not isinstance(arrival, (int, float))
                or not math.isfinite(arrival) or arrival < self.time):
            raise ValueError("arrival must be finite and not in the past")
        if (not groups or any(not group or any(s not in SERVICES for s in group) for group in groups)):
            raise ValueError("each nonempty stage group must contain known services")
        group_tuple = tuple(tuple(group) for group in groups)
        declared = None
        if callers_by_group is not None:
            if (not isinstance(caller_provenance, str) or not caller_provenance.strip()
                    or not isinstance(callers_by_group, (tuple, list))
                    or len(callers_by_group) != len(group_tuple)):
                raise ValueError("caller metadata needs matching groups and explicit provenance")
            declared_groups = []
            for stages, parents in zip(group_tuple, callers_by_group):
                if not isinstance(parents, (tuple, list)) or len(parents) != len(stages):
                    raise ValueError("caller metadata must match every job in every stage group")
                for callee, caller in zip(stages, parents):
                    if caller is not None and (not isinstance(caller, str)
                                               or (caller, callee) not in SERVICE_EDGES):
                        raise ValueError(f"Invalid declared caller/callee edge: {caller!r}->{callee!r}")
                declared_groups.append(tuple(parents))
            declared = tuple(declared_groups)
        elif caller_provenance is not None:
            raise ValueError("Provenance without caller metadata is ambiguous")
        self.offered_requests += 1
        identifier = self.next_id
        self.next_id += 1
        self.requests[identifier] = _Request(
            identifier, float(arrival), group_tuple,
            callers_by_group=declared, caller_provenance=caller_provenance,
        )
        self.request_counts["waiting"] += 1
        heapq.heappush(self.arrivals, (float(arrival), identifier))
        return identifier

    def scale(self, actions: Mapping[str, int]) -> dict[str, int]:
        if set(actions) != set(CONTROLLED):
            raise ValueError("action must cover all ten controlled services")
        if any(type(x) is not int or x not in (-1, 0, 1) for x in actions.values()):
            raise ValueError("each action must be -1, 0, or 1")
        self.last_scale_rejection = None
        # Evaluate a joint UP action against physical Pod requests BEFORE applying any changes.
        # Terminating Pods are still charged until removed; concurrent DOWN does not
        # immediately free resources. This aggregate guard is NOT a K8s scheduler model.
        if self.cpu_request_budget_cores is not None:
            physical_cpu = sum(len(self.replicas[x])*self.specs[x].cpu_request_cores for x in SERVICES)
            incremental_cpu = sum(
                self.specs[x].cpu_request_cores for x in CONTROLLED
                if actions[x] == 1 and
                (self.maximum[x] is None or
                 sum(r.phase != "terminating" for r in self.replicas[x]) < self.maximum[x])
            )
            if physical_cpu + incremental_cpu > self.cpu_request_budget_cores + 1e-9:
                self.last_scale_rejection = "JOINT_CPU_REQUEST_ENVELOPE_EXCEEDED"
                return {}
        applied = {}
        for service in CONTROLLED:
            delta = actions[service]
            live = [r for r in self.replicas[service] if r.phase != "terminating"]
            if delta == 1 and (self.maximum[service] is None or len(live) < self.maximum[service]):
                delay = self.startup[service]
                self.replicas[service].append(_Replica("starting" if delay else "ready", delay))
                applied[service] = 1
            elif delta == -1 and len(live) > self.minimum[service]:
                chosen = next((r for r in live if r.phase == "starting"), None)
                if chosen is None:
                    chosen = next((r for r in live if r.job is None), live[-1])
                chosen.phase = "terminating"
                chosen.timer = self.drain[service]
                if chosen.timer == 0:
                    if chosen.job is not None:
                        self._cancel(chosen.job.request)
                    self.replicas[service].remove(chosen)
                applied[service] = -1
        return applied

    def _change_request_status(self, request: _Request, status: str) -> None:
        previous = request.status
        if previous == status:
            return
        self.request_counts[previous] -= 1
        self.request_counts[status] += 1
        request.status = status

    def _enqueue_group(self, request: _Request, enqueued_at: float | None = None) -> None:
        group = request.groups[request.group_index]
        for service in group:
            if len(self.queues[service]) >= self.queue_limits[service]:
                self._reject(request, service)
                return
        if not request.admitted:
            request.admitted = True
            self.admitted_requests += 1
        self._change_request_status(request, "active")
        request.outstanding = len(group)
        stage_time = self.time if enqueued_at is None else enqueued_at
        for position, service in enumerate(group):
            job = _Job(request, service, self.demand[service], stage_time)
            if self.observation_ledger is not None:
                if request.callers_by_group is None:
                    self.observation_ledger.start_job(id(job), service, stage_time)
                else:
                    self.observation_ledger.start_job(
                        id(job), service, stage_time,
                        caller=request.callers_by_group[request.group_index][position],
                        provenance=request.caller_provenance,
                    )
            self.queues[service].append(job)
            self.invocations_enqueued[service] += 1

    def _cancel(self, request: _Request) -> None:
        if request.status in ("completed", "cancelled", "rejected"):
            return
        self._change_request_status(request, "cancelled")
        for service, queue in self.queues.items():
            remaining = deque()
            for job in queue:
                if job.request is request:
                    self.invocations_cancelled[service] += 1
                    if self.observation_ledger is not None:
                        self.observation_ledger.remove_job(id(job), service, self.time, "cancelled")
                else:
                    remaining.append(job)
            self.queues[service] = remaining
        for service, replicas in self.replicas.items():
            for replica in replicas:
                if replica.job is not None and replica.job.request is request:
                    self.invocations_cancelled[service] += 1
                    if self.observation_ledger is not None:
                        self.observation_ledger.remove_job(id(replica.job), service, self.time, "cancelled")
                    replica.job = None

    def _reject(self, request: _Request, overloaded_service: str) -> None:
        if request.status in ("completed", "cancelled", "rejected"):
            return
        self._change_request_status(request, "rejected")
        self.rejected_requests += 1
        for service, queue in self.queues.items():
            remaining = deque()
            for job in queue:
                if job.request is request:
                    self.invocations_rejected[service] += 1
                    if self.observation_ledger is not None:
                        self.observation_ledger.remove_job(id(job), service, self.time, "rejected")
                else:
                    remaining.append(job)
            self.queues[service] = remaining
        for service, replicas in self.replicas.items():
            for replica in replicas:
                if replica.job is not None and replica.job.request is request:
                    self.invocations_rejected[service] += 1
                    if self.observation_ledger is not None:
                        self.observation_ledger.remove_job(id(replica.job), service, self.time, "rejected")
                    replica.job = None
        if not request.admitted:
            request.outstanding = 0

    def _complete_job(self, job: _Job, completed_at: float) -> None:
        request = job.request
        self.invocations_completed[job.service] += 1
        if self.observation_ledger is not None:
            self.observation_ledger.finish_job(id(job), job.service, completed_at)
        if request.status != "active":
            return
        request.outstanding -= 1
        if request.outstanding == 0:
            request.group_index += 1
            if request.group_index == len(request.groups):
                self._change_request_status(request, "completed")
                request.completed_at = completed_at
            else:
                self._enqueue_group(request, completed_at)

    def advance(self, ticks: int) -> None:
        if type(ticks) is not int or ticks < 1:
            raise ValueError("ticks must be a positive integer")
        dt = self.tick_seconds
        for _ in range(ticks):
            while self.arrivals and self.arrivals[0][0] <= self.time:
                _, identifier = heapq.heappop(self.arrivals)
                self._enqueue_group(self.requests[identifier])
            self.active_request_seconds += self.request_counts["active"] * dt
            self.allocated_pod_seconds += sum(len(x) for x in self.replicas.values()) * dt
            tick_end = self.time + dt
            busy_until = {
                service: [self.time for replica in self.replicas[service]]
                for service in SERVICES
            }
            while True:
                progressed = False
                for service in SERVICES:
                    queue = self.queues[service]
                    for replica_index, replica in enumerate(self.replicas[service]):
                        if replica.phase not in ("ready", "terminating"):
                            continue
                        while busy_until[service][replica_index] < tick_end - 1e-12:
                            if replica.phase == "ready" and replica.job is None:
                                while queue and queue[0].request.status in ("cancelled", "rejected"):
                                    cancelled = queue.popleft()
                                    if cancelled.request.status == "cancelled":
                                        self.invocations_cancelled[service] += 1
                                    else:
                                        self.invocations_rejected[service] += 1
                                if queue:
                                    replica.job = queue.popleft()
                            if replica.job is None:
                                break
                            start_at = max(
                                busy_until[service][replica_index],
                                replica.job.enqueued_at,
                            )
                            if start_at >= tick_end - 1e-12:
                                break
                            busy_until[service][replica_index] = start_at
                            available = tick_end - start_at
                            capacity = self.capacity[service]
                            consumed = min(replica.job.remaining, capacity * available)
                            replica.job.remaining -= consumed
                            busy_until[service][replica_index] += consumed / capacity
                            self.cpu_core_seconds[service] += consumed
                            progressed = True
                            if replica.job.remaining <= 1e-12:
                                job = replica.job
                                replica.job = None
                                self._complete_job(job, busy_until[service][replica_index])
                            else:
                                break
                if not progressed:
                    break
            self.time += dt
            for service in SERVICES:
                retained = []
                for replica in self.replicas[service]:
                    if replica.phase in ("starting", "terminating"):
                        replica.timer -= dt
                        if replica.timer <= 1e-12:
                            if replica.phase == "starting":
                                replica.phase = "ready"
                            else:
                                if replica.job is not None:
                                    self._cancel(replica.job.request)
                                continue
                    retained.append(replica)
                self.replicas[service] = retained

    def snapshot(self) -> dict:
        states = {}
        for service in SERVICES:
            reps = self.replicas[service]
            states[service] = {
                "desired": sum(r.phase != "terminating" for r in reps),
                "ready": sum(r.phase == "ready" for r in reps),
                "starting": sum(r.phase == "starting" for r in reps),
                "terminating": sum(r.phase == "terminating" for r in reps),
                "physical": len(reps),
                "queued_invocations": sum(j.request.status != "cancelled" for j in self.queues[service]),
                "active_invocations": sum(r.job is not None for r in reps),
                "cpu_core_seconds": self.cpu_core_seconds[service],
            }
        # Keep rejection visible beside cancellation; callers must not infer
        # rejection from an unfinished or missing request bucket.
        counts = {status: self.request_counts[status]
                  for status in ("waiting", "active", "completed", "cancelled", "rejected")}
        unfinished = counts["waiting"] + counts["active"]
        return {
            "time": self.time, "services": states, "requests": counts,
            "offered_requests": self.offered_requests,
            "admitted_requests": self.admitted_requests,
            "rejected_requests": self.rejected_requests,
            "unfinished_requests": unfinished,
            "allocated_pod_seconds": self.allocated_pod_seconds,
            "active_request_seconds": self.active_request_seconds,
            "invocations_enqueued": dict(self.invocations_enqueued),
            "invocations_completed": dict(self.invocations_completed),
            "invocations_cancelled": dict(self.invocations_cancelled),
            "invocations_rejected": dict(self.invocations_rejected),
        }
