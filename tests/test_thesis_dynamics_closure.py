import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modeling-common"))
sys.path.insert(0, str(ROOT / "research"))

from build_thesis_dynamics_dataset import request_cohort, sampled_pod_seconds, v5_data, write_train_gated_d1
from performance_dynamics import rollout, validate_prediction
from evaluate_thesis_twin import compare_reward_intervals, score_predictions
from paired_trace_calibration import calibrate, validate_pairs
from ppo_training_interface import project_restricted_action
from test_control_oriented_simulator import simulator, workload
from test_ppo_training_interface import evidence


def prediction(p95=400, error=0.1, slo=0.2):
    return {
        "client_p95_ms": {"lower": p95, "point": p95, "upper": p95},
        "client_error_fraction": {"lower": error, "point": error, "upper": error},
        "slo_violation_fraction": {"lower": slo, "point": slo, "upper": slo},
        "service_cpu_cores": {"frontend": 0.1},
    }


def test_actual_v5_clock_alignment_and_long_error():
    rows, summary = v5_data(
        ROOT / "dataset" / "continuous-intervention-v1" / "frontend-pilot-20261120-r3.zip"
    )
    down = summary["DOWN_2_TO_1"]
    assert len(rows) == 56
    assert down["actual_action_10s"]["operation_starts"] == 95
    assert down["actual_action_10s"]["http_errors"] == 1
    assert down["actual_action_10s"]["transport_errors"] == 5
    assert down["planned_10s"]["operation_starts"] == 112
    errors = down["actual_action_10s_failures"]
    assert len(errors) == 6
    assert max(row["latency_ms"] for row in errors) == pytest.approx(67258.83310090285)
    assert all(0.33 < row["start_delta_sec"] < 0.95 for row in errors)
    assert all(not row["fit_eligible"] for row in rows)


def test_start_cohort_includes_late_failures_and_censor_bounds():
    rows = [
        {"request_id": "1", "start": 2, "end": 70, "status": 0,
         "latency_ms": 68000, "error": "ConnectionError", "censored_at": None},
        {"request_id": "2", "start": 3, "end": None, "status": None,
         "latency_ms": None, "error": "right_censored", "censored_at": 3.1},
    ]
    result = request_cohort(rows, 0, 10, 500)
    assert result["operation_starts"] == 2
    assert result["transport_errors"] == 1
    assert result["slo_lower"] == 0.5
    assert result["slo_upper"] == 1


def test_resource_integration_does_not_bridge_unobserved_gaps():
    samples = [(0, {"physical_total": 14}), (3, {"physical_total": 15}),
               (30, {"physical_total": 14})]
    result = sampled_pod_seconds(samples, 0, 30)
    assert result["covered_sec"] == 3
    assert result["left_step_pod_seconds"] == 42


def test_historical_validation_and_control_are_not_training(tmp_path):
    source = tmp_path / "input.csv"
    source.write_text(
        "execution_id,source_split,source_role,fit_population\n"
        "a,train,study,True\nb,validation,study,True\nc,control,drift_control,False\n"
    )
    out = tmp_path / "output.csv"
    write_train_gated_d1(source, out)
    with out.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["fit_population"] for row in rows] == ["True", "False", "False"]
    assert rows[1]["legacy_fit_population"] == "True"


class FixtureModel:
    def support(self, context):
        return (context["workload"]["population_id"] == "region-a", "out of support")

    def predict(self, context):
        assert "structural_transition" in context
        return prediction(p95=context["previous_performance"]["client_p95_ms"]["point"] + 1)


def inputs():
    w = workload()
    w.update(source="registered_exogenous_rate_trace", population_id="region-a")
    return {"workload": w, "elapsed_sec": 10, "action": [2],
            "action_timing": {"source": "assumed_boundary_acceptance", "exposure": 1.0}}


def test_conditional_rollout_uses_predictions_not_future_observations_and_copies_simulator():
    sim = simulator()
    first = inputs()
    second = inputs()
    second["action"] = [1]
    del second["action_timing"]
    result = rollout(simulator=sim, model=FixtureModel(), steps=[first, second],
                     initial_performance=prediction(), evidence=evidence(),
                     controlled_services=("frontend",))
    assert result[1]["performance"]["client_p95_ms"]["point"] == 402
    assert result[0]["structural"]["resources_after_action"]["physical_pods_total"] == 12
    assert sim.state["frontend"].desired == 1


def test_rollout_fails_closed_on_missing_model_bad_support_or_future_telemetry():
    sim = simulator()
    args = dict(simulator=sim, steps=[inputs()], initial_performance=prediction(),
                evidence=evidence(), controlled_services=("frontend",))
    with pytest.raises(RuntimeError, match="no calibrated"):
        rollout(model=None, **args)
    bad = inputs()
    bad["workload"]["population_id"] = "other"
    with pytest.raises(ValueError, match="without identified evidence"):
        rollout(model=FixtureModel(), **{**args, "steps": [bad]})
    bad = inputs()
    bad["measured_future_p95"] = 1
    with pytest.raises(ValueError, match="requires only"):
        rollout(model=FixtureModel(), **{**args, "steps": [bad]})
    with pytest.raises(RuntimeError, match="independent action/reward"):
        item = evidence()
        item["common"]["counterfactual_reward_identified"] = False
        autonomous = inputs()
        autonomous["action"] = None
        rollout(model=FixtureModel(), **{**args, "steps": [autonomous], "evidence": item},
                policy=lambda _: [2])


def test_prediction_rejects_nonfinite_or_inconsistent_intervals():
    value = prediction()
    value["client_error_fraction"]["upper"] = float("nan")
    with pytest.raises(ValueError, match="finite"):
        validate_prediction(value)
    value = prediction()
    value["slo_violation_fraction"]["upper"] = 1.1
    with pytest.raises(ValueError, match="fraction"):
        validate_prediction(value)


def test_restricted_multi_service_rejects_joint_scaling():
    item = evidence()
    item["services"]["currencyservice"] = json.loads(json.dumps(item["services"]["frontend"]))
    state = {"replicas": {"frontend": 1, "currencyservice": 1},
             "physical_total": 11, "physical_budget": 17,
             "workload_support_id": "region-a"}
    with pytest.raises(ValueError, match="only one"):
        project_restricted_action([2, 2], item, ("frontend", "currencyservice"), state)


def test_fidelity_scoring_keeps_trace_groups_and_rollout_modes_separate():
    actual = {"client_p95_ms": 400, "client_error_fraction": 0.1, "slo_violation_fraction": 0.2,
              "cpu_cores": {"frontend": 0.5}}
    pred = {"client_p95_ms": 350, "client_error_fraction": 0.2, "slo_violation_fraction": 0.3,
            "cpu_cores": {"frontend": 0.3}}
    row = {"split": "development_diagnostic", "mode": "one_step", "trace_group": "a",
           "execution_id": "one", "model": "fixture", "step": 1, "supported": True,
           "actual": actual, "predicted": pred}
    result = score_predictions([row, {**row, "trace_group": "b", "execution_id": "two",
                                      "mode": "conditional_rollout"}])
    assert len(result["trace_group_scores"]) == 2
    assert result["trace_group_scores"][0]["cpu_mae"]["frontend"]["cores"] == pytest.approx(0.2)
    with pytest.raises(ValueError, match="CPU services differ"):
        score_predictions([{**row, "predicted": {**pred, "cpu_cores": {"cartservice": 0.3}}}])
    with pytest.raises(ValueError, match="duplicate"):
        score_predictions([row, row])
    with pytest.raises(ValueError, match="unapproved split"):
        score_predictions([{**row, "split": "sealed_TEST"}])
    assert compare_reward_intervals({"lower": -3, "upper": -2},
                                    {"lower": -2.5, "upper": -1})["decision"] == "OVERLAPPING_UNCERTAINTY"
    assert compare_reward_intervals({"lower": -3, "upper": -2},
                                    {"lower": -1, "upper": 0})["decision"] == "ACTION_ROBUSTLY_BETTER"


def test_paired_calibration_rejects_split_leakage_and_cannot_fit_locally(monkeypatch):
    pair = {
        "pair_id": "p1", "split": "calibration", "trace_group": "a" * 64,
        "workload_support_id": "region", "baseline_vector_sha256": "b" * 64,
        "action": {"service": "frontend", "from": 2, "to": 1},
        "cohort": "client_operation_start", "window_sec": 10,
        "registered_alignment_tolerance_sec": 2, "actual_action_alignment_difference_sec": 1,
        "hold": {"trace_group": "a" * 64, "baseline_vector_sha256": "b" * 64,
                 "execution_id": "hold", "client_p95_ms": 200,
                 "client_error_fraction": 0, "slo_violation_fraction": 0,
                 "operation_starts": 100, "error_operations": 0, "slo_violations": 0, "censored": 0,
                 "source_artifact_sha256": "c" * 64},
        "intervention": {"trace_group": "a" * 64, "baseline_vector_sha256": "b" * 64,
                         "execution_id": "down", "client_p95_ms": 210,
                         "client_error_fraction": 0.1, "slo_violation_fraction": 0.02,
                         "operation_starts": 100, "error_operations": 10, "slo_violations": 2, "censored": 0,
                         "source_artifact_sha256": "d" * 64},
    }
    validate_pairs([pair])
    validate_pairs([pair, {**pair, "pair_id": "p1-30", "window_sec": 30}])
    with pytest.raises(ValueError, match="crosses"):
        validate_pairs([pair, {**pair, "pair_id": "p2", "split": "independent_validation",
                               "hold": {**pair["hold"], "execution_id": "hold2"},
                               "intervention": {**pair["intervention"], "execution_id": "down2"}}])
    with pytest.raises(ValueError, match="only prespecified"):
        validate_pairs([{**pair, "split": "pilot_development_diagnostic"}])
    with pytest.raises(ValueError, match="fractions differ"):
        validate_pairs([{**pair, "intervention": {**pair["intervention"], "error_operations": 0}}])
    with pytest.raises(ValueError, match="reused"):
        validate_pairs([pair, {**pair, "pair_id": "p2"}])
    monkeypatch.delenv("KAGGLE_KERNEL_RUN_TYPE", raising=False)
    with pytest.raises(RuntimeError, match="only in Kaggle"):
        calibrate([pair])
