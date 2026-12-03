import sys
import csv
import io
import json
import zipfile
from pathlib import Path

import pytest
import numpy as np
from gymnasium.utils.env_checker import check_env

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeling-common"))
from boutique_request_paths import operation_stages
from control_oriented_simulator import SERVICES, ServiceSpec
from request_queue_simulator import CONTROLLED, RequestQueueSimulator
from request_queue_gym import CHECKPOINT_SHA256, RequestQueueEnv
from session_workload import SessionWorkload
from request_queue_baselines import CpuBaseline


def system(*, demand=1.0, startup=2.0, drain=2.0):
    return RequestQueueSimulator(
        specs={s: ServiceSpec(0.1, 1.0) for s in SERVICES},
        demand_core_seconds=dict.fromkeys(SERVICES, demand),
        effective_capacity_cores=dict.fromkeys(SERVICES, 1.0),
        startup_seconds=dict.fromkeys(SERVICES, startup),
        drain_seconds=dict.fromkeys(SERVICES, drain),
        initial_replicas=dict.fromkeys(SERVICES, 1),
        min_replicas=dict.fromkeys(SERVICES, 1),
        max_replicas={s: 1 if s == "redis-cart" else 3 for s in SERVICES},
    )


def action(**updates):
    return {s: updates.get(s, 0) for s in CONTROLLED}


def test_real_operation_paths_keep_redirects_and_conditional_checkout():
    home = operation_stages("browse", cart_items=0)
    assert home[:5] == (("frontend",), ("currencyservice",), ("productcatalogservice",),
                        ("cartservice",), ("redis-cart",))
    assert home.count(("currencyservice",)) == 10
    add = operation_stages("add", cart_items=1)
    assert add[:5] == (("frontend",), ("productcatalogservice",), ("cartservice",),
                       ("redis-cart",), ("redis-cart",))
    assert add.count(("frontend",)) == 2
    order = operation_stages("checkout", cart_items=1)
    assert order.index(("paymentservice",)) < order.index(("emailservice",))
    assert order.count(("redis-cart",)) == 2
    with pytest.raises(ValueError, match="substitutes add"):
        operation_stages("checkout", cart_items=0)


def test_simultaneous_scaling_changes_capacity_only_after_readiness():
    sim = system()
    assert sim.scale(action(frontend=1, cartservice=1)) == {"frontend": 1, "cartservice": 1}
    for _ in range(3):
        sim.schedule(0, (("frontend",),))
    sim.advance(1)
    assert sim.snapshot()["requests"]["completed"] == 1
    assert sim.snapshot()["services"]["frontend"]["ready"] == 1
    sim.advance(1)
    assert sim.snapshot()["services"]["frontend"]["ready"] == 2
    sim.advance(1)
    assert sim.snapshot()["requests"]["completed"] == 3
    assert sim.snapshot()["allocated_pod_seconds"] == 39
    assert sim.scale(action(frontend=-1, cartservice=-1)) == {"frontend": -1, "cartservice": -1}
    assert sim.snapshot()["services"]["frontend"]["terminating"] == 1
    sim.advance(2)
    assert sim.snapshot()["services"]["frontend"]["physical"] == 1
    assert sim.scale(action(frontend=-1)) == {}


def test_parallel_join_waits_for_downstream_and_conserves_cpu():
    sim = system()
    request = sim.schedule(0, (("frontend",), ("cartservice", "paymentservice"), ("emailservice",)))
    sim.advance(1)
    assert sim.requests[request].status == "active"
    assert sim.requests[request].group_index >= 1
    sim.advance(1)
    sim.advance(1)
    state = sim.snapshot()
    assert sim.requests[request].completed_at is not None
    assert state["requests"]["completed"] == 1
    assert sum(state["invocations_completed"].values()) == 4
    assert sum(row["cpu_core_seconds"] for row in state["services"].values()) == 4


def test_one_replica_uses_full_capacity_for_multiple_queued_invocations():
    sim = system(demand=0.1)
    for _ in range(10):
        sim.schedule(0, (("frontend",),))
    sim.advance(1)
    state = sim.snapshot()
    assert state["requests"]["completed"] == 10
    assert state["services"]["frontend"]["cpu_core_seconds"] == pytest.approx(1.0)


def test_drain_cancellation_is_explicit_and_never_completes_request():
    sim = system(demand=10, startup=0, drain=1)
    sim.scale(action(frontend=1))
    for _ in range(2):
        sim.schedule(0, (("frontend",), ("cartservice",)))
    sim.advance(1)
    sim.scale(action(frontend=-1))
    sim.advance(1)
    state = sim.snapshot()
    assert state["requests"]["cancelled"] == 1
    assert state["requests"]["active"] == 1
    assert state["requests"]["completed"] == 0
    assert state["services"]["frontend"]["physical"] == 1
    assert sum(state["requests"].values()) == 2
    assert state["invocations_enqueued"]["cartservice"] == 0
    for service, row in state["services"].items():
        assert state["invocations_enqueued"][service] == (
            state["invocations_completed"][service] + state["invocations_cancelled"][service]
            + row["queued_invocations"] + row["active_invocations"])


def test_no_hidden_default_demand_and_cannot_scale_redis():
    sim = system()
    with pytest.raises(ValueError):
        sim.scale({**action(), "redis-cart": 1})
    with pytest.raises(ValueError):
        sim.schedule(0, (("unknown",),))
    with pytest.raises(ValueError):
        RequestQueueSimulator(
            specs={s: ServiceSpec(0.1, 1) for s in SERVICES}, demand_core_seconds={},
            effective_capacity_cores={},
            startup_seconds={}, drain_seconds={}, initial_replicas={}, min_replicas={}, max_replicas={})


def env(*, reference=None, horizon=30):
    sim = system()
    parameters = dict(specs=sim.specs, demand_core_seconds=sim.demand, startup_seconds=sim.startup,
                      effective_capacity_cores=sim.capacity, drain_seconds=sim.drain,
                      initial_replicas=dict.fromkeys(SERVICES, 1),
                      min_replicas=sim.minimum, max_replicas=sim.maximum)
    return RequestQueueEnv(
        simulator_parameters=parameters, arrivals=[(0.0, operation_stages("browse", cart_items=0))],
        trace_id="fixture", horizon_seconds=horizon,
        reward_weights={"active_request_seconds": 1, "pod_seconds": 0.1, "scale_changes": 1,
                        "cancelled": 10, "terminal_unfinished": 10},
        reference_forecasts=reference,
    )


def test_gym_api_joint_actions_and_reference_is_observation_only():
    reference = {"checkpoint_sha256": CHECKPOINT_SHA256, "trace_id": "fixture",
                 "service_order": list(CONTROLLED), "horizons_sec": [30, 60],
                 "target_order": ["sampled_rps_in", "cpu_cores"],
                 "rows": {t: {"history_end_sec": t, "values": np.ones((10, 2, 2))}
                          for t in (0, 30)}}
    reactive, predictive = env(), env(reference=reference)
    check_env(env(horizon=60), skip_render_check=True)
    current, _ = reactive.reset(seed=7)
    with_reference, _ = predictive.reset(seed=7)
    np.testing.assert_array_equal(current, with_reference[:40])
    actions = np.ones(10, dtype=np.int64)
    actions[0] = actions[1] = 2
    r_obs, r_reward, terminated, truncated, info = reactive.step(actions)
    p_obs, p_reward, _, _, p_info = predictive.step(actions)
    assert not terminated and truncated and len(info["applied"]) == 2
    assert r_reward == p_reward
    np.testing.assert_array_equal(r_obs, p_obs[:40])
    assert info == p_info
    with pytest.raises(RuntimeError, match="reset"):
        reactive.step(actions)


def test_reference_rejects_future_history_and_other_trace():
    row = {"history_end_sec": 1, "values": np.ones((10, 2, 2))}
    reference = {"checkpoint_sha256": CHECKPOINT_SHA256, "trace_id": "fixture",
                 "service_order": list(CONTROLLED), "horizons_sec": [30, 60],
                 "target_order": ["sampled_rps_in", "cpu_cores"],
                 "rows": {0: row, 30: {"history_end_sec": 30, "values": np.ones((10, 2, 2))}}}
    with pytest.raises(ValueError, match="as-of"):
        env(reference=reference)
    reference["trace_id"] = "different"
    with pytest.raises(ValueError, match="provenance"):
        env(reference=reference)


def test_session_waits_for_response_before_next_operation():
    sim = system()
    workload = SessionWorkload(
        simulator=sim, events=[{"t": 0.0, "source": 1, "size": 1, "kind": "session"}],
        model="pareto", seed=4, think_mean_sec=0.1)
    for _ in range(10):
        workload.before_tick()
        sim.advance(1)
        workload.after_tick()
    assert workload.counts["operations_started"] == 1
    assert workload.counts["operations_completed"] >= 0
    assert sim.requests[0].status in ("active", "completed")
    for _ in range(100):
        workload.before_tick()
        sim.advance(1)
        workload.after_tick()
    assert workload.counts["operations_started"] == 4
    assert workload.counts["operations_completed"] == 4
    assert workload.counts["sessions_completed"] == 1


def test_real_v5_arrivals_run_through_joint_action_environment():
    archive = Path(__file__).resolve().parents[1] / "dataset" / "continuous-intervention-v1" / "frontend-pilot-20261120-r3.zip"
    with zipfile.ZipFile(archive) as source:
        path = next(x for x in source.namelist() if x.endswith("arm-01-hold-1/arrival_trace.csv"))
        raw = list(csv.DictReader(io.StringIO(source.read(path).decode())))
        report = json.loads(source.read(path.replace("arrival_trace.csv", "driver_report.json")))
    events = [{"t": float(r["t"]), "source": int(r["source"]), "size": int(r["size"]),
               "kind": r["kind"]} for r in raw if float(r["t"]) < 30]
    base = env()
    simulator = RequestQueueEnv(
        simulator_parameters=base.parameters, arrivals=[], trace_id="v5-development-trace",
        horizon_seconds=30, reward_weights=base.reward_weights,
        workload={"events": events, "model": "mmpp", "seed": report["seed"], "think_mean_sec": 2.0})
    simulator.reset(seed=5)
    _, reward, terminated, truncated, info = simulator.step(np.ones(10, dtype=np.int64))
    assert not terminated and truncated and np.isfinite(reward)
    assert simulator.workload.counts["scheduled_arrivals"] == len(events)
    assert simulator.workload.counts["arrivals_started"] > 0
    assert info["costs"]["terminal_unfinished"] >= 0


def test_frozen_predictor_runs_on_real_factual_histories_for_all_services():
    from control_oriented_simulator import SERVICE_EDGES
    from empirical_profile_env import ProfileStore
    from gatgru_inference import GATGRUPredictor
    from gatgru_serving import FrozenGATGRUServing
    from reference_forecasts import reference_forecasts

    root = Path(__file__).resolve().parents[1]
    store = ProfileStore.load(root / "research" / "empirical_profiles_v2")
    execution, origin = "294e916740b8975d3498", 1794210350
    trace = store.factual_history(execution, origin)[-1]["trace_group"]
    predictor = GATGRUPredictor(
        root / "artifacts" / "gatgru" / "d1_finetuned_candidate" / "final_gatgru_finetuned.pt",
        SERVICE_EDGES, device="cpu")
    serving = FrozenGATGRUServing(predictor, expected_checkpoint_sha256=CHECKPOINT_SHA256)
    forecast = reference_forecasts(store=store, serving=serving, execution_id=execution,
                                   episode_origin_epoch=origin, horizon_seconds=30, trace_id=trace)
    assert forecast["service_order"] == list(CONTROLLED)
    assert np.asarray(forecast["rows"][0]["values"]).shape == (10, 2, 2)
    assert np.isfinite(np.asarray(forecast["rows"][30]["values"])).all()
    base = env()
    predictive = RequestQueueEnv(
        simulator_parameters=base.parameters, arrivals=[], trace_id=trace, horizon_seconds=30,
        reward_weights=base.reward_weights, reference_forecasts=forecast)
    observation, _ = predictive.reset(seed=1)
    assert observation.shape == (80,) and np.isfinite(observation).all()
    observation, reward, _, truncated, _ = predictive.step(np.ones(10, dtype=np.int64))
    assert truncated and np.isfinite(observation).all() and np.isfinite(reward)
    with pytest.raises(ValueError, match="training trace"):
        reference_forecasts(store=store, serving=serving, execution_id=execution,
                            episode_origin_epoch=origin, horizon_seconds=30, trace_id="wrong")


def test_baselines_joint_actions_and_hpa_downscale_stabilization():
    kwargs = dict(requests=dict.fromkeys(CONTROLLED, 0.1), minimum=dict.fromkeys(CONTROLLED, 1),
                  maximum=dict.fromkeys(CONTROLLED, 3), target=0.7)
    obs = np.tile([0.2, 1, 1, 1], 10)
    assert np.all(CpuBaseline(variant="reactive", **kwargs).action(obs) == 2)
    assert np.all(CpuBaseline(variant="static", **kwargs).action(obs) == 1)
    forecast = np.zeros((10, 2, 2))
    forecast[:, 1, 1] = 0.2
    assert np.all(CpuBaseline(variant="predictive", **kwargs).action(
        np.concatenate((np.tile([0.01, 1, 1, 1], 10), forecast.reshape(-1)))) == 2)
    hpa = CpuBaseline(variant="hpa", stabilization_sec=60, **kwargs)
    hpa.action(obs)
    low = np.tile([0.01, 2, 2, 2], 10)
    assert np.all(hpa.action(low) == 1)
    hpa.action(low)
    assert np.all(hpa.action(low) == 0)
