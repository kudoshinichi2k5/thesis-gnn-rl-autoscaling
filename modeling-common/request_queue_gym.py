"""Gym wrapper for explicit request-stage experiments; not a calibrated twin."""
from __future__ import annotations

import math

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from request_queue_simulator import CONTROLLED, RequestQueueSimulator
from session_workload import SessionWorkload

CHECKPOINT_SHA256 = "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c"


class RequestQueueEnv(gym.Env):
    """Run explicit top-level operation arrivals, with optional as-of reference forecasts.

    Inputs are injected; this wrapper does not claim that reference forecasts,
    operation arrivals, or service parameters have been calibrated.
    """

    metadata = {"render_modes": []}

    def __init__(self, *, simulator_parameters, arrivals, trace_id, horizon_seconds,
                 reward_weights, reference_forecasts=None, workload=None):
        super().__init__()
        self.parameters = dict(simulator_parameters)
        self.arrivals = tuple(arrivals)
        if workload is not None and self.arrivals:
            raise ValueError("use session workload or explicit operations, not both")
        self.workload_parameters = workload
        if not isinstance(trace_id, str) or not trace_id:
            raise ValueError("workload trace identity is required")
        self.trace_id = trace_id
        if type(horizon_seconds) is not int or horizon_seconds < 30 or horizon_seconds % 30:
            raise ValueError("horizon_seconds must be a positive multiple of 30")
        self.horizon = horizon_seconds
        if set(reward_weights) != {"active_request_seconds", "pod_seconds", "scale_changes",
                                   "cancelled", "terminal_unfinished"}:
            raise ValueError("all reward weights must be declared explicitly")
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not math.isfinite(v) or v < 0 for v in reward_weights.values()):
            raise ValueError("reward weights must be finite and nonnegative")
        self.reward_weights = dict(reward_weights)
        self.reference = reference_forecasts
        if self.reference is not None:
            if (self.reference.get("checkpoint_sha256") != CHECKPOINT_SHA256
                    or not isinstance(self.reference.get("trace_id"), str)
                    or self.reference["trace_id"] != self.trace_id
                    or self.reference.get("service_order") != list(CONTROLLED)
                    or self.reference.get("horizons_sec") != [30, 60]
                    or self.reference.get("target_order") != ["sampled_rps_in", "cpu_cores"]):
                raise ValueError("reference forecast provenance is missing")
            rows = self.reference.get("rows")
            if not isinstance(rows, dict) or set(rows) != set(range(0, self.horizon + 1, 30)):
                raise ValueError("reference forecasts must cover every decision as-of time")
            for now, row in rows.items():
                values = np.asarray(row["values"], dtype=np.float64)
                if (not math.isfinite(row["history_end_sec"]) or row["history_end_sec"] > now
                        or values.shape != (10, 2, 2) or not np.isfinite(values).all()
                        or np.any(values < 0) or np.any(values > np.finfo(np.float32).max)):
                    raise ValueError("reference forecast violates as-of, shape or value contract")
        for arrival, stages in self.arrivals:
            if not 0 <= arrival < self.horizon:
                raise ValueError("arrivals must be within the episode")
            if not stages:
                raise ValueError("arrivals require an operation stage graph")
        if workload is not None and any(not 0 <= event["t"] < self.horizon for event in workload["events"]):
            raise ValueError("session arrivals must be within the episode")
        self.action_space = spaces.MultiDiscrete(np.full(10, 3, dtype=np.int64))
        dimension = 40 + (40 if self.reference is not None else 0)
        self.observation_space = spaces.Box(0, np.inf, shape=(dimension,), dtype=np.float32)
        self.simulator = None
        self.workload = None
        self._last_cpu = np.zeros(10)

    def _observation(self):
        states = self.simulator.snapshot()["services"]
        current = np.asarray([
            value for i, service in enumerate(CONTROLLED)
            for value in (self._last_cpu[i], states[service]["desired"],
                          states[service]["ready"], states[service]["physical"])
        ], dtype=np.float32)
        if self.reference is None:
            result = current
        else:
            forecast = np.asarray(self.reference["rows"][round(self.simulator.time)]["values"],
                                  dtype=np.float32).reshape(-1)
            result = np.concatenate((current, forecast))
        if not np.isfinite(result).all():
            raise RuntimeError("nonfinite policy observation")
        return result

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.simulator = RequestQueueSimulator(**self.parameters)
        tick = self.simulator.tick_seconds
        ticks = 30 / tick
        if not math.isclose(ticks, round(ticks), abs_tol=1e-9):
            raise ValueError("simulator tick must divide the 30-second control interval")
        self._ticks_per_step = round(ticks)
        for arrival, stages in self.arrivals:
            self.simulator.schedule(arrival, stages)
        self.workload = (None if self.workload_parameters is None else
                         SessionWorkload(simulator=self.simulator, **self.workload_parameters))
        self._last_cpu = np.zeros(10)
        return self._observation(), {"mode": "UNCALIBRATED_REQUEST_STAGE_SIMULATION"}

    def step(self, action):
        if self.simulator is None or self.simulator.time >= self.horizon:
            raise RuntimeError("reset is required before stepping")
        if not self.action_space.contains(action):
            raise ValueError("action must be ten categorical values in [0, 2]")
        before = self.simulator.snapshot()
        applied = self.simulator.scale({s: int(action[i]) - 1 for i, s in enumerate(CONTROLLED)})
        if self.workload is None:
            self.simulator.advance(self._ticks_per_step)
        else:
            for _ in range(self._ticks_per_step):
                self.workload.before_tick()
                self.simulator.advance(1)
                self.workload.after_tick()
        after = self.simulator.snapshot()
        self._last_cpu = np.asarray([
            (after["services"][s]["cpu_core_seconds"] - before["services"][s]["cpu_core_seconds"]) / 30
            for s in CONTROLLED
        ])
        truncated = math.isclose(self.simulator.time, self.horizon, abs_tol=1e-7)
        unserved = after["requests"]["active"]
        if truncated:
            if self.workload is None:
                unserved += sum(r.status == "waiting" and r.arrival < self.horizon
                                for r in self.simulator.requests.values())
            else:
                unserved = self.workload.unfinished() + len(self.workload.events) - self.workload.next_event
        costs = {
            "active_request_seconds": after["active_request_seconds"] - before["active_request_seconds"],
            "pod_seconds": after["allocated_pod_seconds"] - before["allocated_pod_seconds"],
            "scale_changes": len(applied),
            "cancelled": after["requests"]["cancelled"] - before["requests"]["cancelled"],
            "terminal_unfinished": unserved if truncated else 0,
        }
        reward = -sum(self.reward_weights[k] * value for k, value in costs.items())
        if not math.isfinite(reward):
            raise RuntimeError("nonfinite simulation reward")
        info = {"costs": costs, "applied": applied, "time_sec": after["time"],
                "completed": after["requests"]["completed"], "cancelled": after["requests"]["cancelled"],
                "active": after["requests"]["active"]}
        return self._observation(), float(reward), False, truncated, info
