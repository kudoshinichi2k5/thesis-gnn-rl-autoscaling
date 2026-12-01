import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "temporal_observation_test",
    ROOT / "modeling-common" / "twin_observation.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_forecast_contract_uses_registered_decision_horizons():
    assert MODULE.POLICY_FORECAST_HORIZONS_SEC == (30, 60)
