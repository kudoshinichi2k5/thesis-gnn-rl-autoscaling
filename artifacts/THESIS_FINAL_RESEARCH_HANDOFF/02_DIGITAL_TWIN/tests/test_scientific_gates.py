import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def notebook_code():
    notebook = json.loads(
        (ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb").read_text(
            encoding="utf-8"
        )
    )
    return "\n".join(
        "".join(cell.get("source", []))
        for cell in notebook["cells"]
        if cell.get("cell_type") == "code"
    )


def test_official_ppo_authorization_stays_fail_closed():
    source = notebook_code()

    assert "OWNER_AUTHORIZED_OVERNIGHT_TRAINING = False" in source
    assert "TWIN_APPROVED=False" in source
    assert "V11_TRAINING_AUTHORIZED=False" in source
    assert "PPO_TRAINING_EXECUTED=False" in source
    assert "V11_PPO_MODE!='audit':" in source


def test_scientific_gate_families_are_not_silently_removed():
    source = notebook_code()

    for gate in (
        "conditional_rollout_skill",
        "conditional_rollout_slo_calibration",
        "autonomous_finite",
        "replica_action_sensitivity",
        "randomized_intervention_evidence",
    ):
        assert gate in source
