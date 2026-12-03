import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeling-common"))

from boutique_request_paths import operation_stages
from control_oriented_simulator import SERVICES, ServiceSpec
from request_queue_gym import RequestQueueEnv
from request_queue_simulator import CONTROLLED, RequestQueueSimulator
from session_workload import SessionWorkload


def make_sim(*, demand=None, capacity=None, startup=1.0, drain=1.0,
             initial=1, minimum=1, maximum=4, tick=0.5, queue_limits=10000):
    demand = demand or dict.fromkeys(SERVICES, 1.0)
    capacity = capacity or dict.fromkeys(SERVICES, 1.0)
    return RequestQueueSimulator(
        specs={service: ServiceSpec(0.1, 2.0) for service in SERVICES},
        demand_core_seconds=demand,
        effective_capacity_cores=capacity,
        startup_seconds=dict.fromkeys(SERVICES, startup),
        drain_seconds=dict.fromkeys(SERVICES, drain),
        initial_replicas=dict.fromkeys(SERVICES, initial),
        min_replicas=dict.fromkeys(SERVICES, minimum),
        max_replicas={service: 1 if service == "redis-cart" else maximum for service in SERVICES},
        tick_seconds=tick,
        queue_limits=queue_limits,
    )


def hold_action():
    return {service: 0 for service in CONTROLLED}


def test_acceptance_actions_paths_and_accounting():
    sim = make_sim(demand=dict.fromkeys(SERVICES, 0.25), capacity=dict.fromkeys(SERVICES, 2.0))
    assert len(CONTROLLED) == 10 and "redis-cart" not in CONTROLLED

    simultaneous = {service: 1 for service in CONTROLLED}
    applied = sim.scale(simultaneous)
    assert set(applied) == set(CONTROLLED)
    sim.advance(2)

    for service in CONTROLLED:
        assert sim.scale({**hold_action(), service: -1})[service] == -1
        assert sim.scale({**hold_action(), service: 1})[service] == 1

    stages = (("frontend", "currencyservice"), ("cartservice", "paymentservice"), ("emailservice",))
    request = sim.schedule(2.0, stages)
    sim.advance(8)
    state = sim.snapshot()
    assert sim.requests[request].completed_at is not None
    assert state["requests"]["completed"] == 1
    assert state["offered_requests"] == 1
    assert state["admitted_requests"] == 1
    assert sum(state["requests"][key] for key in ("waiting", "active", "completed", "cancelled")) == 1
    assert sum(state["invocations_completed"].values()) == 5

    browse = operation_stages("browse", cart_items=0)
    assert browse[0] == ("frontend",)
    assert ("redis-cart",) in browse
    assert operation_stages("checkout", cart_items=2).index(("paymentservice",)) < operation_stages("checkout", cart_items=2).index(("emailservice",))


def test_acceptance_queue_lifecycle_rejection_and_replicas():
    sim = make_sim(demand=dict.fromkeys(SERVICES, 2.0), capacity=dict.fromkeys(SERVICES, 0.25),
                   startup=2.0, drain=1.0, queue_limits=2)
    for _ in range(5):
        sim.schedule(0.0, (("frontend",),))
    sim.advance(2)
    state = sim.snapshot()
    assert state["rejected_requests"] == 3
    assert state["services"]["frontend"]["queued_invocations"] <= 2

    sim.scale({**hold_action(), "frontend": 1})
    assert sim.snapshot()["services"]["frontend"]["starting"] == 1
    sim.advance(4)
    assert sim.snapshot()["services"]["frontend"]["ready"] >= 2
    sim.scale({**hold_action(), "frontend": -1})
    assert sim.snapshot()["services"]["frontend"]["physical"] >= 1
    allocated_before = sim.snapshot()["allocated_pod_seconds"]
    sim.advance(2)
    assert sim.snapshot()["allocated_pod_seconds"] >= allocated_before


def test_acceptance_controlled_bottlenecks_and_fixed_redis():
    demand = dict.fromkeys(SERVICES, 0.1)
    demand["frontend"] = 2.0
    demand["cartservice"] = 0.5
    sim = make_sim(demand=demand, capacity=dict.fromkeys(SERVICES, 0.5),
                   initial=1, maximum=4)

    for _ in range(12):
        sim.schedule(0.0, (("frontend",),))
    sim.advance(2)
    slow = sim.snapshot()["services"]["frontend"]["queued_invocations"]
    sim.scale({**hold_action(), "frontend": 1})
    sim.advance(4)
    fast = sim.snapshot()["services"]["frontend"]["queued_invocations"]
    assert fast <= slow

    for _ in range(10):
        sim.schedule(sim.time, (("cartservice", "redis-cart"),))
    sim.advance(6)
    redis = sim.snapshot()["services"]["redis-cart"]
    assert redis["ready"] == 1
    assert redis["physical"] == 1

    low = make_sim(demand=dict.fromkeys(SERVICES, 0.01), capacity=dict.fromkeys(SERVICES, 1.0))
    low.schedule(0.0, (("frontend",),))
    low.scale({**hold_action(), "frontend": 1})
    low.advance(4)
    assert low.snapshot()["requests"]["completed"] == 1


def test_acceptance_workloads_multiple_intervals_and_reproducibility():
    env_parameters = dict(
        demand_core_seconds=dict.fromkeys(SERVICES, 0.2),
        effective_capacity_cores=dict.fromkeys(SERVICES, 1.0),
        startup_seconds=dict.fromkeys(SERVICES, 1.0),
        drain_seconds=dict.fromkeys(SERVICES, 1.0),
        initial_replicas=dict.fromkeys(SERVICES, 1),
        min_replicas=dict.fromkeys(SERVICES, 1),
        max_replicas={service: 1 if service == "redis-cart" else 3 for service in SERVICES},
        tick_seconds=1.0,
    )
    specs = {service: ServiceSpec(0.1, 2.0) for service in SERVICES}
    env_parameters["specs"] = specs
    reward = {"active_request_seconds": 1, "pod_seconds": 0.01,
              "scale_changes": 1, "cancelled": 10, "terminal_unfinished": 10}

    for model in ("nhpp", "mmpp", "pareto", "onoff"):
        kind = "request" if model == "onoff" else "session"
        events = [{"t": float(t), "source": 1, "size": 1, "kind": kind}
                  for t in (0.0, 30.0, 60.0)]
        env = RequestQueueEnv(
            simulator_parameters=env_parameters,
            arrivals=[],
            trace_id=f"acceptance-{model}",
            horizon_seconds=90,
            reward_weights=reward,
            workload={"events": events, "model": model, "seed": 123, "think_mean_sec": 1.0},
        )
        observations, _ = env.reset(seed=123)
        assert observations.shape[0] == 40
        for index in range(3):
            action = np.ones(10, dtype=np.int64)
            action[index % 10] = 0
            _, reward_value, terminated, truncated, _ = env.step(action)
            assert np.isfinite(reward_value)
            assert not terminated
        assert env.simulator.snapshot()["time"] == 90

    def run_once():
        sim = make_sim(demand=dict.fromkeys(SERVICES, 0.1))
        sim.schedule(0.0, (("frontend",),))
        sim.advance(3)
        return sim.snapshot()

    first = run_once()
    np.testing.assert_equal(first, run_once())


def test_acceptance_throughput():
    sim = make_sim(demand=dict.fromkeys(SERVICES, 0.1), capacity=dict.fromkeys(SERVICES, 2.0))
    for index in range(100):
        sim.schedule(float(index % 10), (("frontend",),))
    started = time.perf_counter()
    sim.advance(300)
    elapsed = time.perf_counter() - started
    steps_per_second = 300.0 / elapsed if elapsed > 0 else float("inf")
    assert steps_per_second > 100


def test_acceptance_sub_tick_completion_has_no_one_second_simple_request_floor():
    sim = make_sim(
        demand=dict.fromkeys(SERVICES, 0.25),
        capacity=dict.fromkeys(SERVICES, 1.0),
        startup=0.0,
        tick=1.0,
    )
    request = sim.schedule(0.0, (("frontend",),))
    sim.advance(1)
    completed_at = sim.requests[request].completed_at
    assert completed_at is not None
    assert 0.24 <= completed_at <= 0.26
