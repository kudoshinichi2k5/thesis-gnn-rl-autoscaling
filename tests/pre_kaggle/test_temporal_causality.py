import importlib.util
import json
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

    notebook = json.loads(
        (ROOT / "notebooks" / "rl" / "train_ppo_kaggle.ipynb").read_text(
            encoding="utf-8"
        )
    )
    source = "\n".join(
        "".join(cell.get("source", []))
        for cell in notebook["cells"]
        if cell.get("cell_type") == "code"
    )
    assert "PREDICTOR.predict_twin(" in source
    assert "self.twin.history" in source
    assert "forecast[h, ids]" in source
    assert "for h in (2,5)" in source
    assert "self.ep['rates']" not in source[source.index("    def _forecast(self):"):source.index("    def _obs(self,state):")]
