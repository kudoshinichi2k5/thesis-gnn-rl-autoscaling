"""Đóng gói GAT-GRU triển khai: bản fine-tune trên D1 TRAIN, khởi tạo từ v05 seed 4.

Chạy trên máy build (venv Python 3.12 có torch), từ thư mục gốc repo:
    python autoscaler/scripts/package_gatgru.py                  # ghi models/gatgru/d1ft-v05s4/

Gói gồm đúng 5 file:
    final_gatgru_finetuned.pt   checkpoint fine-tune (artifacts/gatgru/d1_finetuned_candidate/)
    reference_input.npz         cửa sổ mẫu của v05 (artifacts/gatgru/v05_selected_features_final/)
    reference_output.npz        dự báo của CHÍNH checkpoint fine-tune trên cửa sổ mẫu, tính trên máy build
    graph_metadata.json         thứ tự 15 cạnh (configs/gatgru/), model_version đổi thành MODEL_VERSION
    SHA256SUMS

Kiểm tra trước khi ghi:
- checkpoint nạp strict=True qua gatgru_inference (đúng 11 service, feature, target, window 18, horizon 6);
- nguồn gốc: meta.training.frozen_d0_checkpoint_sha256 trùng sha256 của v05 seed 4 trong repo;
- dự báo trên cửa sổ mẫu hữu hạn và khác dự báo của v05 seed 4 (đúng là trọng số đã fine-tune).

reference_output.npz chứng minh pod chạy CÙNG kết quả với máy build (cùng torch 2.14.1 CPU),
không chứng minh khớp môi trường huấn luyện Kaggle (gói fine-tune không kèm fixture gốc).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modeling-common"))

import gatgru_inference as gi  # noqa: E402

CHECKPOINT = ROOT / "artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt"
V05 = ROOT / "artifacts/gatgru/v05_selected_features_final"
PARENT = V05 / "gatgru_selected_model_seed_4.pt"
PARENT_SEED = 4
GRAPH = ROOT / "configs/gatgru/graph_metadata.json"
MODEL_VERSION = "gatgru_d1_finetuned_v05_seed4"
DEFAULT_DST = ROOT / "models/gatgru/d1ft-v05s4"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_package(dst: Path = DEFAULT_DST) -> dict:
    dst = Path(dst)
    for f in (CHECKPOINT, PARENT, GRAPH, V05 / "reference_input.npz", V05 / "reference_output.npz"):
        if not f.exists():
            raise FileNotFoundError(f"Thiếu {f}")

    edges = gi.load_named_edges(GRAPH)
    pred = gi.GATGRUPredictor(CHECKPOINT, edges, device="cpu")
    if pred.window != 18 or pred.horizon != 6:
        raise gi.ContractError(f"window/horizon {pred.window}/{pred.horizon}, cần 18/6")

    training = pred.meta.get("training") or {}
    parent_sha = sha256(PARENT)
    if training.get("frozen_d0_checkpoint_sha256") != parent_sha:
        raise gi.ContractError("Checkpoint fine-tune không khởi tạo từ v05 seed 4 trong repo "
                               f"({training.get('frozen_d0_checkpoint_sha256')} != {parent_sha})")

    ref_in = np.load(V05 / "reference_input.npz")
    y = pred.predict(ref_in["X_raw"], ref_in["E_raw"])
    if not np.isfinite(y).all():
        raise gi.ContractError("Dự báo trên cửa sổ mẫu có giá trị không hữu hạn")
    v05_out = np.load(V05 / "reference_output.npz")
    seeds = [int(s) for s in v05_out["seeds"]] if "seeds" in v05_out.files else []
    diff_parent = (float(np.max(np.abs(y - v05_out["Y_pred"][seeds.index(PARENT_SEED)])))
                   if PARENT_SEED in seeds else None)
    if diff_parent is not None and diff_parent == 0.0:
        raise gi.ContractError("Dự báo trùng hệt v05 seed 4: checkpoint chưa được fine-tune")

    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    shutil.copy2(CHECKPOINT, dst / CHECKPOINT.name)
    shutil.copy2(V05 / "reference_input.npz", dst / "reference_input.npz")
    np.savez(dst / "reference_output.npz", Y_pred=y[None].astype(np.float32),
             checkpoint_sha256=np.array(sha256(CHECKPOINT)), model_version=np.array(MODEL_VERSION))
    graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    graph["model_version"] = MODEL_VERSION
    graph["checkpoint"] = CHECKPOINT.name
    graph["parent_checkpoint_sha256"] = parent_sha
    (dst / "graph_metadata.json").write_text(json.dumps(graph, indent=2, ensure_ascii=False) + "\n",
                                             encoding="utf-8")
    names = sorted(p.name for p in dst.iterdir())
    (dst / "SHA256SUMS").write_text("".join(f"{sha256(dst / n)}  {n}\n" for n in names), encoding="utf-8")

    return {"dst": str(dst), "files": sorted(p.name for p in dst.iterdir()), "model_version": MODEL_VERSION,
            "checkpoint_sha256": sha256(CHECKPOINT), "parent_sha256": parent_sha,
            "max_abs_diff_vs_parent": diff_parent, "d1_runs": len(training.get("fit_execution_ids", []))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dst", default=str(DEFAULT_DST))
    info = build_package(Path(ap.parse_args().dst))
    print(f"Gói GAT-GRU: {info['dst']}")
    print(f"  model_version : {info['model_version']}")
    print(f"  checkpoint    : sha256 {info['checkpoint_sha256'][:16]}…, fine-tune trên {info['d1_runs']} run D1 TRAIN")
    print(f"  khởi tạo từ   : v05 seed 4 (sha256 {info['parent_sha256'][:16]}…), khớp")
    print(f"  khác v05 seed 4 trên cửa sổ mẫu: max_abs_diff={info['max_abs_diff_vs_parent']}")
    print(f"  file ({len(info['files'])}): {', '.join(info['files'])}")


if __name__ == "__main__":
    main()
