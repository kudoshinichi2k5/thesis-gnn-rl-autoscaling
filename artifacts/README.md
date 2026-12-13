# Model artifacts

Thư mục này chứa checkpoint, prediction, metrics, tuning history và handoff contract theo model:

```text
artifacts/
├── gatgru/
├── gatlstm/
├── lstm/
├── gru/
└── comparison/
```

Artifact GAT-GRU bàn giao cho RL nằm tại `gatgru/v05_selected_features_final/`. Binary `.pt/.npz` nên được quản lý bằng Git LFS hoặc GitHub Release nếu không commit bằng Git thường; checksum nằm trong `handoff_manifest.json`.

`gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt` là candidate D1 fine-tuned
được V10 preflight nạp theo SHA-256 cố định. Candidate này chưa có đánh giá độc lập,
không thay thế artifact v05 trong handoff/deployment manifest và chưa được duyệt làm
model chính thức. Xem [báo cáo V10](../docs/V10_ENV_REPAIR_REPORT_VI.md).

## PPO (`rl/`)

| Checkpoint | Notebook | Trạng thái |
|---|---|---|
| `rl/e89/ppo_e89_gat_gru_seed2027_step491520.zip` | `notebooks/rl/KLTN_R57_2_E89_SINGLE_MODEL_SEED2027_KAGGLE.ipynb` | **Đang dùng.** Nhánh GAT-GRU + PPO, triển khai và đối chứng trên cụm (`DEPLOY_AUTOSCALER_MODELS.md`) |
| `rl/e89/ppo_e89_reactive_seed2027_step491520.zip` | Chưa có trong repo (notebook E89 khóa chỉ chạy nhánh predictive) | **Đang dùng.** Nhánh PPO reactive (không dự báo, 40 slot dự báo = 0), đối chứng với nhánh GAT-GRU |
| `rl/e80/ppo_e80_predictive_seed2028_step491520.zip` | `notebooks/rl/E80_SINGLE_PREDICTIVE_CRITIC_REUSE_491520.ipynb` | **Không còn dùng** (thay bằng E89 từ 2026-12-11). Giữ lại để đối chiếu; phiên đối chứng cũ chạy với E80: `evaluation/results/session-v1-20261210/` |

Không ghi output training vào `notebooks/` hoặc `dataset/raw/`.

`repo_snapshots/tree.txt` là ảnh chụp cấu trúc thư mục được chuyển khỏi repo root. Đây là file sinh ra, không phải danh mục hiện hành; dùng cây file thực tế để kiểm tra đường dẫn.
