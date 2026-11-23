"""Offline contracts for the canonical Digital Twin environment transitions."""

import ast
import copy
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb"
sys.path.insert(0, str(ROOT / "modeling-common"))
from twin_dynamics_contract import validate_physical_joint_transition
from twin_observation import (
    POLICY_CURRENT_FIELDS,
    build_policy_observation,
    policy_observation_block_dims,
)
from twin_reward import compute_twin_reward
CELL_ID = "298bf6e9"
SERVICES = (
    "frontend", "adservice", "cartservice", "checkoutservice",
    "currencyservice", "emailservice", "paymentservice",
    "productcatalogservice", "recommendationservice", "redis-cart",
    "shippingservice",
)
CONTROLLED = (
    "frontend", "cartservice", "currencyservice",
    "productcatalogservice", "recommendationservice",
)


@contextmanager
def _raises(expected):
    try:
        yield
    except expected:
        return
    raise AssertionError(f"expected {expected.__name__}")


def _replica_lifecycle(controlled=CONTROLLED, startup_mode="baseline"):
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cells = [cell for cell in notebook["cells"] if cell.get("id") == CELL_ID]
    assert len(cells) == 1, f"expected one canonical cell {CELL_ID}"
    tree = ast.parse("".join(cells[0]["source"]))
    classes = [
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ReplicaLifecycle"
    ]
    assert len(classes) == 1, "ReplicaLifecycle missing or duplicated"
    code = compile(
        ast.fix_missing_locations(ast.Module(body=classes, type_ignores=[])),
        f"{NOTEBOOK.name}:{CELL_ID}",
        "exec",
    )
    cfg = SimpleNamespace(
        controlled=tuple(controlled), min_replicas=1, max_replicas=3,
        max_total_app_pods=17, cooldown_ticks=6, tick_sec=10,
    )
    pilot_intervals = {
        "frontend": ((3.0, 6.0), (9.0, 12.0)),
        "currencyservice": ((2.0, 5.0), (7.0, 11.0)),
    }
    namespace = {
        "np": np,
        "CFG": cfg,
        "SERVICES": list(SERVICES),
        "SVC": {service: i for i, service in enumerate(SERVICES)},
        "V11_4_STARTUP_ABLATION": startup_mode,
        "V11_4_PILOT_READY_INTERVALS": pilot_intervals,
        "validate_physical_joint_transition": validate_physical_joint_transition,
        "PARAMS": {
            "startup_delay": {
                service: [10.0, 20.0, 30.0] for service in SERVICES
            },
            "drain_delay": {service: [] for service in SERVICES},
        },
    }
    exec(code, namespace)
    return namespace["ReplicaLifecycle"], namespace


def _digital_twin_env():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cells = [cell for cell in notebook["cells"] if cell.get("id") == "298bf6e9"]
    assert len(cells) == 1
    tree = ast.parse("".join(cells[0]["source"]))
    classes = [
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "DigitalTwinEnv"
    ]
    assert len(classes) == 1

    class Env:
        def reset(self, seed=None, options=None):
            return None

    class MultiDiscrete:
        def __init__(self, nvec):
            self.nvec = np.asarray(nvec)

    class Box:
        def __init__(self, low, high, shape, dtype):
            self.shape = shape
            self.dtype = dtype

    class FakeTwin:
        def __init__(self, seed):
            self.rng = np.random.default_rng(seed)
            self.lof_detector = self
            self.ticks = 0

        def set_scenario(self, scenario):
            self.scenario = scenario

        def reset(self):
            self.ticks = 0

        def tick(self, rates):
            self.ticks += 1
            x = np.full((len(SERVICES), 2), float(self.ticks))
            e = np.full((15, 4), 0.1 * self.ticks)
            ready = np.ones(len(SERVICES))
            return {
                "x": x, "e": e, "rps": ready, "cpu": ready,
                "mem_mib": ready, "p95": np.full(len(SERVICES), 100.0),
                "ready": ready, "pending": ready, "cooldown": ready,
                "error": np.zeros(len(SERVICES)),
                "error_model_supported": np.zeros(len(SERVICES), dtype=bool),
                "congestion": np.zeros(len(SERVICES)), "physical_pods": 11,
                "ood": np.zeros(len(SERVICES)),
            }

        def fit_lof_detector(self):
            return None

        def apply_action(self, action):
            return {"changes": int(np.sum(np.asarray(action) != 1)),
                    "reversals": 0, "blocked": 0}

        def score_samples(self, x):
            return np.zeros(len(x))

    cfg = SimpleNamespace(
        controlled=CONTROLLED, history_ticks=18, decision_ticks=3,
        slo_ms=300.0, max_total_app_pods=17, saturation_limit_pct=0.8,
        reward_sla=5.0, reward_error=2.0, reward_pods=0.02,
        reward_scale=0.1, reward_reversal=0.25, reward_blocked=0.05,
        lambda_uncertainty=5.0, lof_anomaly_threshold=-1.5,
    )
    episodes = [{"key": "integration", "scenario": "normal",
                 "rates": [1.0] * 21}]
    namespace = {
        "gym": SimpleNamespace(Env=Env),
        "spaces": SimpleNamespace(MultiDiscrete=MultiDiscrete, Box=Box),
        "np": np, "CFG": cfg, "SERVICES": list(SERVICES),
        "SVC": {service: i for i, service in enumerate(SERVICES)},
        "EDGES": [(index, (index + 1) % len(SERVICES)) for index in range(15)],
        "PREDICTOR": SimpleNamespace(
            meta={"node_features": [], "edge_features": [
                      "call_rate", "call_ratio", "edge_error_rate",
                      "edge_latency_p95_ms",
                  ],
                  "targets": ["rps_in", "cpu_cores"]}),
        "fd": SimpleNamespace(EF=["call_rate", "call_ratio",
                                  "edge_error_rate", "edge_latency_p95_ms"]),
        "DigitalTwin": FakeTwin,
        "POLICY_CURRENT_FIELDS": POLICY_CURRENT_FIELDS,
        "build_policy_observation": build_policy_observation,
        "policy_observation_block_dims": policy_observation_block_dims,
        "compute_twin_reward": compute_twin_reward,
    }
    code = compile(
        ast.fix_missing_locations(ast.Module(body=classes, type_ignores=[])),
        f"{NOTEBOOK.name}:DigitalTwinEnv", "exec",
    )
    exec(code, namespace)
    env_type = namespace["DigitalTwinEnv"]
    env_type._forecast = lambda self: np.zeros((6, len(SERVICES), 2), np.float32)
    return env_type, episodes


def _state(**replicas):
    state = np.ones(len(SERVICES), dtype=int)
    for service, value in replicas.items():
        state[SERVICES.index(service)] = value
    return state


def _install_state(lifecycle, desired, ready=None):
    lifecycle.desired = desired.copy()
    lifecycle.ready = (desired if ready is None else ready).copy()
    lifecycle.pending = [[] for _ in SERVICES]
    lifecycle.terminating = [[] for _ in SERVICES]
    lifecycle.cooldown = np.zeros(len(SERVICES), dtype=int)
    lifecycle.last_delta = np.zeros(len(SERVICES), dtype=int)


def _action(order, **deltas):
    return np.asarray([deltas.get(service, 0) + 1 for service in order], dtype=int)


def _snapshot(lifecycle):
    return {
        "desired": lifecycle.desired.copy(),
        "ready": lifecycle.ready.copy(),
        "pending": copy.deepcopy(lifecycle.pending),
        "terminating": copy.deepcopy(lifecycle.terminating),
        "cooldown": lifecycle.cooldown.copy(),
        "last_delta": lifecycle.last_delta.copy(),
        "rng": copy.deepcopy(lifecycle.rng.bit_generator.state),
    }


def _assert_snapshot_equal(actual, expected):
    for field in ("desired", "ready", "cooldown", "last_delta"):
        assert np.array_equal(getattr(actual, field), expected[field]), field
    assert actual.pending == expected["pending"]
    assert actual.terminating == expected["terminating"]
    assert actual.rng.bit_generator.state == expected["rng"]


def test_joint_swap_at_budget_is_rejected_when_drain_is_unsupported():
    lifecycle_type, _ = _replica_lifecycle()
    lifecycle = lifecycle_type(np.random.default_rng(41))
    desired = _state(
        frontend=2, cartservice=3, currencyservice=3,
        productcatalogservice=1, recommendationservice=2,
    )
    assert desired.sum() == 17  # includes redis-cart
    _install_state(lifecycle, desired)

    before = _snapshot(lifecycle)
    result = lifecycle.apply(
        _action(CONTROLLED, frontend=1, recommendationservice=-1)
    )

    assert result == {
        "changes": 0, "reversals": 0, "blocked": 2,
        "budget_blocks": 0, "startup_blocks": 0, "drain_blocks": 2, "physical_pods": 17,
    }
    _assert_snapshot_equal(lifecycle, before)


def test_controlled_service_order_does_not_change_per_service_results():
    desired = _state(
        frontend=1, cartservice=1, currencyservice=1,
        productcatalogservice=1, recommendationservice=2,
    )
    forward_type, _ = _replica_lifecycle(CONTROLLED)
    reverse_order = tuple(reversed(CONTROLLED))
    reverse_type, _ = _replica_lifecycle(reverse_order)
    forward = forward_type(np.random.default_rng(73))
    reverse = reverse_type(np.random.default_rng(73))
    _install_state(forward, desired)
    _install_state(reverse, desired)

    forward_result = forward.apply(
        _action(
            CONTROLLED, frontend=1, cartservice=1,
            currencyservice=1, recommendationservice=-1,
        )
    )
    reverse_result = reverse.apply(
        _action(
            reverse_order, frontend=1, cartservice=1,
            currencyservice=1, recommendationservice=-1,
        )
    )

    assert forward_result == reverse_result
    assert np.array_equal(forward.desired, reverse.desired)
    assert np.array_equal(forward.ready, reverse.ready)
    assert forward.pending == reverse.pending
    assert np.array_equal(forward.cooldown, reverse.cooldown)
    assert np.array_equal(forward.last_delta, reverse.last_delta)
    assert forward.rng.bit_generator.state == reverse.rng.bit_generator.state


def test_over_budget_joint_target_rejects_without_state_or_rng_mutation():
    lifecycle_type, _ = _replica_lifecycle()
    lifecycle = lifecycle_type(np.random.default_rng(101))
    desired = _state(
        frontend=2, cartservice=3, currencyservice=3,
        productcatalogservice=1, recommendationservice=2,
    )
    ready = desired.copy()
    ready[SERVICES.index("frontend")] = 1
    _install_state(lifecycle, desired, ready)
    lifecycle.pending[SERVICES.index("frontend")] = [7.0]
    lifecycle.cooldown[SERVICES.index("shippingservice")] = 2
    lifecycle.last_delta[SERVICES.index("frontend")] = -1
    before = _snapshot(lifecycle)

    result = lifecycle.apply(_action(CONTROLLED, frontend=1))

    assert result == {
        "changes": 0, "reversals": 0, "blocked": 1,
        "budget_blocks": 1, "startup_blocks": 0, "drain_blocks": 0, "physical_pods": 17,
    }
    _assert_snapshot_equal(lifecycle, before)


def test_bounds_cooldown_startup_and_scale_down_contracts():
    lifecycle_type, _ = _replica_lifecycle(startup_mode="pilot_upper")
    lifecycle = lifecycle_type(np.random.default_rng(17))
    desired = _state(
        frontend=1, cartservice=2, currencyservice=1,
        productcatalogservice=3,
    )
    _install_state(lifecycle, desired)
    lifecycle.cooldown[SERVICES.index("cartservice")] = 1

    result = lifecycle.apply(
        _action(
            CONTROLLED, frontend=1, cartservice=1,
            currencyservice=1, productcatalogservice=1,
        )
    )
    assert result == {
        "changes": 2, "reversals": 0, "blocked": 2,
        "budget_blocks": 0, "startup_blocks": 0, "drain_blocks": 0, "physical_pods": 16,
    }
    assert lifecycle.desired[SERVICES.index("frontend")] == 2
    assert lifecycle.desired[SERVICES.index("currencyservice")] == 2
    assert lifecycle.ready[SERVICES.index("frontend")] == 1
    assert lifecycle.ready[SERVICES.index("currencyservice")] == 1
    assert lifecycle.pending[SERVICES.index("frontend")][0] in (6.0, 12.0)
    assert lifecycle.pending[SERVICES.index("currencyservice")][0] in (5.0, 11.0)
    assert lifecycle.cooldown[SERVICES.index("frontend")] == 6
    assert lifecycle.cooldown[SERVICES.index("cartservice")] == 1
    assert lifecycle.cooldown[SERVICES.index("productcatalogservice")] == 0

    lifecycle.advance()
    lifecycle.advance()
    assert lifecycle.ready[SERVICES.index("frontend")] == 2
    assert lifecycle.ready[SERVICES.index("currencyservice")] == 2

    lifecycle.cooldown[:] = 0
    lifecycle.last_delta[SERVICES.index("frontend")] = 1
    before_down = _snapshot(lifecycle)
    down = lifecycle.apply(_action(CONTROLLED, frontend=-1))
    assert down == {
        "changes": 0, "reversals": 0, "blocked": 1,
        "budget_blocks": 0, "startup_blocks": 0, "drain_blocks": 1, "physical_pods": 16,
    }
    _assert_snapshot_equal(lifecycle, before_down)
    assert lifecycle.ready[SERVICES.index("frontend")] == 2
    assert lifecycle.pending[SERVICES.index("frontend")] == []

    with _raises(ValueError):
        lifecycle.apply(np.ones(4, dtype=int))
    with _raises(ValueError):
        lifecycle.apply(np.asarray([1, 1, np.nan, 1, 1]))
    with _raises(ValueError):
        lifecycle.apply(np.asarray([1, 1, 3, 1, 1]))


def test_fixed_seed_reproduces_multi_service_startup_side_effects():
    lifecycle_type, _ = _replica_lifecycle()
    first = lifecycle_type(np.random.default_rng(2026))
    second = lifecycle_type(np.random.default_rng(2026))
    action = _action(CONTROLLED, frontend=1, cartservice=1, currencyservice=1)

    first_result = first.apply(action)
    second_result = second.apply(action)

    assert first_result == second_result == {
        "changes": 3, "reversals": 0, "blocked": 0,
        "budget_blocks": 0, "startup_blocks": 0, "drain_blocks": 0, "physical_pods": 14,
    }
    assert np.array_equal(first.desired, second.desired)
    assert first.pending == second.pending
    assert np.array_equal(first.cooldown, second.cooldown)
    assert first.rng.bit_generator.state == second.rng.bit_generator.state


def test_supported_drain_keeps_ready_and_physical_until_completion():
    lifecycle_type, namespace = _replica_lifecycle()
    namespace["PARAMS"]["drain_delay"]["frontend"] = [15.0]
    lifecycle = lifecycle_type(np.random.default_rng(303))
    desired = _state(frontend=2)
    _install_state(lifecycle, desired)

    result = lifecycle.apply(_action(CONTROLLED, frontend=-1))

    assert result == {
        "changes": 1, "reversals": 0, "blocked": 0,
        "budget_blocks": 0, "startup_blocks": 0, "drain_blocks": 0, "physical_pods": 12,
    }
    frontend = SERVICES.index("frontend")
    assert lifecycle.desired[frontend] == 1
    assert lifecycle.ready[frontend] == 2
    assert lifecycle.terminating[frontend] == [15.0]
    lifecycle.cooldown[:] = 0
    before_reversal = _snapshot(lifecycle)
    reversal = lifecycle.apply(_action(CONTROLLED, frontend=1))
    assert reversal == {
        "changes": 0, "reversals": 0, "blocked": 1,
        "budget_blocks": 0, "startup_blocks": 0,
        "drain_blocks": 1, "physical_pods": 12,
    }
    _assert_snapshot_equal(lifecycle, before_reversal)
    lifecycle.advance()
    assert lifecycle.ready[frontend] == 2
    assert lifecycle.physical_pods() == 12
    lifecycle.advance()
    assert lifecycle.ready[frontend] == 1
    assert lifecycle.terminating[frontend] == []
    assert lifecycle.physical_pods() == 11


def test_long_multi_pending_startups_survive_drain_completion_invariant():
    lifecycle_type, namespace = _replica_lifecycle()
    namespace["PARAMS"]["startup_delay"]["frontend"] = [25.0]
    namespace["PARAMS"]["drain_delay"]["cartservice"] = [10.0]
    lifecycle = lifecycle_type(np.random.default_rng(606))
    desired = _state(frontend=1, cartservice=2)
    _install_state(lifecycle, desired)

    # Two frontend Pods are already valid physical startups toward desired=3.
    frontend = SERVICES.index("frontend")
    cart = SERVICES.index("cartservice")
    lifecycle.desired[frontend] = 3
    lifecycle.pending[frontend] = [25.0, 25.0]
    assert lifecycle.ready[frontend] == 1
    assert lifecycle.physical_pods() == 14

    # Complete an independent supported drain while frontend remains pending.
    lifecycle.terminating[cart] = [10.0]
    lifecycle.desired[cart] = 1
    lifecycle.advance()

    assert lifecycle.ready[frontend] == 1
    assert lifecycle.pending[frontend] == [15.0, 15.0]
    assert lifecycle.ready[frontend] + len(lifecycle.pending[frontend]) == 3
    assert lifecycle.ready[cart] == 1
    assert lifecycle.terminating[cart] == []
    assert lifecycle.physical_pods() == 13
    assert lifecycle.physical_pods() <= 17

    lifecycle.advance()
    assert lifecycle.pending[frontend] == [5.0, 5.0]
    assert lifecycle.ready[frontend] == 1
    lifecycle.advance()
    assert lifecycle.pending[frontend] == []
    assert lifecycle.ready[frontend] == lifecycle.desired[frontend] == 3
    assert lifecycle.physical_pods() == 13


def test_supported_swap_at_full_budget_rejects_transient_pod_18_atomically():
    lifecycle_type, namespace = _replica_lifecycle()
    namespace["PARAMS"]["drain_delay"]["recommendationservice"] = [20.0]
    lifecycle = lifecycle_type(np.random.default_rng(404))
    desired = _state(
        frontend=2, cartservice=3, currencyservice=3,
        productcatalogservice=1, recommendationservice=2,
    )
    _install_state(lifecycle, desired)
    before = _snapshot(lifecycle)

    result = lifecycle.apply(
        _action(CONTROLLED, frontend=1, recommendationservice=-1)
    )

    assert result == {
        "changes": 0, "reversals": 0, "blocked": 2,
        "budget_blocks": 2, "startup_blocks": 0, "drain_blocks": 0, "physical_pods": 17,
    }
    _assert_snapshot_equal(lifecycle, before)


def test_unsupported_startup_rejects_without_fallback_or_rng_consumption():
    lifecycle_type, namespace = _replica_lifecycle()
    namespace["PARAMS"]["startup_delay"]["frontend"] = []
    lifecycle = lifecycle_type(np.random.default_rng(505))
    before = _snapshot(lifecycle)

    result = lifecycle.apply(_action(CONTROLLED, frontend=1))

    assert result == {
        "changes": 0, "reversals": 0, "blocked": 1,
        "budget_blocks": 0, "startup_blocks": 1,
        "drain_blocks": 0, "physical_pods": 11,
    }
    _assert_snapshot_equal(lifecycle, before)


def test_episode_termination_contract_is_preserved():
    env_type, episodes = _digital_twin_env()
    first = env_type(episodes, seed=42, sequential=True)
    second = env_type(episodes, seed=42, sequential=True)

    first_obs, first_info = first.reset(seed=42)
    second_obs, second_info = second.reset(seed=42)
    assert np.array_equal(first_obs, second_obs)
    assert first_info == second_info == {"episode": "integration"}
    assert first.action_space.nvec.tolist() == [3] * len(CONTROLLED)

    action = np.ones(len(CONTROLLED), dtype=int)
    obs, reward, terminated, truncated, info = first.step(action)
    assert obs.shape == first.observation_space.shape
    assert np.isfinite(obs).all()
    assert np.isfinite(reward)
    assert terminated is True
    assert truncated is False
    assert info["total_replicas"] == len(SERVICES)

    with _raises(RuntimeError):
        first.step(action)
