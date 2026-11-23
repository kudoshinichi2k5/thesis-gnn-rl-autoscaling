import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modeling-common"))
from twin_reward import compute_twin_reward


def calculate(**overrides):
    values = {
        "frontend_p95_ms": [200.0],
        "frontend_error_rate": [0.0],
        "ready_replicas": [10.0],
        "action_result": {"changes": 0, "reversals": 0, "blocked": 0},
        "anomaly_score": 0.0,
        "slo_ms": 300.0,
        "reward_sla": 5.0,
        "reward_error": 2.0,
        "reward_pods": 0.02,
        "reward_scale": 0.1,
        "reward_reversal": 0.25,
        "reward_blocked": 0.05,
        "total_replicas": 10,
        "max_total_app_pods": 17,
        "saturation_limit_pct": 0.8,
        "lambda_uncertainty": 5.0,
        "lof_anomaly_threshold": -1.5,
    }
    values.update(overrides)
    return compute_twin_reward(**values)


def test_slo_error_and_replica_costs_reduce_reward():
    baseline, _ = calculate()
    high_latency, _ = calculate(frontend_p95_ms=[600.0])
    error, _ = calculate(frontend_error_rate=[0.1])
    more_replicas, _ = calculate(ready_replicas=[11.0])

    assert high_latency < baseline
    assert error < baseline
    assert abs((more_replicas - baseline) + 0.02) < 1e-12


def test_action_saturation_and_ood_penalties_are_reported():
    action_result = {"changes": 1, "reversals": 1, "blocked": 1}
    action_reward, _ = calculate(action_result=action_result)
    _, terms = calculate(total_replicas=100, anomaly_score=-2.0)

    assert action_reward < calculate()[0]
    assert terms["thrashing_penalty"] == 5.0
    assert terms["epistemic_penalty"] == 2.5


def test_reward_rejects_misaligned_or_nonfinite_observations():
    try:
        calculate(frontend_p95_ms=[200.0, 300.0])
    except ValueError as exc:
        assert "aligned" in str(exc)
    else:
        raise AssertionError("misaligned reward samples were accepted")

    try:
        calculate(frontend_p95_ms=[float("nan")])
    except ValueError as exc:
        assert "finite" in str(exc)
    else:
        raise AssertionError("nonfinite reward sample was accepted")
