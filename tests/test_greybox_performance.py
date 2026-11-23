import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
sys.path.insert(0, str(ROOT / "research"))

import calibrate_greybox_kaggle as calibration
import calibrate_greybox_v2 as calibration_v2
from calibrate_greybox_kaggle import example, run
from greybox_performance import GreyboxPerformance, SCHEMA, SERVICES
from performance_dynamics import rollout
from ppo_training_interface import allowed_actions, training_eligibility
from test_control_oriented_simulator import simulator, workload
from test_ppo_training_interface import evidence


def model_row(value):
    dimension = 18
    return {
        "feature_mean": [0.0] * dimension, "feature_scale": [1.0] * dimension,
        "coefficients": [math.log1p(value)] + [0.0] * dimension,
        "parameter_covariance": np.zeros((dimension + 1, dimension + 1)).tolist(),
        "observation_noise_std": 0.1, "transform": "log1p",
    }


def artifact():
    models = {"completion_p95_ms": model_row(100)}
    models.update({"cpu_" + s: model_row(0.1) for s in SERVICES})
    base = {"feature_min": [0.0] * 18, "feature_max": [1000.0] * 18,
            "models": models, "scenarios": ["mmpp"], "support_status": "OBSERVATIONAL_ONLY"}
    return {"schema": SCHEMA, "training_population": "D1_TRAIN", "autonomous_training_eligible": False,
            "strata": {
                "frontend:+1": {**base, "ready_vectors": [[1, 1, 1, 1, 1]]},
                "hold": {**base, "ready_vectors": [[2, 1, 1, 1, 1]]},
            }}


def test_real_model_load_and_conditional_rollout(tmp_path):
    path = tmp_path / "model.json"
    path.write_text(json.dumps(artifact()), encoding="utf-8")
    model = GreyboxPerformance.load(path)
    work = workload()
    work.update(source="registered_exogenous_rate_trace", population_id="region-a",
                scenario="mmpp", designed_rate_asof=10.0)
    initial = {"client_p95_ms": {"lower": 99, "point": 100, "upper": 101},
               "client_error_fraction": None, "slo_violation_fraction": None,
               "service_cpu_cores": {s: 0.1 for s in SERVICES}}
    steps = [{"workload": work, "elapsed_sec": 30, "action": [2],
              "action_timing": {"source": "assumed_boundary_acceptance", "exposure": 1.0}},
             {"workload": work, "elapsed_sec": 30, "action": [1]}]
    result = rollout(simulator=simulator(), model=model, steps=steps, initial_performance=initial,
                     evidence=evidence(), controlled_services=("frontend",))
    assert result[1]["performance"]["client_p95_ms"]["point"] == pytest.approx(100)
    assert result[1]["performance"]["slo_violation_fraction"] is None
    assert result[1]["performance"]["client_error_fraction"] is None
    assert result[0]["structural"]["resources_after_action"]["physical_pods_total"] == 12


def test_unknown_stratum_and_saturated_or_cooldown_state():
    item = evidence()
    state = {"replicas": {"frontend": 1}, "physical_total": 17, "physical_budget": 17,
             "workload_support_id": "region-a", "cooldown_remaining_sec": {"frontend": 20}}
    assert allowed_actions(item, ("frontend",), state).tolist() == [[0, 1, 0]]
    assert not training_eligibility(item, ("frontend",), state)["eligible"]
    assert training_eligibility(item, ("frontend",), state, require_current_action=False)["eligible"]
    model = GreyboxPerformance(artifact())
    context = {"elapsed_sec": 30, "state": {"lifecycle": {s: {"ready": 1, "pending": 0} for s in SERVICES}},
               "previous_performance": {"client_p95_ms": {"point": 100},
                                        "service_cpu_cores": {s: 0.1 for s in SERVICES}},
               "workload": {"designed_rate_asof": 10, "scenario": "unknown"}, "action": {},
               "action_exposure": 0.0, "action_timing_source": "no_action"}
    assert not model.support(context)[0]
    with pytest.raises(ValueError, match="unsupported"):
        model.predict(context)
    context["allow_scenario_extrapolation"] = True
    context["state"]["lifecycle"]["frontend"]["ready"] = 2
    assert "DEVELOPMENT_EXTRAPOLATION" in model.support(context)[1]


def test_autonomous_policy_can_hold_during_cooldown():
    class AuthorizedFixture(GreyboxPerformance):
        autonomous_training_eligible = True

        def predict(self, context):
            result = super().predict(context)
            result["client_error_fraction"] = {"lower": 0.0, "point": 0.0, "upper": 0.0}
            return result

    model = AuthorizedFixture(artifact())
    sim = simulator()
    sim.cooldown_duration_sec = 60
    work = workload()
    work.update(source="registered_exogenous_rate_trace", population_id="region-a",
                scenario="mmpp", designed_rate_asof=10.0)
    initial = {"client_p95_ms": {"lower": 99, "point": 100, "upper": 101},
               "client_error_fraction": {"lower": 0.0, "point": 0.0, "upper": 0.0},
               "slo_violation_fraction": None,
               "service_cpu_cores": {s: 0.1 for s in SERVICES}}
    actions = iter(([2], [1]))
    steps = [{"workload": work, "elapsed_sec": 30, "action": None} for _ in range(2)]
    steps[0]["action_timing"] = {"source": "assumed_boundary_acceptance", "exposure": 1.0}
    result = rollout(simulator=sim, model=model, steps=steps, initial_performance=initial,
                     evidence=evidence(), controlled_services=("frontend",), policy=lambda _: next(actions))
    assert result[1]["structural"]["action_result"]["status"] == "HOLD"


def test_development_model_cannot_be_authorized_by_external_flags():
    work = workload()
    work.update(source="registered_exogenous_rate_trace", population_id="region-a",
                scenario="mmpp", designed_rate_asof=10.0)
    initial = {"client_p95_ms": {"lower": 99, "point": 100, "upper": 101},
               "client_error_fraction": {"lower": 0, "point": 0, "upper": 0},
               "slo_violation_fraction": None, "service_cpu_cores": {s: 0.1 for s in SERVICES}}
    with pytest.raises(RuntimeError, match="not authorized"):
        rollout(simulator=simulator(), model=GreyboxPerformance(artifact()),
                steps=[{"workload": work, "elapsed_sec": 30, "action": None}],
                initial_performance=initial, evidence=evidence(), controlled_services=("frontend",),
                policy=lambda _: [2])


def test_real_data_feature_alignment_and_fit_guard(monkeypatch, tmp_path):
    data = ROOT / "research" / "performance_development_v1" / "d1_aligned_30s.jsonl"
    rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines()]
    items = [item for row in rows if row["fit_eligible"] and (item := example(row)) is not None]
    assert items and {i["record"]["split"] for i in items} == {"train"}
    assert len({i["record"]["trace_group"] for i in items}) == 4
    assert any(i["action"] for i in items)
    monkeypatch.delenv("KAGGLE_KERNEL_RUN_TYPE", raising=False)
    with pytest.raises(RuntimeError, match="only on Kaggle"):
        run(data, data.parent / "manifest.json", tmp_path / "out")


def test_kaggle_artifact_wiring_without_fitting(monkeypatch, tmp_path):
    data = ROOT / "research" / "performance_development_v1" / "d1_aligned_30s.jsonl"
    monkeypatch.setenv("KAGGLE_KERNEL_RUN_TYPE", "software-test")
    monkeypatch.setattr(calibration, "fit_strata", lambda rows: artifact())
    monkeypatch.setattr(calibration, "evaluate", lambda rows: ([], [], [], []))
    result = run(data, data.parent / "manifest.json", tmp_path / "out")
    assert result["fit_examples"] == 748
    assert result["autonomous_training_eligible"] is False
    assert GreyboxPerformance.load(tmp_path / "out" / "greybox_parameters.json")
    manifest = json.loads((tmp_path / "out" / "result_manifest.json").read_text())
    assert "greybox_parameters.json" in manifest["files_sha256"]


def test_in_memory_strata_match_serialized_support(monkeypatch):
    data = ROOT / "research" / "performance_development_v1" / "d1_aligned_30s.jsonl"
    rows = (json.loads(line) for line in data.read_text(encoding="utf-8").splitlines())
    item = next(item for row in rows if row["fit_eligible"] and (item := example(row)) is not None)
    monkeypatch.setattr(calibration, "fit_model", lambda rows, target: model_row(100))
    result = calibration.fit_strata([item])
    model = GreyboxPerformance(result)
    assert model.support(calibration.context(item))[0]


def test_heldout_and_recursive_evaluation_wiring_without_fitting(monkeypatch):
    def fake_fit(rows, target):
        model = model_row(100 if target == "completion_p95_ms" else 0.1)
        if target == "error_fraction":
            model["transform"] = "logit"
            model["coefficients"][0] = 0.0
        return model

    monkeypatch.setattr(calibration, "fit_model", fake_fit)
    records = []
    for trace in ("a", "b"):
        for start in (0, 30):
            records.append({
                "previous_completion_p95_available": True, "previous_completion_p95_ms": 100,
                "scheduled_rate_previous_10s": 10, "actions": [], "scenario": "mmpp",
                "execution_id": trace, "trace_group": trace, "start_epoch": start,
                "end_epoch": start + 30,
                "state": {s: {"desired": 1, "ready": 1, "pending": 0, "cpu_cores": 0.1,
                              "next_cpu_cores": 0.1} for s in SERVICES},
                "outcome": {"operation_starts": 100, "http_errors": 0, "transport_errors": 0,
                            "unfinished_starts": 0, "completion_p95_available": True,
                            "completion_p95_ms": 100},
            })
    items = [example(row) for row in records]
    predictions, scores, rollouts, rollout_scores = calibration.evaluate(items)
    assert len(predictions) == 4 and scores[0]["predicted_rows"] == 4
    assert len(rollouts) > 4 and rollout_scores[1]["predicted"] == 2


def test_real_action_feature_parity_and_blind_baseline():
    data = ROOT / "research" / "performance_development_v2" / "d1_aligned_30s_v2.jsonl"
    rows = (json.loads(line) for line in data.read_text(encoding="utf-8").splitlines())
    item = next(item for row in rows if row["fit_eligible"] and (item := example(row)) is not None
                and item["action"])
    context = calibration.context(item)
    assert context["action_timing_source"] == "retrospective_logged_command_epoch"
    assert np.array_equal(GreyboxPerformance(artifact())._context(context)[2], item["x"])
    changed = {**item, "x": item["x"].copy()}
    changed["x"][-1] = 0.123
    assert np.array_equal(calibration_v2.compact(item, False), calibration_v2.compact(changed, False))
    assert not np.array_equal(calibration_v2.compact(item, True), calibration_v2.compact(changed, True))
    del context["action_exposure"]
    assert "explicitly supplied" in GreyboxPerformance(artifact()).support(context)[1]


def test_sparse_action_and_malformed_numerics_fail_closed():
    value = artifact()
    value["strata"]["frontend:+1"]["support_status"] = "SPARSE_UNSUPPORTED"
    model = GreyboxPerformance(value)
    context = {"elapsed_sec": 30, "state": {"lifecycle": {s: {"ready": 1, "pending": 0} for s in SERVICES}},
               "previous_performance": {"client_p95_ms": {"point": 100},
                                        "service_cpu_cores": {s: 0.1 for s in SERVICES}},
               "workload": {"designed_rate_asof": 10, "scenario": "mmpp"},
               "action": {"frontend": 1}, "action_exposure": 0.9,
               "action_timing_source": "retrospective_logged_command_epoch"}
    assert not model.support(context)[0]
    context["allow_sparse_diagnostic"] = True
    assert "SPARSE_DIAGNOSTIC" in model.support(context)[1]
    malformed = model_row(100)
    malformed["feature_mean"] = [0]
    with pytest.raises(ValueError, match="malformed"):
        GreyboxPerformance._predict_one(malformed, np.zeros(18))


def test_v2_comparison_uses_common_rows_and_trace_weights(monkeypatch):
    def fake_fit(rows, target):
        model = model_row(100 if target == "completion_p95_ms" else 0.1)
        if target == "error_fraction":
            model["transform"] = "logit"
            model["coefficients"][0] = 0.0
        return model

    def fake_compact(rows, conditioned):
        n = 7 if conditioned else 6
        return {"feature_mean": [0.0] * n, "feature_scale": [1.0] * n,
                "coefficients": [math.log1p(100)] + [0.0] * n,
                "parameter_covariance": np.zeros((n + 1, n + 1)).tolist(),
                "observation_noise_std": 0.1, "transform": "log1p"}

    monkeypatch.setattr(calibration, "fit_model", fake_fit)
    monkeypatch.setattr(calibration_v2, "fit_compact", fake_compact)
    records = []
    for trace in ("a", "b"):
        row = {"previous_completion_p95_available": True, "previous_completion_p95_ms": 100,
               "scheduled_rate_previous_10s": 10, "actions": [], "scenario": "mmpp",
               "execution_id": trace, "trace_group": trace, "start_epoch": 0, "end_epoch": 30,
               "state": {s: {"desired": 1, "ready": 1, "pending": 0, "cpu_cores": 0.1,
                             "next_cpu_cores": 0.1} for s in SERVICES},
               "outcome": {"operation_starts": 100, "http_errors": 0, "transport_errors": 0,
                           "unfinished_starts": 0, "completion_p95_available": True,
                           "completion_p95_ms": 100}}
        records.append(example(row))
    predictions, scores = calibration_v2.compare(records)
    assert all(row["comparable"] for row in predictions)
    scored = next(row for row in scores if not row["scenario_extrapolation"])
    assert scored["comparable_windows"] == 2
    assert scored["shared_action"]["trace_group_weighted_mae"] == pytest.approx(0.0)
    assert scored["stratified"]["interval_coverage"] == 1
    assert scored["other_targets"]["cpu_frontend"]["windows"] == 2
    assert scored["other_targets"]["error_fraction"]["trace_group_weighted_mae"] == pytest.approx(0.5)
    assert predictions[0]["target_predictions"]["error_fraction"]["actual"] == 0
