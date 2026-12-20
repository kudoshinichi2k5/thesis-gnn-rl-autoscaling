"""Đóng gói PPO E89 (hai nhánh) để triển khai.

Chạy trên máy build (venv Python 3.12 có torch, stable-baselines3, sb3-contrib), từ thư mục gốc repo:
    python autoscaler/scripts/package_ppo.py                       # ghi models/ppo/e89-gatgru/ và models/ppo/e89-reactive/
    python autoscaler/scripts/package_ppo.py --arm e89-reactive    # chỉ một nhánh

Nhánh (mục `arms` của autoscaler/rl/observation_contract.json):
    e89-gatgru    GAT-GRU dự báo -> PPO; slot dự báo mã hóa innovation (forecast_innovation.encode của E89)
    e89-reactive  PPO không dự báo; 40 slot dự báo = 0 (matched_observation, arm 'reactive')

Mỗi gói gồm đúng 5 file:
    policy.zip                  checkpoint của nhánh trong artifacts/rl/e89/ (giữ nguyên byte)
    observation_contract.json   hợp đồng của nhánh = phần chung + arms[nhánh]
    training_meta.json          nguồn gốc: nhánh, seed, số bước, sha256, notebook, phiên bản GAT-GRU
    reference_policy.npz        64 observation + mặt nạ mẫu, action và xác suất tính trên máy build
    SHA256SUMS

Kiểm tra trước khi ghi (đọc JSON `data` và state optimizer của zip, không cần môi trường huấn luyện):
- hợp đồng hợp lệ; checkpoint đúng seed và số bước khai báo trong hợp đồng;
- cận dưới không gian quan sát lưu trong checkpoint khớp nhánh: nhánh innovation cho phép slot dự báo âm,
  nhánh reactive thì không (phát hiện chép nhầm checkpoint giữa hai nhánh);
- mô-men bậc hai Adam ở các cột đầu vào của slot dự báo: nhánh reactive phải bằng 0 tuyệt đối (đầu vào
  luôn 0 suốt lúc huấn luyện), nhánh GAT-GRU phải khác 0;
- nạp được bằng MaskablePPO với lớp ServiceSharedMaskablePolicy (trọng số khớp kiến trúc 226 -> 21);
- mọi action chọn ra đều được mặt nạ cho phép; xác suất của action bị chặn bằng 0.
Sau khi ghi, nạp lại gói đúng như controller (PPOPolicy) và chạy self-test.

reference_policy.npz chứng minh pod chọn CÙNG action với máy build, không chứng minh khớp môi trường
huấn luyện Kaggle.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modeling-common", ROOT / "autoscaler", ROOT / "autoscaler/rl"):
    sys.path.insert(0, str(p))

from controller.env import (INNOVATION, arm_contract, forecast_slots, observation_low,  # noqa: E402
                            uses_forecast, validate_contract)
from controller.plan import PPOPolicy, load_maskable_ppo      # noqa: E402

CONTRACT = ROOT / "autoscaler/rl/observation_contract.json"
GATGRU = ROOT / "artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt"
ARMS = ("e89-gatgru", "e89-reactive")
N_REF = 64
# Cột đầu vào của slot dự báo trong local_encoder của structured_actor (op 6 | dự báo 4 | lịch sử 12 | id 10)
LOCAL_FORECAST_COLS = slice(6, 10)


def default_dst(arm: str) -> Path:
    return ROOT / "models/ppo" / arm


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def zip_data(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if not {"data", "policy.pth", "policy.optimizer.pth"} <= names:
            raise ValueError(f"{path} không phải checkpoint SB3 đầy đủ (thiếu data/policy.pth/policy.optimizer.pth)")
        return json.loads(z.read("data"))


def saved_negative_slots(data: dict) -> list[int]:
    """Các slot có cận dưới -inf trong không gian quan sát lưu ở checkpoint (low_repr, không unpickle)."""
    rep = data["observation_space"]["low_repr"].replace("[", " ").replace("]", " ").split()
    return [i for i, v in enumerate(rep) if float(v) == float("-inf")]


def forecast_input_trace(path: Path, contract: dict) -> float:
    """max mô-men bậc hai Adam trên các cột đầu vào của slot dự báo (lớp nhận 226 đầu vào và local_encoder)."""
    import torch
    with zipfile.ZipFile(path) as z:
        opt = torch.load(io.BytesIO(z.read("policy.optimizer.pth")), map_location="cpu", weights_only=True)
    d, fs = int(contract["observation_dim"]), forecast_slots(contract)
    vals, layers = [], 0
    for st in opt["state"].values():
        sq = st.get("exp_avg_sq")
        if sq is None or sq.ndim != 2:
            continue
        if sq.shape[1] == d:
            vals.append(float(sq[:, fs].abs().max()))
            layers += 1
        elif tuple(sq.shape) == (32, 32):
            vals.append(float(sq[:, LOCAL_FORECAST_COLS].abs().max()))
            layers += 1
    if layers < 3:
        raise ValueError(f"{path}: chỉ thấy {layers} lớp nhận slot dự báo trong state optimizer (cần 3)")
    return max(vals)


def check_arm_identity(src: Path, data: dict, contract: dict) -> dict:
    want = [i for i, v in enumerate(observation_low(contract)) if v == -np.inf]
    got = saved_negative_slots(data)
    if got != want:
        raise ValueError(f"{src.name}: không gian quan sát lưu trong checkpoint có {len(got)} slot âm, nhánh "
                         f"'{contract['arm']}' cần {len(want)}: chép nhầm checkpoint giữa hai nhánh?")
    trace = forecast_input_trace(src, contract)
    if uses_forecast(contract) and not trace > 0:
        raise ValueError(f"{src.name}: Adam chưa từng thấy đầu vào ở slot dự báo, không phải nhánh dùng dự báo")
    if not uses_forecast(contract) and trace != 0.0:
        raise ValueError(f"{src.name}: slot dự báo từng khác 0 khi huấn luyện (exp_avg_sq max {trace:.3g}), "
                         "không phải nhánh reactive")
    return {"negative_slots": len(got), "forecast_input_adam_exp_avg_sq_max": trace}


def reference_inputs(contract: dict):
    rng = np.random.default_rng(20261211)
    d, n = contract["observation_dim"], contract["action_space"]["n"]
    obs = rng.uniform(0.0, 3.0, (N_REF, d)).astype(np.float32)
    obs[:, contract["signed_slot"]] = rng.uniform(-1.0, 1.0, N_REF)
    fs = forecast_slots(contract)
    if contract["forecast_representation"] == INNOVATION:
        obs[:, fs] = rng.uniform(-1.5, 1.5, (N_REF, fs.stop - fs.start))
    else:
        obs[:, fs] = 0.0
    mask = rng.random((N_REF, n)) < 0.6
    mask[:, 0] = True
    mask[0, :] = True                  # mọi action được phép
    mask[1, 1:] = False                # chỉ HOLD
    return obs, mask


def build_package(arm: str, dst: Path | None = None) -> dict:
    base = json.loads(CONTRACT.read_text(encoding="utf-8"))
    contract = arm_contract(base, arm)
    validate_contract(contract)
    dst = Path(dst) if dst else default_dst(arm)
    src = ROOT / contract["source_checkpoint"]
    data = zip_data(src)
    want = contract["training"]
    if int(data.get("num_timesteps", -1)) != int(want["timesteps"]) or int(data.get("seed", -1)) != int(want["seed"]):
        raise ValueError(f"Checkpoint có num_timesteps={data.get('num_timesteps')}, seed={data.get('seed')}; "
                         f"hợp đồng khai báo {want['timesteps']}, {want['seed']}")
    identity = check_arm_identity(src, data, contract)

    model = load_maskable_ppo(src, contract)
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
    shutil.copy2(src, dst / "policy.zip")
    (dst / "observation_contract.json").write_text(json.dumps(contract, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    meta = {
        "ppo_version": contract["ppo_version"],
        "arm": arm,
        "forecast_representation": contract["forecast_representation"],
        "source_checkpoint": contract["source_checkpoint"],
        "source_checkpoint_sha256": sha256(src),
        "notebook": contract.get("training_notebook"),
        "training_note": contract.get("training_note"),
        "algorithm": contract["algorithm"],
        "policy_class": contract["policy_class"],
        "seed": int(data["seed"]),
        "num_timesteps": int(data["num_timesteps"]),
        "arm_identity_check": identity,
        "gatgru_model_version": contract.get("gatgru_model_version"),
        "gatgru_checkpoint_sha256_in_repo": (sha256(GATGRU) if GATGRU.exists() else None) if uses_forecast(contract) else None,
        "gatgru_note": ("Notebook E89 nạp final_gatgru_finetuned.pt từ Kaggle model input với EXPECTED_MODEL_SHA "
                        "7ea7cab1...; so với sha256 của file trong repo ở trường trên.") if uses_forecast(contract)
                       else "Nhánh reactive không dùng GAT-GRU để quyết định.",
        "status_from_notebook": want.get("status_from_notebook"),
    }
    (dst / "training_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    np.savez(dst / "reference_policy.npz", observation=obs, mask=mask, action=acts, probability=prob.astype(np.float32))
    names = sorted(p.name for p in dst.iterdir())
    (dst / "SHA256SUMS").write_text("".join(f"{sha256(dst / n)}  {n}\n" for n in names), encoding="utf-8")

    pol = PPOPolicy(str(dst), str(dst / "policy.zip"), contract.get("gatgru_model_version"))
    st = pol.self_test()
    return {"dst": str(dst), "files": sorted(p.name for p in dst.iterdir()), "meta": meta, "self_test": st,
            "action_counts": np.bincount(acts, minlength=contract["action_space"]["n"]).tolist()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm", choices=ARMS + ("all",), default="all")
    ap.add_argument("--dst", help="thư mục gói (chỉ khi --arm là một nhánh); mặc định models/ppo/<nhánh>")
    a = ap.parse_args()
    if a.dst and a.arm == "all":
        ap.error("--dst chỉ dùng với một nhánh")
    for arm in (ARMS if a.arm == "all" else (a.arm,)):
        info = build_package(arm, Path(a.dst) if a.dst else None)
        m = info["meta"]
        print(f"Gói PPO {arm}: {info['dst']}")
        print(f"  phiên bản     : {m['ppo_version']} ({m['algorithm']}, {m['policy_class']})")
        print(f"  checkpoint    : sha256 {m['source_checkpoint_sha256'][:16]}…, seed {m['seed']}, {m['num_timesteps']} bước")
        print(f"  slot dự báo   : {m['forecast_representation']}; kiểm nhánh {m['arm_identity_check']}")
        print(f"  GAT-GRU       : {m['gatgru_model_version'] or 'không dùng'}")
        print(f"  self-test     : {info['self_test']['n']} mẫu, max_abs_diff={info['self_test']['max_abs_diff']:.2e}")
        print(f"  số lần chọn mỗi action trên mẫu: {info['action_counts']}")
        print(f"  file ({len(info['files'])}): {', '.join(info['files'])}")


if __name__ == "__main__":
    main()
