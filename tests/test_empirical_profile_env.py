import csv
import io
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
from empirical_profile_env import (  # noqa: E402
    EDGE_FEATURES, NODE_FEATURES, EmpiricalProfileEnv, ProfileStore, UnsupportedProfile, _features, _outcome,
)
from control_oriented_simulator import CONTROLLED_SERVICES, SERVICES, SERVICE_EDGES  # noqa: E402
from test_control_oriented_simulator import simulator  # noqa: E402


def fixture_row(t, *, lifecycle="steady", frontend=1, action_context="steady_after_30s_screen"):
    config = {s: 1 for s in SERVICES}
    config["frontend"] = frontend
    state = {s: {"desired": config[s], "ready": config[s], "pending": 0,
                 "terminating": 0, "physical": config[s]} for s in SERVICES}
    if lifecycle == "startup":
        state["frontend"].update(desired=2, pending=1, physical=2)
    return {
        "execution_id": "synthetic-execution", "trace_group": "synthetic-donor",
        "split": "train", "scenario": "synthetic", "start_epoch": t, "end_epoch": t + 10,
        "replica_vector": config, "state_vector": state,
        "scheduled_rps_asof": 10.0, "lifecycle_kind": lifecycle,
        "action_context": action_context,
        "physical_budget_verified": True, "predictor_telemetry_complete": True,
        "outcome_complete": True,
        "services": {s: {k: (config[s] if k == "replicas" else 1.0)
                         for k in NODE_FEATURES} for s in SERVICES},
        "edges": {f"{a}->{b}": {k: 1.0 for k in EDGE_FEATURES} for a, b in SERVICE_EDGES},
        "client_requests": [{"start_epoch": t, "end_epoch": t + 0.6,
                             "latency_ms": 600.0, "status": 200.0, "error": "", "censored": False},
                            {"start_epoch": t, "end_epoch": t + 0.1,
                             "latency_ms": 100.0, "status": 500.0, "error": "", "censored": False}],
    }


def reward_config():
    return dict(anomaly_score=0, slo_ms=500, reward_sla=1, reward_error=1, reward_pods=1,
                reward_scale=0, reward_reversal=0, reward_blocked=0, max_total_app_pods=17,
                saturation_limit_pct=1, lambda_uncertainty=0, lof_anomaly_threshold=0)


def make_env(rows=None, *, permitted_transitions=(("frontend", 1, 2),), **kwargs):
    if rows is None:
        rows = [fixture_row(i * 10) for i in range(18)]
        rows += [fixture_row(180, lifecycle="startup", action_context="frontend:+1:10"),
                 fixture_row(190, lifecycle="startup", action_context="frontend:+1:20"),
                 fixture_row(200, frontend=2, action_context="frontend:+1:30")]
    return EmpiricalProfileEnv(
        store=ProfileStore(rows, {"autonomous_training_eligible": False}),
        simulator=simulator(), workload=[{"scenario": "synthetic", "scheduled_rps_asof": 10.0}] * 3,
        evaluation_trace_group="synthetic-heldout", rate_tolerance=0,
        reward_config=reward_config(), permitted_transitions=permitted_transitions, **kwargs)


def test_conditional_startup_and_physical_reward():
    env = make_env()
    obs, info = env.reset(seed=1)
    assert obs.shape == (57,) and not info["training_eligible"]
    mask = env.action_masks()
    assert mask[0] and mask[2] and not mask[1]
    obs, reward, terminated, truncated, info = env.step(2)
    assert terminated and not truncated
    assert info["resources"]["physical_pods_total"] == 12
    assert info["resources"]["ready_pods_total"] == 12
    assert info["reward_terms"]["physical_nonready_cost"] == pytest.approx(1)
    assert reward == pytest.approx(-12.54)
    assert info["outcome"]["error_fraction"] == 0.5
    assert info["outcome"]["slo_violation_fraction"] == 0.5
    assert obs[4] == 2 and obs[5] == 0
    assert env.simulator.time_sec == 30


def test_missing_transient_or_physical_support_and_excluded_trace_fail_closed():
    rows = [fixture_row(i * 10) for i in range(18)]
    env = make_env(rows)
    env.reset(seed=2)
    assert not env.action_masks()[2]
    with pytest.raises(ValueError, match="not supported"):
        env.step(2)
    for row in rows:
        row["physical_budget_verified"] = False
    with pytest.raises(UnsupportedProfile):
        make_env(rows).reset()
    rows = [fixture_row(i * 10) for i in range(18)]
    for row in rows:
        row["trace_group"] = "synthetic-heldout"
    with pytest.raises(UnsupportedProfile):
        make_env(rows).reset()


def test_missing_numerics_and_unsupported_workload_are_not_rewarded():
    rows = [fixture_row(i * 10) for i in range(18)]
    rows[0]["edges"][f"{SERVICE_EDGES[-1][0]}->{SERVICE_EDGES[-1][1]}"]["call_rate"] = None
    with pytest.raises(UnsupportedProfile):
        make_env(rows).reset()
    env = make_env()
    env.reset(seed=1)
    env.workload[0] = {"scenario": "unsupported", "scheduled_rps_asof": 10.0}
    with pytest.raises(UnsupportedProfile, match="abort"):
        env.step(0)


def test_unfinished_start_cohort_does_not_produce_reward():
    rows = [fixture_row(i * 10) for i in range(18)]
    for row in rows:
        row["client_requests"][0]["end_epoch"] = row["end_epoch"] + 1
    env = make_env(rows)
    env.reset(seed=0)
    with pytest.raises(UnsupportedProfile, match="incomplete"):
        env.step(0)
    assert env.simulator.time_sec == 0


def test_forecast_contract_uses_simulated_history():
    class Predictor:
        def predict(self, nodes, edges, **kwargs):
            assert nodes.shape == (18, 11, 10)
            assert edges.shape == (18, 15, 3)
            assert kwargs["source_units"] == "sampled"
            assert tuple(kwargs["node_feature_order"]) == NODE_FEATURES
            return {"forecasts": {h: {"operational_rps_in": {s: 2.0 for s in SERVICES},
                                      "cpu_cores": {s: 3.0 for s in SERVICES}} for h in (30, 60)}}

    reactive = make_env()
    predictive = make_env(predictive=True, predictor=Predictor())
    r, _ = reactive.reset(seed=4)
    p, _ = predictive.reset(seed=4)
    np.testing.assert_array_equal(r[:35], p[:35])
    assert not r[35:55].any() and p[35:55].sum() == 50
    p, _, _, _, info = predictive.step(2)
    assert p[4] == 2 and info["donor_trace_group"] == "synthetic-donor"


def test_generated_history_delta_uses_previous_simulated_sample():
    rows = [fixture_row(i * 10) for i in range(18)]
    startup = fixture_row(180, lifecycle="startup", action_context="frontend:+1:10")
    startup["services"]["frontend"]["rps_in"] = 4.0
    startup["services"]["frontend"]["rps_in_delta"] = 99.0
    rows.extend([startup, fixture_row(190, lifecycle="startup", action_context="frontend:+1:20"),
                 fixture_row(200, frontend=2, action_context="frontend:+1:30")])
    env = make_env(rows)
    env.reset(seed=1)
    env.step(2)
    assert env.history[-3]["services"]["frontend"]["rps_in_delta"] == 3.0
    assert startup["services"]["frontend"]["rps_in_delta"] == 99.0


def test_transition_context_expires_only_after_recovery():
    sim = simulator()
    sim.step(workload=None, elapsed_sec=10, action={"frontend": 1})
    context = EmpiricalProfileEnv._context_after((), 2, sim)
    sim.step(workload=None, elapsed_sec=10)
    context = EmpiricalProfileEnv._context_after(context, 0, sim)
    sim.step(workload=None, elapsed_sec=10)
    context = EmpiricalProfileEnv._context_after(context, 0, sim)
    assert context == (("frontend", 1, 30),)
    sim.step(workload=None, elapsed_sec=10)
    assert EmpiricalProfileEnv._context_after(context, 0, sim) == ()


def test_completion_cohort_keeps_long_prior_request_and_observable_errors():
    row = fixture_row(100)
    row["client_completions"] = [
        {"start_epoch": 35, "end_epoch": 102, "latency_ms": 67000,
         "status": 0, "error": "timeout", "censored": False},
        {"start_epoch": 100, "end_epoch": 101, "latency_ms": 1000,
         "status": 200, "error": "", "censored": False},
    ]
    row["completion_cohort_usable"] = True
    result = _outcome([row], 500)
    assert result["client_p95_ms"] == 67000
    assert result["error_fraction"] == 0.5
    assert result["operation_completions"] == 2
    row["client_completions"][0]["end_epoch"] = 110
    with pytest.raises(UnsupportedProfile):
        _outcome([row], 500)


def test_execution_holdout_is_not_labeled_independent_trace():
    rows = [fixture_row(i * 10) for i in range(18)]
    env = EmpiricalProfileEnv(
        store=ProfileStore(rows, {"autonomous_training_eligible": False}), simulator=simulator(),
        workload=[{"scenario": "synthetic", "scheduled_rps_asof": 10.0}] * 3,
        evaluation_execution_id="other-execution", rate_tolerance=0, reward_config=reward_config())
    _, info = env.reset(seed=0)
    assert info["evidence_scope"] == "execution_held_out_dependent"
    env.workload[1] = {"scenario": "synthetic", "scheduled_rps_asof": 20.0}
    assert env.action_masks()[0]
    with pytest.raises(UnsupportedProfile):
        env.step(0)
    assert env.simulator.time_sec == 0


@pytest.mark.parametrize(("execution", "end"), [
    ("294e916740b8975d3498", 1794210350),
    ("8928a94fc5d7b48f95e7", 1794219490),
    ("f44a52f17e188be177d9", 1794236470),
    ("83a33ae482badedbf14d", 1794250020),
])
def test_factual_d1_history_checkpoint_parity_and_inventory_block(execution, end):
    import pandas as pd
    import forecast_data as fd
    from control_oriented_simulator import ControlOrientedSimulator
    from gatgru_inference import GATGRUPredictor
    from gatgru_serving import FrozenGATGRUServing
    from test_control_oriented_simulator import initial_state, specs, startup

    directory = ROOT / "research" / "empirical_profiles_v2"
    if not directory.exists():
        pytest.skip("corrected TRAIN store not built")
    store = ProfileStore.load(directory)
    block = store.factual_history(execution, end)
    assert len(store.v5_inventory) == 743
    assert all(sum(x["physical"] for x in r["state_vector"].values()) == r["physical_total"]
               for r in store.v5_inventory)
    assert all(x["physical"] == len(x["pod_uids"])
               and x["ready"] + x["pending"] + x["terminating"] <= x["physical"]
               for r in store.v5_inventory for x in r["state_vector"].values())
    config = block[-1]["replica_vector"]
    state = initial_state()
    for service in SERVICES:
        state[service]["desired"] = state[service]["ready"] = config[service]
    structural = ControlOrientedSimulator(service_specs=specs(), startup_support=startup(), initial_state=state)
    checkpoint = ROOT / "artifacts" / "gatgru" / "d1_finetuned_candidate" / "final_gatgru_finetuned.pt"
    predictor = GATGRUPredictor(checkpoint, SERVICE_EDGES, device="cpu")
    serving = FrozenGATGRUServing(predictor, expected_checkpoint_sha256=
                                 "7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c")
    env = EmpiricalProfileEnv(store=store, simulator=structural,
                              workload=[{"scenario": block[-1]["scenario"],
                                         "scheduled_rps_asof": block[-1]["scheduled_rps_asof"]}] * 3,
                              evaluation_execution_id=execution, rate_tolerance=0,
                              reward_config=reward_config(), predictive=True, predictor=serving)
    obs, info = env.reset(options={"factual_execution_id": execution, "factual_end_epoch": end})
    assert obs.shape == (57,) and np.isfinite(obs).all() and obs[-1] == 0
    assert not info["physical_inventory_known"]
    assert info["predictor_missingness"]["redis_server_spans"] == "structurally_unobserved"
    with pytest.raises(UnsupportedProfile, match="physical inventory"):
        env.step(0)
    assert not env.action_masks().any()

    archive_path = ROOT / "research" / "kaggle_packages" / "d1_train_only_v3.zip"
    with zipfile.ZipFile(archive_path) as z:
        prefix = next(n[:-9] for n in z.namelist() if n.endswith(f"/{execution}/meta.json"))
        meta = json.loads(z.read(prefix + "meta.json"))
        report = json.loads(z.read(prefix + "collect_report.json"))
        def table(name):
            return pd.read_csv(io.BytesIO(z.read(prefix + name)))
        run = {"key": "parity", "scenario": meta["scenario"], "meta": meta,
               "node": table("node_metrics.csv"), "svc": table("service_metrics.csv"),
               "edge": table("edge_metrics.csv"), "locust": pd.DataFrame(), "report": report}
    fd.prepare_runs([run])
    nodes, edges, _, _ = fd.build_run_arrays(run, fd.STATIC_EDGES, correct_coverage=False)
    base = meta["start"] - meta["start"] % 10 + fd.WARMUP_DROP * 10
    first = (block[0]["start_epoch"] - base) // 10
    expected_nodes = nodes[first:first + 18, :, [fd.NF.index(x) for x in NODE_FEATURES]]
    expected_edges = edges[first:first + 18, :, [fd.EF.index(x) for x in EDGE_FEATURES]]
    actual_nodes, actual_edges = zip(*[_features(row) for row in block])
    np.testing.assert_allclose(actual_nodes, expected_nodes, atol=1e-6)
    np.testing.assert_allclose(actual_edges, expected_edges, atol=1e-6)
    expected = predictor.predict(np.asarray(actual_nodes)[None], np.asarray(actual_edges)[None])
    for h, lead in enumerate((2, 5)):
        for i, service in enumerate(CONTROLLED_SERVICES):
            node = SERVICES.index(service)
            factor = 0.12527599 if service == "frontend" else 0.1
            np.testing.assert_allclose(obs[35 + h * 10 + i * 2],
                                       max(0, expected[0, lead, node, 0]) / factor, rtol=1e-5)
            np.testing.assert_allclose(obs[36 + h * 10 + i * 2],
                                       max(0, expected[0, lead, node, 1]), rtol=1e-5)


def test_real_store_fails_closed_and_manifest_hash_is_verified(tmp_path):
    real = ROOT / "research" / "empirical_profiles_v1"
    if not real.exists():
        pytest.skip("descriptive D1 store not generated")
    store = ProfileStore.load(real)
    assert len(store.rows) == store.manifest["profiles"]
    assert not any(row["predictor_telemetry_complete"] for row in store.rows)
    assert not any(row["physical_budget_verified"] for row in store.rows)
    (tmp_path / "manifest.json").write_text(json.dumps({"profiles_sha256": "bad"}))
    (tmp_path / "profiles.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        ProfileStore.load(tmp_path)


def test_real_d1_profile_has_exact_start_cohort_and_no_future_completion():
    real = ROOT / "research" / "empirical_profiles_v1" / "profiles.jsonl"
    archive_path = ROOT / "research" / "kaggle_packages" / "d1_train_only_v3.zip"
    if not real.exists() or not archive_path.exists():
        pytest.skip("authorized TRAIN profile source not available")
    with real.open(encoding="utf-8") as file:
        rows = [json.loads(next(file)) for _ in range(10)]
    execution = rows[0]["execution_id"]
    with zipfile.ZipFile(archive_path) as archive:
        name = next(n for n in archive.namelist()
                    if n.endswith(f"/{execution}/client_requests.csv"))
        raw = list(csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8-sig", newline="")))
        node_name = name.replace("client_requests.csv", "node_metrics.csv")
        nodes = list(csv.DictReader(io.TextIOWrapper(archive.open(node_name), encoding="utf-8-sig", newline="")))
    nodes = {(int(float(n["timestamp"])), n["service"]): n for n in nodes}
    for row in rows:
        assert row["execution_id"] == execution
        starts = [float(r["t_start"]) for r in raw
                  if math.floor(float(r["t_start"]) / 10) * 10 == row["start_epoch"]]
        assert sorted(starts) == sorted(r["start_epoch"] for r in row["client_requests"])
        assert row["services"]["frontend"]["cpu_cores"] == float(
            nodes[(row["start_epoch"], "frontend")]["cpu_cores"])
        if row["outcome_complete"]:
            assert all(r["end_epoch"] <= row["end_epoch"] for r in row["client_requests"])
