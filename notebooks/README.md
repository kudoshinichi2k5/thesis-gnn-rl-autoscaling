# Notebooks

```text
notebooks/
├── dataset/       # phân tích workload và chất lượng telemetry
├── gatgru/        # tiền xử lý, ablation và huấn luyện GAT-GRU
├── gatlstm/       # baseline graph recurrent
├── lstm/          # baseline temporal
├── gru/           # baseline temporal
├── comparison/    # so sánh dự báo trên frozen split
├── deployment_evaluation/  # đánh giá HPA và autoscaler trên cùng trace
└── rl/            # Digital Twin + PPO trên Kaggle
```

`deployment_evaluation/` đọc dữ liệu từ `dataset/raw-eval/` do `autoscaler/scripts/run-comparison.sh` tạo, tách biệt với `dataset/raw/`.

Các notebook dự báo dùng `dataset/raw/` và frozen split trong `dataset/splits.json`. Cache tiền xử lý nằm trong `dataset/processed/<model>/`; checkpoint, dự báo và metrics theo phiên bản nằm trong `artifacts/<model>/`.

Notebook RL trên nhánh này là [train_ppo_kaggle.ipynb](rl/train_ppo_kaggle.ipynb). Notebook:

Kaggle cần attach repository/dataset calibration và checkpoint
`gatgru_selected_model_seed_4.pt`. Có thể override bằng:

```python
KAGGLE_REPO_ROOT=/kaggle/input/<repo-dataset>
KAGGLE_TWIN_MANIFEST=/kaggle/input/<calibration>/digital_twin_manifest.json
KAGGLE_GATGRU_CHECKPOINT=/kaggle/input/<model>/gatgru_selected_model_seed_4.pt
```

Kết quả surrogate v5–v16 nằm trong `artifacts/rl/` chỉ để audit và không thuộc đường
train hiện tại. Thiết kế đầy đủ ở [RL_DESIGN_PLAN.md](../docs/RL_DESIGN_PLAN.md).
