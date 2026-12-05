"""Đóng gói PPO E80 để triển khai.

Chạy trên máy build (venv Python 3.12 có torch, stable-baselines3, sb3-contrib), từ thư mục gốc repo:
    python autoscaler/scripts/package_ppo.py                     # ghi models/ppo/e80/

Gói gồm đúng 5 file:
    policy.zip                  artifacts/rl/e80/ppo_e80_predictive_seed2028_step491520.zip (giữ nguyên byte)
    observation_contract.json   autoscaler/rl/observation_contract.json (hợp đồng E80)
    training_meta.json          nguồn gốc: seed, số bước, sha256, notebook, phiên bản GAT-GRU
    reference_policy.npz        64 observation + mặt nạ mẫu, action và xác suất tính trên máy build
    SHA256SUMS

Kiểm tra trước khi ghi:
- hợp đồng hợp lệ; checkpoint đúng seed và số bước khai báo trong hợp đồng (đọc JSON, không unpickle);
- nạp được bằng MaskablePPO với lớp ServiceSharedMaskablePolicy (trọng số khớp kiến trúc 226 -> 21);
- mọi action chọn ra đều được mặt nạ cho phép; xác suất của action bị chặn bằng 0.
Sau khi ghi, nạp lại gói đúng như controller (PPOPolicy) và chạy self-test.

reference_policy.npz chứng minh pod chọn CÙNG action với máy build, không chứng minh khớp môi trường
huấn luyện Kaggle.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modeling-common", ROOT / "autoscaler", ROOT / "autoscaler/rl"):
    sys.path.insert(0, str(p))

from controller.env import load_contract                     # noqa: E402
from controller.plan import PPOPolicy, load_maskable_ppo      # noqa: E402

SRC = ROOT / "artifacts/rl/e80/ppo_e80_predictive_seed2028_step491520.zip"
CONTRACT = ROOT / "autoscaler/rl/observation_contract.json"
GATGRU = ROOT / "artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt"
NOTEBOOK = "notebooks/rl/E80_SINGLE_PREDICTIVE_CRITIC_REUSE_491520.ipynb"
PPO_VERSION = "e80_seed2028_step491520"
DEFAULT_DST = ROOT / "models/ppo/e80"
N_REF = 64


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def zip_data(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if not {"data", "policy.pth"} <= names:
            raise ValueError(f"{path} không phải checkpoint SB3 (thiếu data/policy.pth)")
        return json.loads(z.read("data"))


def reference_inputs(contract: dict):
    rng = np.random.default_rng(20261204)
    d, n = contract["observation_dim"], contract["action_space"]["n"]
    obs = rng.uniform(0.0, 3.0, (N_REF, d)).astype(np.float32)
    obs[:, contract["signed_slot"]] = rng.uniform(-1.0, 1.0, N_REF)
    mask = rng.random((N_REF, n)) < 0.6
    mask[:, 0] = True
    mask[0, :] = True                  # mọi action được phép
    mask[1, 1:] = False                # chỉ HOLD
    return obs, mask


def build_package(dst: Path = DEFAULT_DST) -> dict:
    dst = Path(dst)
    contract = load_contract(CONTRACT)
    data = zip_data(SRC)
    want = contract["training"]
    if int(data.get("num_timesteps", -1)) != int(want["timesteps"]) or int(data.get("seed", -1)) != int(want["seed"]):
        raise ValueError(f"Checkpoint có num_timesteps={data.get('num_timesteps')}, seed={data.get('seed')}; "
                         f"hợp đồng khai báo {want['timesteps']}, {want['seed']}")

    model = load_maskable_ppo(SRC, contract)
    import torch
    obs, mask = reference_inputs(contract)
    acts = np.array([int(np.asarray(model.predict(o, deterministic=True, action_masks=m)[0]).ravel()[0])
                     for o, m in zip(obs, mask)])
    with torch.no_grad():
        t = model.policy.obs_to_tensor(obs)[0]
        prob = model.policy.get_distribution(t, action_masks=mask).distribution.probs.cpu().numpy()
    if not all(mask[i, a] for i, a in enumerate(acts)) or np.any(prob[~mask] > 1e-8) \
            or not np.allclose(prob.sum(axis=1), 1.0, atol=1e-6):
        raise ValueError("PPO chọn action bị mặt nạ chặn, hoặc xác suất không hợp lệ")

    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    shutil.copy2(SRC, dst / "policy.zip")
    shutil.copy2(CONTRACT, dst / "observation_contract.json")
    meta = {
        "ppo_version": PPO_VERSION,
        "source_checkpoint": str(SRC.relative_to(ROOT)).replace("\\", "/"),
        "source_checkpoint_sha256": sha256(SRC),
        "notebook": NOTEBOOK,
        "algorithm": contract["algorithm"],
        "policy_class": contract["policy_class"],
        "seed": int(data["seed"]),
        "num_timesteps": int(data["num_timesteps"]),
        "gatgru_model_version": contract["gatgru_model_version"],
        "gatgru_checkpoint_sha256_in_repo": sha256(GATGRU) if GATGRU.exists() else None,
        "gatgru_note": ("Notebook huấn luyện nạp final_gatgru_finetuned.pt từ Kaggle model input; "
                        "chưa đối chiếu sha256 của file đó với file trong repo."),
        "status_from_notebook": want.get("status_from_notebook"),
    }
    (dst / "training_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    np.savez(dst / "reference_policy.npz", observation=obs, mask=mask, action=acts, probability=prob.astype(np.float32))
    names = sorted(p.name for p in dst.iterdir())
    (dst / "SHA256SUMS").write_text("".join(f"{sha256(dst / n)}  {n}\n" for n in names), encoding="utf-8")

    pol = PPOPolicy(str(dst), str(dst / "policy.zip"), contract["gatgru_model_version"])
    st = pol.self_test()
    return {"dst": str(dst), "files": sorted(p.name for p in dst.iterdir()), "meta": meta, "self_test": st,
            "action_counts": np.bincount(acts, minlength=contract["action_space"]["n"]).tolist()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dst", default=str(DEFAULT_DST))
    info = build_package(Path(ap.parse_args().dst))
    m = info["meta"]
    print(f"Gói PPO: {info['dst']}")
    print(f"  phiên bản     : {m['ppo_version']} ({m['algorithm']}, {m['policy_class']})")
    print(f"  checkpoint    : sha256 {m['source_checkpoint_sha256'][:16]}…, seed {m['seed']}, {m['num_timesteps']} bước")
    print(f"  GAT-GRU       : {m['gatgru_model_version']}")
    print(f"  self-test     : {info['self_test']['n']} mẫu, max_abs_diff={info['self_test']['max_abs_diff']:.2e}")
    print(f"  số lần chọn mỗi action trên mẫu: {info['action_counts']}")
    print(f"  file ({len(info['files'])}): {', '.join(info['files'])}")


if __name__ == "__main__":
    main()
