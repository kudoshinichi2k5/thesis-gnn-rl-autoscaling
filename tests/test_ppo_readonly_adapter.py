import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "modeling-common"))

import ppo_readonly_adapter as adapter


class ObservationSpace:
    shape = (100,)


class ActionSpace:
    nvec = np.full(5, 3, dtype=np.int64)


class RunningStats:
    mean = np.zeros(100)
    var = np.ones(100)


class FrozenNormalizer:
    norm_obs = True
    training = False
    obs_rms = RunningStats()

    def __init__(self):
        self.calls = 0

    def normalize_obs(self, observation):
        self.calls += 1
        return observation


class FixedModel:
    observation_space = ObservationSpace()
    action_space = ActionSpace()

    def __init__(self, action=None):
        self.action = np.asarray([0, 1, 2, 0, 1] if action is None else action)
        self.deterministic = None

    def predict(self, observation, deterministic=False):
        self.deterministic = deterministic
        return self.action[np.newaxis, :], None


def contract():
    return {"schema": "ppo-observation-contract-v2", "dimension": 100}


def test_read_only_adapter_returns_frozen_deterministic_recommendation():
    normalizer, model = FrozenNormalizer(), FixedModel()
    inference = adapter.ReadOnlyPPOAdapter(model, normalizer, contract())

    result = inference.predict(np.zeros(100, dtype=np.float32))

    assert result == {
        "mode": "SHADOW",
        "action": [0, 1, 2, 0, 1],
        "observation_contract": "ppo-observation-contract-v2",
        "mutates_cluster": False,
    }
    assert model.deterministic is True
    assert normalizer.calls == 1


@pytest.mark.parametrize(
    "values, message",
    [
        (np.zeros(99), "shape"),
        (np.full(100, np.nan), "finite"),
    ],
)
def test_adapter_rejects_invalid_observation(values, message):
    inference = adapter.ReadOnlyPPOAdapter(FixedModel(), FrozenNormalizer(), contract())
    with pytest.raises(adapter.PPOArtifactError, match=message):
        inference.predict(values)


def test_adapter_rejects_mismatched_policy_or_mutable_normalizer():
    with pytest.raises(adapter.PPOArtifactError, match="contract v2"):
        adapter.ReadOnlyPPOAdapter(
            FixedModel(), FrozenNormalizer(),
            {"schema": "ppo-observation-contract-v1", "dimension": 100},
        )

    normalizer = FrozenNormalizer()
    normalizer.training = True
    with pytest.raises(adapter.PPOArtifactError, match="frozen"):
        adapter.ReadOnlyPPOAdapter(FixedModel(), normalizer, contract())


def test_adapter_rejects_action_outside_saved_multidiscrete_space():
    inference = adapter.ReadOnlyPPOAdapter(
        FixedModel([0, 1, 3, 0, 1]), FrozenNormalizer(), contract()
    )
    with pytest.raises(adapter.PPOArtifactError, match="outside"):
        inference.predict(np.zeros(100, dtype=np.float32))
