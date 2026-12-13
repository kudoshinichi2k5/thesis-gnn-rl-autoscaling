"""Plan: PPO E89 (MaskablePPO, actor dùng chung theo service) chọn MỘT action trong Discrete(21) có mặt nạ.

Gói PPO của một nhánh (models/ppo/e89-gatgru/ hoặc models/ppo/e89-reactive/ -> /models/ppo/<nhánh>/ trong
pod), tạo bằng autoscaler/scripts/package_ppo.py:
    policy.zip                  checkpoint E89 của nhánh (artifacts/rl/e89/...)
    observation_contract.json   hợp đồng của nhánh (phần chung + arms[nhánh] của autoscaler/rl/observation_contract.json)
    training_meta.json          nguồn gốc: nhánh, seed, số bước, sha256 checkpoint, phiên bản GAT-GRU
    reference_policy.npz        observation + mask mẫu và action/xác suất tính trên máy build (self-test)
    SHA256SUMS

Lớp policy `structured_actor.ServiceSharedMaskablePolicy` là code của notebook huấn luyện, đóng trong
image (autoscaler/rl/structured_actor.py), không nạp code từ PVC.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .analyze import verify_checksums
from .env import ContractError, load_contract, observation_low, uses_forecast


def load_maskable_ppo(policy_path: str | Path, contract: dict):
    """Nạp MaskablePPO cho suy luận. Không bỏ pickle các thành phần huấn luyện (lr, clip, không gian
    quan sát): dựng lại từ hợp đồng, nên checkpoint lưu bằng Python/gymnasium khác vẫn nạp được;
    trọng số nạp strict theo kiến trúc, sai số chiều thì báo lỗi."""
    import gymnasium as gym
    from sb3_contrib import MaskablePPO
    from structured_actor import ServiceSharedMaskablePolicy

    d = int(contract["observation_dim"])
    low = observation_low(contract)
    custom = {
        "policy_class": ServiceSharedMaskablePolicy,
        "observation_space": gym.spaces.Box(low=low, high=np.full(d, np.inf, np.float32), dtype=np.float32),
        "action_space": gym.spaces.Discrete(int(contract["action_space"]["n"])),
        "learning_rate": 0.0,
        "lr_schedule": lambda _: 0.0,
        "clip_range": lambda _: 0.2,
    }
    model = MaskablePPO.load(str(policy_path), device="cpu", custom_objects=custom)
    model.policy.set_training_mode(False)
    if type(model.policy).__name__ != "ServiceSharedMaskablePolicy":
        raise ContractError(f"Lớp policy {type(model.policy).__name__}, cần ServiceSharedMaskablePolicy")
    return model


class PPOPolicy:
    """PPO E89 của một nhánh + hợp đồng + training_meta, kiểm tra trước khi dùng."""

    def __init__(self, ppo_dir: str, policy_path: str, gatgru_model_version: str | None):
        self.dir = Path(ppo_dir)
        self.n_checked = verify_checksums(self.dir)
        self.contract = load_contract(self.dir / "observation_contract.json")
        meta_path = self.dir / "training_meta.json"
        if not meta_path.exists():
            raise ContractError(f"Thiếu {meta_path}")
        self.meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.version = self.meta.get("ppo_version", "-")
        self.uses_forecast = uses_forecast(self.contract)
        if self.uses_forecast and self.contract.get("gatgru_model_version") != gatgru_model_version:
            raise ContractError(f"PPO huấn luyện với GAT-GRU '{self.contract.get('gatgru_model_version')}' "
                                f"nhưng đang nạp '{gatgru_model_version}'")
        self.model = load_maskable_ppo(policy_path, self.contract)
        self.n_actions = int(self.contract["action_space"]["n"])

    def probabilities(self, obs: np.ndarray, mask: np.ndarray) -> np.ndarray:
        import torch
        obs = np.asarray(obs, dtype=np.float32).reshape(-1, self.contract["observation_dim"])
        mask = np.asarray(mask, dtype=bool).reshape(-1, self.n_actions)
        with torch.no_grad():
            t = self.model.policy.obs_to_tensor(obs)[0]
            p = self.model.policy.get_distribution(t, action_masks=mask).distribution.probs.cpu().numpy()
        return p

    def act(self, obs: np.ndarray, mask: np.ndarray) -> tuple[int, np.ndarray]:
        """-> (action, xác suất 21 action). Quyết định tất định như lúc đánh giá E89."""
        mask = np.asarray(mask, dtype=bool)
        if mask.shape != (self.n_actions,) or not mask[0]:
            raise ValueError("Mặt nạ action sai shape hoặc chặn HOLD")
        a, _ = self.model.predict(np.asarray(obs, dtype=np.float32), deterministic=True, action_masks=mask)
        a = int(np.asarray(a).ravel()[0])
        if not mask[a]:
            raise RuntimeError(f"PPO chọn action {a} bị mặt nạ chặn")
        return a, self.probabilities(obs, mask)[0]

    def self_test(self, atol=1e-5) -> dict:
        """So action và xác suất trên reference_policy.npz với kết quả lúc đóng gói trên máy build."""
        ref = np.load(self.dir / "reference_policy.npz")
        obs, mask = ref["observation"], ref["mask"].astype(bool)
        acts = np.array([self.act(o, m)[0] for o, m in zip(obs, mask)])
        prob = self.probabilities(obs, mask)
        diff = float(np.max(np.abs(prob - ref["probability"])))
        if not np.array_equal(acts, ref["action"]) or diff > atol:
            raise ContractError(f"Self-test PPO lệch tham chiếu (action khớp {np.mean(acts == ref['action']):.0%}, "
                                f"max_abs_diff xác suất={diff:.3g})")
        return {"ok": True, "n": int(len(obs)), "max_abs_diff": diff}


def check_bounds(desired_scaled: dict, service: str | None, delta: int, policy) -> str | None:
    """Kiểm tra cuối (phòng vệ) trước khi PATCH; mặt nạ action đã đảm bảo các điều kiện này."""
    if service is None:
        return None
    target = desired_scaled[service] + delta
    if not policy.min_replicas <= target <= policy.max_replicas:
        return f"{service}: {target} ngoài khoảng {policy.min_replicas}..{policy.max_replicas}"
    return None
