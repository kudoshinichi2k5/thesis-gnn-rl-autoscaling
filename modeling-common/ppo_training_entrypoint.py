"""Gated MaskablePPO entrypoint for the 89D closed-loop environment.

The function is a staging entrypoint only: it refuses to call ``learn`` until
an adapted DL checkpoint has verified independent VALID metrics and a closed-
loop reset/step/action-mask smoke test.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def verify_adapted_checkpoint(checkpoint_path, expected_sha256, metadata):
    path = Path(checkpoint_path)
    if not path.is_file():
        raise RuntimeError("adapted checkpoint file is missing")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != str(expected_sha256).lower():
        raise RuntimeError("adapted checkpoint SHA256 does not match checkpoint bytes")
    if metadata.get("valid_evaluation_pass") is not True:
        raise RuntimeError("independent VALID evaluation has not passed")
    if metadata.get("closed_loop_89d_pass") is not True:
        raise RuntimeError("closed-loop 89D environment test has not passed")
    return actual


def train_maskable_ppo(env_factory, *, checkpoint_path, checkpoint_sha256,
                       checkpoint_metadata, total_timesteps, output_dir, seed=2026,
                       policy_kwargs=None):
    """Train one PPO policy only after all scientific gates are explicit."""
    if int(total_timesteps) <= 0:
        raise ValueError("total_timesteps must be positive")
    verified_sha = verify_adapted_checkpoint(checkpoint_path, checkpoint_sha256,
                                             checkpoint_metadata)
    import numpy as np
    from sb3_contrib import MaskablePPO
    env = env_factory()
    if tuple(env.observation_space.shape) != (89,):
        raise RuntimeError("PPO environment must expose observation shape (89,)")
    model = MaskablePPO("MlpPolicy", env, seed=seed, verbose=1,
                        policy_kwargs=policy_kwargs or {})
    model.learn(total_timesteps=int(total_timesteps))
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)
    model_path = out / "maskable_ppo_89d.zip"
    model.save(model_path)
    (out / "ppo_training_metadata.json").write_text(json.dumps({
        "schema": "maskable_ppo_89d_gated_v1", "observation_dim": 89,
        "checkpoint_sha256": verified_sha, "total_timesteps": int(total_timesteps),
        "seed": int(seed), "reward_and_action_space_changed": False}, indent=2),
        encoding="utf-8")
    return model_path
