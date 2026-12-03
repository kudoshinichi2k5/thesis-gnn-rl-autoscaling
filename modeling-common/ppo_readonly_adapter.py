"""Inference-only adapter for a frozen PPO policy and VecNormalize state."""
from __future__ import annotations

import numpy as np

OBSERVATION_DIMENSION = 100
ACTION_DIMENSIONS = 5


class PPOArtifactError(ValueError):
    """Raised when saved PPO artifacts do not match the serving contract."""


class ReadOnlyPPOAdapter:
    """Run a deterministic recommendation without exposing cluster mutation APIs."""

    def __init__(self, model, vec_normalize, observation_contract):
        if not isinstance(observation_contract, dict):
            raise PPOArtifactError("observation contract must be a mapping")
        if (observation_contract.get("schema") != "ppo-observation-contract-v2"
                or observation_contract.get("dimension") != OBSERVATION_DIMENSION):
            raise PPOArtifactError("policy requires the frozen 100-dimensional contract v2")
        observation_shape = getattr(
            getattr(model, "observation_space", None), "shape", None
        )
        action_nvec = getattr(
            getattr(model, "action_space", None), "nvec", None
        )
        if observation_shape != (OBSERVATION_DIMENSION,):
            raise PPOArtifactError("PPO observation space must have shape (100,)")
        action_nvec = np.asarray(action_nvec) if action_nvec is not None else None
        if (action_nvec is None or action_nvec.shape != (ACTION_DIMENSIONS,)
                or not np.issubdtype(action_nvec.dtype, np.integer)
                or np.any(action_nvec != 3)):
            raise PPOArtifactError(
                "PPO action space must be MultiDiscrete([3] * 5)"
            )
        if getattr(vec_normalize, "norm_obs", False) is not True:
            raise PPOArtifactError("VecNormalize observation normalization is required")
        if getattr(vec_normalize, "training", True) is not False:
            raise PPOArtifactError("VecNormalize must be frozen for inference")
        obs_rms = getattr(vec_normalize, "obs_rms", None)
        if obs_rms is None:
            raise PPOArtifactError("VecNormalize observation statistics are missing")
        mean = np.asarray(getattr(obs_rms, "mean", None))
        variance = np.asarray(getattr(obs_rms, "var", None))
        if (mean.shape != (OBSERVATION_DIMENSION,)
                or variance.shape != (OBSERVATION_DIMENSION,)
                or not np.isfinite(mean).all() or not np.isfinite(variance).all()
                or np.any(variance <= 0)):
            raise PPOArtifactError("VecNormalize statistics do not match contract v2")
        if not callable(getattr(vec_normalize, "normalize_obs", None)):
            raise PPOArtifactError("VecNormalize has no observation transform")
        if not callable(getattr(model, "predict", None)):
            raise PPOArtifactError("PPO artifact has no prediction method")
        self.model = model
        self.vec_normalize = vec_normalize
        self.action_nvec = action_nvec.astype(np.int64)

    @classmethod
    def from_files(
        cls, model_path, vec_normalize_path, base_vector_env, observation_contract,
    ):
        """Load trusted local artifacts; the supplied environment must be non-live."""
        from stable_baselines3 import PPO
        from stable_baselines3.common.vec_env import VecNormalize

        model = PPO.load(model_path, device="cpu")
        vec_normalize = VecNormalize.load(vec_normalize_path, base_vector_env)
        vec_normalize.training = False
        vec_normalize.norm_reward = False
        return cls(model, vec_normalize, observation_contract)

    def predict(self, observation):
        values = np.asarray(observation, dtype=np.float32)
        if (values.shape != (OBSERVATION_DIMENSION,)
                or not np.isfinite(values).all()):
            raise PPOArtifactError("observation must be a finite vector of shape (100,)")
        normalized = self.vec_normalize.normalize_obs(values[np.newaxis, :])
        actions, _ = self.model.predict(normalized, deterministic=True)
        actions = np.asarray(actions)
        if actions.shape == (1, ACTION_DIMENSIONS):
            actions = actions[0]
        if (actions.shape != (ACTION_DIMENSIONS,)
                or not np.issubdtype(actions.dtype, np.number)
                or not np.isfinite(actions).all()):
            raise PPOArtifactError("PPO returned an invalid action vector")
        rounded = np.rint(actions)
        if (not np.array_equal(actions, rounded)
                or np.any(rounded < 0) or np.any(rounded >= self.action_nvec)):
            raise PPOArtifactError("PPO returned an action outside the registered space")
        return {
            "mode": "SHADOW",
            "action": rounded.astype(int).tolist(),
            "observation_contract": "ppo-observation-contract-v2",
            "mutates_cluster": False,
        }
