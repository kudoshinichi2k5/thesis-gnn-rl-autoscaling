"""Causal node-loadgen counter for emitted exogenous arrivals.

This records only events at the moment the load generator emits/adopts them.
It never reads or exports future scheduled trace rows, and its unit is
``exogenous_arrival_events`` rather than HTTP ingress RPS.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


class PastArrivalCounter:
    def __init__(self, path, *, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.total = 0
        self._last_timestamp = None

    def record_emitted(self, count=1, timestamp=None):
        if type(count) is not int or count < 0:
            raise ValueError("count must be a non-negative integer")
        ts = float(self.clock() if timestamp is None else timestamp)
        if self._last_timestamp is not None and ts < self._last_timestamp:
            raise ValueError("counter timestamps must be monotonic")
        self.total += count
        self._last_timestamp = ts
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"timestamp": ts, "cumulative_emitted": self.total,
                                     "delta_emitted": count,
                                     "unit": "exogenous_arrival_events",
                                     "source": "node_loadgen_past_emission"}) + "\n")
        return self.total
