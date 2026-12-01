"""Causal simulator history and the 89D PPO forecast boundary.

The module consumes only simulator observations and past ``arrivals_started``.
It never reads scheduled future events and refuses to serve an observation until
an adapted two-head predictor is explicitly supplied.
"""
from __future__ import annotations

import numpy as np

from control_oriented_simulator import SERVICES, SERVICE_EDGES
from shared_feature_contract import SharedFeatureAdapter, SharedFeatureContractError, NODE_FEATURES, TARGETS
from twin_observation_extended import OBS_DIM, build_policy_observation_extended, extract_shared_forecasts_from_model_output

try:
    _PPOBase = BoutiquePPOEnv
except NameError:  # direct source import remains testable outside the notebook
    class _PPOBase:
        pass


class SimulatedGATGRUHistory:
    def __init__(self, sim, spec=None, demand=None, capacity=None, workload=None, predictor=None):
        if workload is None:
            raise RuntimeError("shared contract requires SessionWorkload operation counters")
        self.sim, self.workload, self.predictor = sim, workload, predictor
        self.previous = sim.snapshot()
        self.previous_arrivals = int(workload.counts["arrivals_started"])
        self.cpu_snapshots = [self.previous]
        self.rows = []
        self.adapter = SharedFeatureAdapter(SERVICES, SERVICE_EDGES)
        self.compatibility = {"compatible": False, "reason": "historical 10+3 checkpoint"}

    def record(self, seconds=10):
        if seconds != 10:
            raise ValueError("shared GAT-GRU history requires 10-second bins")
        current = self.sim.snapshot()
        current_arrivals = int(self.workload.counts["arrivals_started"])
        previous, previous_arrivals = self.previous, self.previous_arrivals
        self.cpu_snapshots.append(current)
        if len(self.cpu_snapshots) > 5:
            self.cpu_snapshots.pop(0)
        baseline = self.cpu_snapshots[0] if len(self.cpu_snapshots) == 5 else None
        self.previous, self.previous_arrivals = current, current_arrivals
        if baseline is None:
            return None
        try:
            row = self.adapter.from_simulator_snapshots(
                previous, current,
                previous_arrivals=previous_arrivals,
                current_arrivals=current_arrivals,
                cpu_window_previous=baseline, seconds=seconds)
        except (SharedFeatureContractError, KeyError, TypeError) as exc:
            raise RuntimeError(f"Shared GAT-GRU observation unavailable: {exc}") from exc
        self.rows.append(row)
        self.rows = self.rows[-18:]
        return row

    def predict_shared_24(self):
        if len(self.rows) != 18:
            raise RuntimeError(f"Expected 18 closed-loop history bins; got {len(self.rows)}")
        if self.predictor is None:
            raise RuntimeError("No adapted shared two-head checkpoint is installed; PPO observation blocked")
        if getattr(self.predictor, "output_unit", None) != "physical":
            raise RuntimeError("The shared predictor must explicitly return inverse-scaled physical units; do not feed standardized forecasts directly to PPO")
        output = self.predictor.predict(np.stack([r[0] for r in self.rows], axis=0)[None, ...])
        return extract_shared_forecasts_from_model_output(output)

    def predict_40(self):
        raise RuntimeError("Legacy 40D forecast API retired; use predict_shared_24 with an adapted checkpoint")

    def predict_causally_compatible_40(self):
        return self.predict_40()


class PredictiveBoutiquePPOEnv(_PPOBase):
    """Existing PPO shell with a fail-closed, predictor-injected 89D interface."""
    def __init__(self, **kwargs):
        self.shared_predictor = kwargs.pop("shared_predictor", None)
        super().__init__(**kwargs)
        self.observation_space = spaces.Box(low=0.0, high=np.inf, shape=(OBS_DIM,), dtype=np.float32)
        self.gat_history = None

    def _advance(self, seconds):
        if self.gat_history is None:
            self.gat_history = SimulatedGATGRUHistory(self.sim, workload=self.workload,
                                                      predictor=self.shared_predictor)
        resource = 0.0
        if not isinstance(seconds, (int, float)) or seconds <= 0 or seconds % 10:
            raise ValueError("Shared GAT-GRU advancement must use a positive multiple of 10 seconds")
        for _ in range(int(seconds // 10)):
            resource += super()._advance(10)
            self.gat_history.record(10)
        return resource

    def _current(self, window_seconds, *, snapshot=None, collect_breaches=False):
        reactive = super()._current(window_seconds, snapshot=snapshot, collect_breaches=collect_breaches)
        if reactive.shape != (65,):
            raise RuntimeError(f"Existing reactive PPO state must be 65D, got {reactive.shape}")
        shared = self.gat_history.predict_shared_24()
        obs = build_policy_observation_extended(reactive, shared)
        self.last_obs = obs
        return obs

    def reset(self, *, seed=None, options=None):
        self.gat_history = None
        obs, info = super().reset(seed=seed, options=options)
        info["forecast_feature_contract"] = {"dimension": OBS_DIM, "node_features": NODE_FEATURES,
            "targets": TARGETS, "dynamic_edge_features": (), "frozen_checkpoint_compatible": False,
            "requires_single_dl_adaptation_run": True}
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = super().step(action)
        info["forecast_feature_contract"] = {"dimension": OBS_DIM, "node_features": NODE_FEATURES,
            "targets": TARGETS, "dynamic_edge_features": (), "frozen_checkpoint_compatible": False,
            "requires_single_dl_adaptation_run": True}
        return obs, reward, terminated, truncated, info
