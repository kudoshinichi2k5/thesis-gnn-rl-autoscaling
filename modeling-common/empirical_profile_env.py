"""Restricted profile-conditioned diagnostic environment; never authorizes PPO."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import gymnasium as gym
from gymnasium import spaces
import numpy as np

from control_oriented_simulator import CONTROLLED_SERVICES, SERVICES, SERVICE_EDGES
from twin_reward import compute_twin_reward

NODE_FEATURES = ("rps_in", "rps_in_delta", "rps_per_replica", "latency_p50_ms",
                 "latency_p95_ms", "cpu_cores", "mem_mib", "net_rx_kBps",
                 "net_tx_kBps", "replicas")
EDGE_FEATURES = ("call_rate", "call_ratio", "edge_latency_p95_ms")


class UnsupportedProfile(RuntimeError):
    """Abort the whole diagnostic run, not a reward-bearing terminal state."""


class ProfileStore:
    def __init__(self, rows, manifest):
        if manifest.get("autonomous_training_eligible") is not False:
            raise ValueError("development profiles must not authorize PPO")
        self.rows = list(rows)
        self.manifest = manifest

    @classmethod
    def load(cls, directory):
        directory = Path(directory)
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        raw = (directory / "profiles.jsonl").read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest["profiles_sha256"]:
            raise ValueError("profile store hash mismatch")
        store = cls([json.loads(line) for line in raw.splitlines() if line], manifest)
        if "v5_inventory_sha256" in manifest:
            inventory = (directory / "v5_inventory.jsonl").read_bytes()
            if hashlib.sha256(inventory).hexdigest() != manifest["v5_inventory_sha256"]:
                raise ValueError("v5 inventory hash mismatch")
            store.v5_inventory = [json.loads(line) for line in inventory.splitlines() if line]
        else:
            store.v5_inventory = []
        return store

    @staticmethod
    def usable(row, scenario, config, state_vector, lifecycle, action_context, rate, tolerance, excluded, excluded_executions=()):
        return (
            row.get("split") == "train" and row.get("trace_group") not in excluded
            and row.get("execution_id") not in excluded_executions
            and row.get("scenario") == scenario and row.get("replica_vector") == config
            and row.get("state_vector") == state_vector
            and row.get("lifecycle_kind") in (lifecycle, lifecycle + "_desired_available_only")
            and row.get("action_context") == action_context
            and row.get("physical_budget_verified") is True
            and (row.get("predictor_encoding_eligible") is True
                 or row.get("predictor_telemetry_complete") is True)
            and abs(row["scheduled_rps_asof"] - rate) <= tolerance
        )

    def candidates(self, scenario, config, state_vector, lifecycle, action_context, rate, tolerance, excluded,
                   excluded_executions=()):
        return [r for r in self.rows
                if self.usable(r, scenario, config, state_vector, lifecycle, action_context, rate, tolerance,
                               excluded, excluded_executions)]

    def warmup_blocks(self, scenario, config, state_vector, rate, tolerance, excluded, excluded_executions=()):
        by_execution = defaultdict(list)
        for row in self.rows:
            if self.usable(row, scenario, config, state_vector, "steady", "steady_after_30s_screen",
                           row["scheduled_rps_asof"], 0, excluded, excluded_executions):
                by_execution[row["execution_id"]].append(row)
        blocks = []
        for group in by_execution.values():
            group.sort(key=lambda r: r["start_epoch"])
            for index in range(17, len(group)):
                block = group[index - 17:index + 1]
                if (abs(block[-1]["scheduled_rps_asof"] - rate) <= tolerance
                        and all(b["start_epoch"] - a["start_epoch"] == 10 for a, b in zip(block, block[1:]))):
                    blocks.append(block)
        return blocks

    def factual_history(self, execution_id, end_epoch):
        rows = sorted((r for r in self.rows if r["execution_id"] == execution_id
                       and r["end_epoch"] <= end_epoch), key=lambda r: r["start_epoch"])
        block = rows[-18:]
        if (len(block) != 18 or block[-1]["end_epoch"] != end_epoch
                or not all(r.get("predictor_encoding_eligible") is True for r in block)
                or any(b["start_epoch"] - a["start_epoch"] != 10 for a, b in zip(block, block[1:]))):
            raise UnsupportedProfile("no complete factual 18-bin encoded history")
        return block


def _features(row):
    if "predictor_nodes" in row:
        nodes = np.asarray(row["predictor_nodes"], dtype=np.float64)
        edges = np.asarray(row["predictor_edges"], dtype=np.float64)
    else:
        nodes = np.asarray([[row["services"][s][name] for name in NODE_FEATURES]
                            for s in SERVICES], dtype=np.float64)
        edges = np.asarray([[row["edges"][f"{a}->{b}"][name] for name in EDGE_FEATURES]
                            for a, b in SERVICE_EDGES], dtype=np.float64)
    if nodes.shape != (len(SERVICES), len(NODE_FEATURES)) or edges.shape != (len(SERVICE_EDGES), len(EDGE_FEATURES)):
        raise UnsupportedProfile("predictor input shape mismatch")
    if not np.isfinite(nodes).all() or not np.isfinite(edges).all():
        raise UnsupportedProfile("donor telemetry is missing or non-finite")
    if np.any(nodes[:, [0, 2, 3, 4, 5, 6, 7, 8, 9]] < 0) or np.any(edges < 0):
        raise ValueError("negative donor telemetry")
    return nodes, edges


def _lifecycle(simulator):
    if any(s.terminating for s in simulator.state.values()):
        return "terminating"
    if any(s.starting_remaining_sec for s in simulator.state.values()):
        return "startup"
    return "steady"


def _config(simulator):
    return {name: simulator.state[name].ready for name in SERVICES}


def _state_vector(simulator):
    return {name: {"desired": state.desired, "ready": state.ready,
                   "pending": len(state.starting_remaining_sec), "terminating": state.terminating,
                   "physical": state.physical} for name, state in simulator.state.items()}


def _outcome(rows, slo_ms):
    requests = []
    for row in rows:
        if "client_completions" in row:
            if not row["completion_cohort_usable"]:
                raise UnsupportedProfile("completion cohort unavailable")
            requests.extend((row, request) for request in row["client_completions"])
        else:
            if not row["outcome_complete"]:
                raise UnsupportedProfile("client outcome unavailable")
            requests.extend((row, request) for request in row["client_requests"])
    if not requests:
        raise UnsupportedProfile("client outcome unavailable")
    latencies = []
    errors = 0
    for row, request in requests:
        latency, status = request["latency_ms"], request["status"]
        start, end = request["start_epoch"], request["end_epoch"]
        if (request["censored"] or not isinstance(latency, (int, float))
                or not math.isfinite(latency) or latency < 0
                or not isinstance(status, (int, float)) or not math.isfinite(status)
                or not isinstance(start, (int, float)) or not math.isfinite(start)
                or not isinstance(end, (int, float)) or not math.isfinite(end)
                or not start <= end
                or not row["start_epoch"] <= end < row["end_epoch"]):
            raise UnsupportedProfile("client outcome is incomplete")
        latencies.append(float(latency))
        errors += int(bool(request["error"]) or status >= 400 or status == 0)
    latencies.sort()
    return {"client_p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
            "error_fraction": errors / len(latencies),
            "slo_violation_fraction": sum(x > slo_ms for x in latencies) / len(latencies),
            "operation_completions": len(latencies), "population": "completion_cohort"}


class EmpiricalProfileEnv(gym.Env):
    """Thirty-second decisions over three ten-second diagnostic telemetry ticks."""

    metadata = {"render_modes": []}

    def __init__(self, *, store, simulator, workload, evaluation_trace_group=None,
                 evaluation_execution_id=None, rate_tolerance,
                 reward_config, predictive=False, predictor=None, permitted_transitions=()):
        if bool(evaluation_trace_group) == bool(evaluation_execution_id):
            raise ValueError("exclude exactly one trace group or one execution")
        if isinstance(rate_tolerance, bool) or not math.isfinite(rate_tolerance) or rate_tolerance < 0:
            raise ValueError("rate tolerance must be explicitly finite and nonnegative")
        if not workload or len(workload) % 3 or any(set(x) != {"scenario", "scheduled_rps_asof"}
                               or not isinstance(x["scenario"], str)
                               or not isinstance(x["scheduled_rps_asof"], (int, float))
                               or not math.isfinite(x["scheduled_rps_asof"])
                               or x["scheduled_rps_asof"] < 0 for x in workload):
            raise ValueError("workload must contain only exogenous as-of scenario/rate")
        if predictive and predictor is None:
            raise ValueError("predictive variant requires frozen serving")
        self.store, self.initial_simulator = store, deepcopy(simulator)
        self.workload = list(workload)
        self.excluded = {evaluation_trace_group} if evaluation_trace_group else set()
        self.excluded_executions = {evaluation_execution_id} if evaluation_execution_id else set()
        self.evidence_scope = "execution_held_out_dependent" if evaluation_execution_id else "trace_held_out"
        self.tolerance, self.reward_config = rate_tolerance, dict(reward_config)
        self.predictive, self.predictor = predictive, predictor
        self.permitted_transitions = set(permitted_transitions)
        self.action_space = spaces.Discrete(1 + 2 * len(CONTROLLED_SERVICES))
        self.observation_space = spaces.Box(-np.inf, np.inf, shape=(57,), dtype=np.float32)
        self.autonomous_training_eligible = False

    def _draw(self, rows):
        if not rows:
            raise UnsupportedProfile("no donor for the requested state/workload/lifecycle and holdout")
        return rows[int(self.np_random.integers(len(rows)))]

    def _eligible(self, simulator, action_context, index):
        ctx = self.workload[index]
        return self.store.candidates(ctx["scenario"], _config(simulator), _state_vector(simulator), _lifecycle(simulator),
                                     action_context, ctx["scheduled_rps_asof"], self.tolerance, self.excluded,
                                     self.excluded_executions)

    @staticmethod
    def _context_after(context, action, simulator):
        context = tuple((service, delta, age + 10) for service, delta, age in context)
        if action:
            service = CONTROLLED_SERVICES[(action - 1) // 2]
            delta = -1 if (action - 1) % 2 == 0 else 1
            context += ((service, delta, 10),)
        context = tuple(item for item in context if item[2] < 40
                        or simulator.state[item[0]].starting_remaining_sec
                        or simulator.state[item[0]].terminating)
        return context

    @staticmethod
    def _context_label(context):
        if not context:
            return "steady_after_30s_screen"
        if any(age > 40 for _, _, age in context):
            raise UnsupportedProfile("transition outlived the finite recovery support")
        return "|".join(f"{service}:{delta:+d}:{age}" for service, delta, age in context)

    def _plans(self, action, *, observed_ticks=False):
        sim, context = deepcopy(self.simulator), self.recent_action
        candidates, transitions = [], []
        for offset in range(3):
            request = {}
            if action and offset == 0:
                service = CONTROLLED_SERVICES[(action - 1) // 2]
                request[service] = -1 if (action - 1) % 2 == 0 else 1
            result = sim.step(workload=None, elapsed_sec=10, action=request)
            if result["action_result"]["status"] == "BLOCKED":
                return []
            context = self._context_after(context, action if offset == 0 else 0, sim)
            rate_index = self.index + offset if observed_ticks else self.index
            rows = self._eligible(sim, self._context_label(context), rate_index)
            rows = [r for r in rows if r.get("completion_cohort_usable", r.get("outcome_complete", False))]
            candidates.append(rows)
            transitions.append(result)
        lookup = [{(r["execution_id"], r["start_epoch"]): r for r in group} for group in candidates]
        plans = []
        for first in candidates[0]:
            key = first["execution_id"]
            second = lookup[1].get((key, first["start_epoch"] + 10))
            third = lookup[2].get((key, first["start_epoch"] + 20))
            if second is not None and third is not None:
                plans.append(([first, second, third], sim, context, transitions))
        return plans

    def action_masks(self):
        if self.factual or self.index >= len(self.workload):
            return np.zeros(self.action_space.n, dtype=np.int8)
        mask = np.zeros(self.action_space.n, dtype=np.int8)
        mask[0] = int(bool(self._plans(0)))
        for i, service in enumerate(CONTROLLED_SERVICES):
            for j, delta in enumerate((-1, 1)):
                before = self.simulator.state[service].desired
                if (service, before, before + delta) not in self.permitted_transitions:
                    continue
                action = 1 + 2 * i + j
                if self._plans(action):
                    mask[action] = 1
        return mask

    def _observation(self, row):
        current = []
        encoded, _ = _features(row)
        for name in CONTROLLED_SERVICES:
            service, state = encoded[SERVICES.index(name)], self.simulator.state[name]
            current.extend((service[0], service[5], service[6], service[4],
                            state.ready, len(state.starting_remaining_sec),
                            self.simulator.cooldown_remaining_sec[name] / 10))
        future = np.zeros((2, len(CONTROLLED_SERVICES), 2), dtype=np.float64)
        if self.predictive:
            nodes, edges = zip(*[_features(item) for item in self.history])
            times = np.arange(18, dtype=float) * 10
            predicted = self.predictor.predict(
                np.asarray(nodes), np.asarray(edges), sample_times_epoch=times,
                node_feature_order=NODE_FEATURES, edge_feature_order=EDGE_FEATURES,
                service_order=SERVICES, edge_order=SERVICE_EDGES, source_units="sampled",
                now=float(times[-1]))
            for h, horizon in enumerate((30, 60)):
                forecast = predicted["forecasts"][horizon]
                for i, name in enumerate(CONTROLLED_SERVICES):
                    future[h, i] = (forecast["operational_rps_in"][name], forecast["cpu_cores"][name])
        physical = 0 if self.factual else self.simulator.resource_ledger()["physical_pods_total"]
        values = np.asarray([*current, *future.ravel(), physical, int(not self.factual)],
                            dtype=np.float32)
        if not np.isfinite(values).all():
            raise UnsupportedProfile("observation is missing or non-finite")
        return values

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.simulator, self.index, self.recent_action, self.factual = deepcopy(self.initial_simulator), 0, (), False
        if _lifecycle(self.simulator) != "steady":
            raise UnsupportedProfile("initial lifecycle is not steady")
        options = options or {}
        if options:
            if set(options) != {"factual_execution_id", "factual_end_epoch"}:
                raise ValueError("invalid factual reset options")
            self.history = self.store.factual_history(options["factual_execution_id"], options["factual_end_epoch"])
            if self.history[-1]["replica_vector"] != _config(self.simulator):
                raise UnsupportedProfile("factual ready vector differs from simulator initialization")
            self.factual = True
            return self._observation(self.history[-1]), {
                "mode": "FACTUAL_INFERENCE_ONLY", "training_eligible": False,
                "physical_inventory_known": False, "donor_execution": options["factual_execution_id"],
                "predictor_missingness": self.history[-1]["predictor_missingness"]}
        ctx = self.workload[self.index]
        blocks = self.store.warmup_blocks(ctx["scenario"], _config(self.simulator), _state_vector(self.simulator),
                                          ctx["scheduled_rps_asof"], self.tolerance, self.excluded,
                                          self.excluded_executions)
        self.history = list(self._draw(blocks))
        for row in self.history:
            _features(row)
        return self._observation(self.history[-1]), {
            "mode": "DIAGNOSTIC_ONLY", "training_eligible": False, "evidence_scope": self.evidence_scope,
            "donor_trace_group": self.history[-1]["trace_group"]}

    def step(self, action):
        if self.factual:
            raise UnsupportedProfile("factual D1 has no verified physical inventory; no reward or transition")
        if not self.action_space.contains(action):
            raise ValueError("invalid action")
        mask = self.action_masks()
        if not mask[0]:
            raise UnsupportedProfile("hold context unsupported; abort run without terminal reward")
        if not mask[action]:
            raise ValueError("action not supported by lifecycle and profile evidence")
        donors, candidate, next_context, transitions = deepcopy(
            self._draw(self._plans(action, observed_ticks=True)))
        outcome = _outcome(donors, self.reward_config["slo_ms"])
        history = list(self.history)
        for donor in donors:
            nodes, _ = _features(donor)
            previous, _ = _features(history[-1])
            nodes[:, 1] = nodes[:, 0] - previous[:, 0]
            if "predictor_nodes" in donor:
                donor["predictor_nodes"] = nodes.tolist()
            else:
                for i, service in enumerate(SERVICES):
                    donor["services"][service]["rps_in_delta"] = float(nodes[i, 1])
            history = [*history[1:], donor]
        ledger = candidate.resource_ledger()
        ready_mean = sum(x["resources_after_action"]["ready_pods_total"] for x in transitions) / 3
        physical_mean = sum(x["resources_after_action"]["physical_pods_total"] for x in transitions) / 3
        reward, terms = compute_twin_reward(
            frontend_p95_ms=[outcome["client_p95_ms"]],
            frontend_error_rate=[outcome["error_fraction"]],
            ready_replicas=[ready_mean],
            action_result=transitions[0]["action_result"], total_replicas=ledger["physical_pods_total"],
            **self.reward_config)
        physical_nonready_cost = self.reward_config["reward_pods"] * (physical_mean - ready_mean)
        reward -= physical_nonready_cost
        terms["physical_nonready_cost"] = physical_nonready_cost
        self.simulator = candidate
        self.recent_action = next_context
        self.history = history
        self.index += 3
        observation = self._observation(donors[-1])
        return observation, float(reward), self.index == len(self.workload), False, {
            "outcome": outcome, "reward_terms": terms, "resources": ledger,
            "donor_execution": donors[-1]["execution_id"], "donor_trace_group": donors[-1]["trace_group"],
            "mode": "DIAGNOSTIC_ONLY", "training_eligible": False, "evidence_scope": self.evidence_scope,
        }
