"""Explicit engineering-only adapter for v6's finite max-replica API.

The signed v6 simulator requires an integer ``max_replicas`` even when the
experiment declares no cluster-specific ceiling.  This adapter uses a large
integer sentinel only in research-only engineering mode and records the
variant. Scientific mode must use an explicit capacity profile and the exact
v6 class instead.
"""
from __future__ import annotations

import sys

from request_queue_simulator import RequestQueueSimulator


UNBOUNDED_SENTINEL = sys.maxsize


class UnboundedEngineeringRequestQueueSimulator(RequestQueueSimulator):
    source_variant = "V6_ENGINEERING_UNBOUNDED_SENTINEL"

    def __init__(self, *, max_replicas, **kwargs):
        normalized = {}
        for service, value in max_replicas.items():
            normalized[service] = UNBOUNDED_SENTINEL if value is None else value
        super().__init__(max_replicas=normalized, **kwargs)
        self.unbounded_services = tuple(service for service, value in max_replicas.items() if value is None)
        self.capacity_semantics = "UNBOUNDED_SIMULATION_ONLY"

