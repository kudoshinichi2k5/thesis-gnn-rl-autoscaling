"""Comparable multi-service baseline policies for the request-stage environment."""
from __future__ import annotations

from collections import deque
import math

import numpy as np

from request_queue_simulator import CONTROLLED


class CpuBaseline:
    """Current/forecast aggregate CPU sizing with optional HPA-like downscale window.

    Unlike Kubernetes HPA, this uses the simulator's 30-second decision clock,
    a one-replica step per service, and no metrics-server missing-Pod correction.
    """

    def __init__(self, *, variant, requests, minimum, maximum, target, stabilization_sec=0):
        if variant not in ("static", "hpa", "reactive", "predictive"):
            raise ValueError("unknown baseline")
        if any(set(m) != set(CONTROLLED) for m in (requests, minimum, maximum)):
            raise ValueError("baseline maps must cover all controlled services")
        if not math.isfinite(target) or not 0 < target <= 1:
            raise ValueError("target must be in (0, 1]")
        if type(stabilization_sec) is not int or stabilization_sec < 0:
            raise ValueError("stabilization must be a nonnegative integer")
        for s in CONTROLLED:
            if (not math.isfinite(requests[s]) or requests[s] <= 0
                    or type(minimum[s]) is not int or type(maximum[s]) is not int
                    or not 1 <= minimum[s] <= maximum[s]):
                raise ValueError(f"{s}: invalid CPU request or bounds")
        if variant != "hpa" and stabilization_sec:
            raise ValueError("only the HPA-like baseline uses downscale stabilization")
        self.variant, self.requests = variant, dict(requests)
        self.minimum, self.maximum = dict(minimum), dict(maximum)
        self.target, self.stabilization_sec = target, stabilization_sec
        self.history = {service: deque() for service in CONTROLLED}
        self.time = 0

    def reset(self):
        self.history = {service: deque() for service in CONTROLLED}
        self.time = 0

    def action(self, observation):
        obs = np.asarray(observation, dtype=float)
        expected = 80 if self.variant == "predictive" else 40
        if obs.shape != (expected,) or not np.isfinite(obs).all() or np.any(obs < 0):
            raise ValueError("baseline observation is invalid")
        current = obs[:40].reshape(10, 4)
        forecast = obs[40:].reshape(10, 2, 2) if self.variant == "predictive" else None
        action = np.ones(10, dtype=np.int64)
        for i, service in enumerate(CONTROLLED):
            cpu, desired_value, ready_value, physical_value = current[i]
            if any(value != int(value) for value in (desired_value, ready_value, physical_value)):
                raise ValueError("replica observations must be integer counts")
            desired, ready, physical = int(desired_value), int(ready_value), int(physical_value)
            if not self.minimum[service] <= desired <= self.maximum[service] or ready > physical:
                raise ValueError("replica observation is inconsistent")
            if self.variant == "static":
                continue
            cpu = forecast[i, 1, 1] if forecast is not None else cpu
            target = min(self.maximum[service], max(self.minimum[service],
                         math.ceil(cpu / (self.requests[service] * self.target))))
            history = self.history[service]
            while history and self.time - history[0][0] > self.stabilization_sec:
                history.popleft()
            history.append((self.time, target))
            if self.variant == "hpa" and target < desired:
                target = min(desired, max(entry[1] for entry in history))
            if target > desired:
                action[i] = 2
            elif target < desired:
                action[i] = 0
        self.time += 30
        return action
