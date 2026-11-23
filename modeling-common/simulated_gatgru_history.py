"""Shared simulator-side history adapter loaded by the PPO notebook.

This module intentionally does not manufacture the old 10-node/3-edge tensor.
It produces the shared three-node-feature contract and stops before a frozen
checkpoint whose input contract is incompatible.
"""
from __future__ import annotations

import numpy as np

from shared_feature_contract import (
    SharedFeatureAdapter,
    SharedFeatureContractError,
    NODE_FEATURES as SHARED_NODE_FEATURES,
    TARGETS as SHARED_TARGETS,
)


class SimulatedGATGRUHistory:
    def __init__(self, sim, spec, demand, capacity, workload=None):
        if workload is None:
            raise RuntimeError("shared contract requires SessionWorkload operation counters")
        self.sim = sim
        self.spec = spec
        self.demand = demand
        self.capacity = capacity
        self.workload = workload
        self.previous = sim.snapshot()
        self.previous_arrivals = int(workload.counts["arrivals_started"])
        # Five snapshots provide a causal 40-second CPU baseline.
        self.cpu_snapshots = [self.previous]
        self.rows = []
        self.adapter = SharedFeatureAdapter(meta["services"], SERVICE_EDGES)
        self.compatibility = self.adapter.checkpoint_compatibility(meta)
        self.feature_contract_status = {
            name: "PASS" for name in SHARED_NODE_FEATURES
        }
        self.feature_contract_status["graph_edges"] = "PASS_STATIC_ONLY"
        self.last_gate = {
            "shared_contract": True,
            "frozen_checkpoint_compatible": bool(self.compatibility["compatible"]),
            "demand_source": "exogenous_arrival_trace_events",
        }

    def record(self, seconds=10):
        current = self.sim.snapshot()
        current_arrivals = int(self.workload.counts["arrivals_started"])
        self.cpu_snapshots.append(current)
        if len(self.cpu_snapshots) > 5:
            self.cpu_snapshots.pop(0)
        cpu_baseline = self.cpu_snapshots[0] if len(self.cpu_snapshots) == 5 else None
        if cpu_baseline is None:
            self.previous = current
            self.previous_arrivals = current_arrivals
            return None
        try:
            node, demand_target, cpu_target = self.adapter.from_simulator_snapshots(
                self.previous,
                current,
                previous_arrivals=self.previous_arrivals,
                current_arrivals=current_arrivals,
                cpu_window_previous=cpu_baseline,
                seconds=seconds,
            )
        except SharedFeatureContractError as exc:
            raise RuntimeError(f"Shared GAT-GRU observation unavailable: {exc}") from exc
        self.rows.append((node, demand_target, cpu_target))
        if len(self.rows) > 18:
            self.rows.pop(0)
        self.previous = current
        self.previous_arrivals = current_arrivals
        return node, demand_target, cpu_target

    def _require_checkpoint_adaptation(self):
        if not self.compatibility["compatible"]:
            raise RuntimeError(
                "Frozen GAT-GRU checkpoint incompatible with shared contract: "
                "requires one authorized DL adaptation run; PPO observation blocked"
            )

    def predict_40(self):
        if len(self.rows) != 18:
            raise RuntimeError(f"Expected 18 closed-loop history bins; got {len(self.rows)}")
        self._require_checkpoint_adaptation()
        raise RuntimeError("No adapted shared-contract checkpoint is installed")

    def predict_causally_compatible_40(self):
        return self.predict_40()


class PredictiveBoutiquePPOEnv(BoutiquePPOEnv):
    """Existing PPO shell with an explicit shared-contract compatibility gate."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.observation_space = spaces.Box(low=0.0, high=np.inf, shape=(105,), dtype=np.float32)
        self.gat_history = None

    def _advance(self, seconds):
        if self.gat_history is None:
            self.gat_history = SimulatedGATGRUHistory(
                self.sim, SPEC, DEMAND, CAPACITY, workload=self.workload
            )
        if seconds % 10:
            raise ValueError("shared GAT-GRU history requires 10-second bins")
        resource = 0.0
        for _ in range(int(seconds // 10)):
            resource += super()._advance(10)
            self.gat_history.record(10)
        return resource

    def _current(self, window_seconds, *, snapshot=None, collect_breaches=False):
        reactive = super()._current(
            window_seconds, snapshot=snapshot, collect_breaches=collect_breaches
        )
        if len(self.gat_history.rows) != 18:
            raise RuntimeError("No valid warmed-up shared feature history")
        # The existing frozen model is intentionally not fed a mismatched tensor.
        enriched = np.concatenate(
            (reactive, self.gat_history.predict_causally_compatible_40())
        ).astype(np.float32)
        self.last_obs = enriched
        return enriched

    def reset(self, *, seed=None, options=None):
        self.gat_history = None
        obs, info = super().reset(seed=seed, options=options)
        info["forecast_feature_contract"] = {
            "node_features": SHARED_NODE_FEATURES,
            "targets": SHARED_TARGETS,
            "dynamic_edge_features": (),
            "frozen_checkpoint_compatible": False,
            "requires_single_dl_adaptation_run": True,
        }
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = super().step(action)
        info["forecast_feature_contract"] = {
            "node_features": SHARED_NODE_FEATURES,
            "targets": SHARED_TARGETS,
            "dynamic_edge_features": (),
            "frozen_checkpoint_compatible": False,
            "requires_single_dl_adaptation_run": True,
        }
        return obs, reward, terminated, truncated, info
