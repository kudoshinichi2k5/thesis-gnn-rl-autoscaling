import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "research/ppo105d_next"))
from readiness_gate import validate_lifecycle, validate_scale_action

ROOT = Path(__file__).parents[1]


def test_105d_packet_is_fail_closed_and_split_safe():
    inv = json.loads((ROOT / "artifacts/ppo105d_next/contract_inventory.json").read_text())
    audit = json.loads((ROOT / "artifacts/ppo105d_next/feature_identifiability.json").read_text())
    assert inv["sealed_test_accessed"] is False
    assert inv["training_performed"] is False
    assert inv["primary_contract"]["ppo_observation_dim"] == 105
    assert inv["branch_compatibility"]["predictive_89d"]["not_105d"] is True
    assert audit["decision"] == "NO_GO_FOR_105D_CERTIFICATION"
    assert audit["support_counts"]["train_attributed_edge_rows"] == 0
    assert audit["support_counts"]["valid_attributed_edge_rows"] == 0
    assert any(x["status"] == "incomparable_domain" for x in audit["features"])


def test_readiness_lower_bound_is_not_a_fitted_delay():
    validate_lifecycle(action_time_sec=100.0, container_start_sec=101.0,
                       ready_sec=161.0)
    validate_lifecycle(action_time_sec=100.0, container_start_sec=101.0,
                       ready_sec=None)
    try:
        validate_lifecycle(action_time_sec=100.0, container_start_sec=101.0,
                           ready_sec=160.999)
    except ValueError as exc:
        assert "probe floor" in str(exc)
    else:
        raise AssertionError("pre-floor Ready was accepted")
