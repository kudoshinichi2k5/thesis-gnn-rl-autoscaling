import importlib.util
import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "observation_contract_test",
    ROOT / "modeling-common" / "twin_observation.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_v2_observation_has_100_features_and_excludes_reward_history():
    services = (
        "frontend", "cartservice", "currencyservice",
        "productcatalogservice", "recommendationservice",
    )
    edges = tuple(("source-%d" % i, "target-%d" % i) for i in range(15))
    edge_names = ("call_rate", "call_ratio", "edge_latency_p95_ms")
    current = np.zeros((5, 7), dtype=np.float32)
    forecasts = np.zeros((2, 5, 2), dtype=np.float32)
    graph = np.zeros((15, 3), dtype=np.float32)

    observation = MODULE.build_policy_observation(
        current, forecasts, graph, services, edges, edge_names
    )
    contract = MODULE.policy_observation_contract(services, edges, edge_names)

    assert observation.shape == (100,)
    assert contract["dimension"] == 100
    assert contract["schema"] == "ppo-observation-contract-v2"
    assert "reward_filter" in contract["excluded_features"]
    assert all(field["name"] != "reward_filter" for field in contract["fields"])


def test_notebook_uses_the_versioned_shared_observation_contract():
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

    assert "build_policy_observation(current,future,graph," in source
    assert "self.reward_filter" not in source
    assert "env.obs_dim != 100" in source
