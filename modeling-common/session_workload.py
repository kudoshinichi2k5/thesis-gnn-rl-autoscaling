"""Response-dependent session replay for the local Locust arrival contract."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import random

from boutique_request_paths import operation_stages

PRODUCTS = ("0PUK6V6EV0", "1YMWWN1N4O", "2ZYFJ3GM2N", "66VCHSJNUP", "6E92ZMYYFZ",
            "9SIQT8TOJO", "L9ECAV7KIM", "LS4PSXUNUM", "OLJCESPC7Z")
CURRENCIES = ("USD", "EUR", "CAD", "JPY", "GBP", "TRY")
ACTIONS = (("browse", 12), ("product", 7), ("view_cart", 3), ("add", 3),
           ("checkout", 1), ("currency", 1))


@dataclass
class _Client:
    rng: random.Random
    cart: set[str] = field(default_factory=set)


@dataclass
class _Session:
    client: _Client
    operations: list[str]
    request_id: int | None = None
    pending_operation: str | None = None
    pending_product: str | None = None
    next_at: float = 0.0
    status: str = "active"


class SessionWorkload:
    """Replay exogenous session/request arrivals; subsequent actions await response."""

    def __init__(self, *, simulator, events, model, seed, think_mean_sec,
                 stage_parent_provider=None):
        if model not in ("nhpp", "mmpp", "pareto", "onoff"):
            raise ValueError("unsupported workload model")
        if type(seed) is not int or not math.isfinite(think_mean_sec) or think_mean_sec <= 0:
            raise ValueError("invalid workload seed or think time")
        self.simulator = simulator
        # Optional caller-verified attribution provider. With no provider, the
        # original request/session dynamics and random draws remain unchanged.
        # Any returned parent labels stay diagnostic, not Jaeger-equivalent.
        if stage_parent_provider is not None and not callable(stage_parent_provider):
            raise ValueError("stage_parent_provider must be callable")
        self.stage_parent_provider = stage_parent_provider
        self.model, self.seed, self.think = model, seed, think_mean_sec
        self.events = list(events)
        previous = -1.0
        for event in self.events:
            t, kind, source, size = event["t"], event["kind"], event["source"], event["size"]
            if (not isinstance(t, (int, float)) or not math.isfinite(t) or t < previous
                    or kind not in ("session", "request") or type(source) is not int
                    or type(size) is not int or size < 1):
                raise ValueError("invalid or unordered arrival event")
            if (model == "onoff") != (kind == "request"):
                raise ValueError("event kind does not match workload model")
            previous = t
        self.next_event = 0
        self.clients = {}
        self.sessions: list[_Session] = []
        # Active-only index: full sessions history remains available for audits.
        # This is a performance-only cache, not a behavior change.
        self._active_sessions: list[_Session] = []
        self.counts = {"scheduled_arrivals": len(self.events), "arrivals_started": 0,
                       "sessions_completed": 0, "sessions_cancelled": 0,
                       "operations_started": 0, "operations_completed": 0}

    def _client(self, source):
        return _Client(random.Random(self.seed * 1_000_003 + source))

    def _start_operation(self, session, operation):
        client = session.client
        if operation == "random":
            names, weights = zip(*ACTIONS)
            operation = client.rng.choices(names, weights=weights)[0]
        if operation == "checkout" and not client.cart:
            operation = "add"
        product = None
        if operation in ("product", "add"):
            product = client.rng.choice(PRODUCTS)
        elif operation == "currency":
            client.rng.choice(CURRENCIES)
        cart_count = len(client.cart | {product}) if operation == "add" else len(client.cart)
        session.pending_operation = operation
        session.pending_product = product
        groups = operation_stages(operation, cart_items=cart_count)
        if self.stage_parent_provider is None:
            session.request_id = self.simulator.schedule(self.simulator.time, groups)
        else:
            # Provider must return None (unknown) or a pair
            # (callers_by_group, explicit_provenance).  All shape and graph
            # validity checks remain owned by RequestQueueSimulator.schedule.
            parent_info = self.stage_parent_provider(operation, cart_count, groups)
            if parent_info is None:
                session.request_id = self.simulator.schedule(self.simulator.time, groups)
            else:
                if (not isinstance(parent_info, (tuple, list))
                        or len(parent_info) != 2):
                    raise ValueError("stage_parent_provider must return None or (parents, provenance)")
                parents, provenance = parent_info
                session.request_id = self.simulator.schedule(
                    self.simulator.time, groups,
                    callers_by_group=parents, caller_provenance=provenance)
        self.counts["operations_started"] += 1

    def before_tick(self):
        now = self.simulator.time
        while self.next_event < len(self.events) and self.events[self.next_event]["t"] <= now:
            event = self.events[self.next_event]
            self.next_event += 1
            self.counts["arrivals_started"] += 1
            if event["kind"] == "session":
                client = self._client(event["source"])
                operations = (["browse"] + ["add"] * event["size"] + ["view_cart", "checkout"]
                              if self.model == "pareto" else ["browse"] + ["random"] * event["size"])
            else:
                source = event["source"]
                if source not in self.clients:
                    self.clients[source] = self._client(source)
                client, operations = self.clients[source], ["random"]
            session = _Session(client, operations, next_at=now)
            self.sessions.append(session)
            self._active_sessions.append(session)
        for session in self._active_sessions:
            if session.request_id is None and session.next_at <= now:
                self._start_operation(session, session.operations.pop(0))

    def after_tick(self):
        now = self.simulator.time
        retained = []
        for session in self._active_sessions:
            if session.request_id is not None:
                request = self.simulator.requests[session.request_id]
                if request.status == "cancelled":
                    session.status = "cancelled"
                    self.counts["sessions_cancelled"] += 1
                elif request.status == "completed":
                    self.counts["operations_completed"] += 1
                    if session.pending_operation == "add":
                        session.client.cart.add(session.pending_product)
                    elif session.pending_operation == "checkout":
                        session.client.cart.clear()
                    session.request_id = None
                    if not session.operations:
                        session.status = "completed"
                        self.counts["sessions_completed"] += 1
                    else:
                        session.next_at = now + session.client.rng.expovariate(1.0 / self.think)
            if session.status == "active":
                retained.append(session)
        self._active_sessions = retained

    def unfinished(self):
        return len(self._active_sessions)
