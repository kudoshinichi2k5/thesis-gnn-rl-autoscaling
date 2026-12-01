# Notebooks

```text
notebooks/
├── dataset/       # phân tích workload và chất lượng telemetry
├── gatgru/        # GAT-GRU final và ablation
├── gatlstm/       # baseline graph recurrent
├── lstm/          # baseline temporal
├── gru/           # baseline temporal
├── comparison/    # so sánh forecast trên frozen split
└── rl/            # Digital Twin + PPO trên Kaggle
```

Lưu ý: `rl/train_ppo_kaggle.ipynb` được nhắc trong hướng dẫn lịch sử bên dưới nhưng hiện đã bị xóa trong worktree. Notebook 105D đang có là [GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb](rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb). Hướng dẫn sau là lịch sử, không phải cấu hình hiện hành.

Notebook RL lịch sử `train_ppo_kaggle.ipynb` từng:

1. nạp `digital_twin_manifest.json` bằng `KAGGLE_TWIN_MANIFEST`;
2. chỉ dùng calibration train/validation để fit CPU, capacity, startup delay và
   mixture-density latency;
3. dựng Gymnasium Digital Twin với lifecycle Pod, adjacency tĩnh + edge động, lan truyền
   tải caller→callee, queue/capacity và surrogate latency; replica nằm trong 1–3;
4. gọi frozen GAT-GRU bằng `gatgru_inference.py`;
5. chặn PPO bằng automatic gates và `TWIN_APPROVED=False`;
6. giữ PPO ở audit-only cho tới khi đủ 17/17 gate và review thủ công; chưa có policy
   được phép train/đánh giá trên cụm thật.

Kaggle cần attach repository/dataset calibration và checkpoint
`gatgru_selected_model_seed_4.pt`. Có thể override bằng:

```python
KAGGLE_REPO_ROOT=/kaggle/input/<repo-dataset>
KAGGLE_TWIN_MANIFEST=/kaggle/input/<calibration>/digital_twin_manifest.json
KAGGLE_GATGRU_CHECKPOINT=/kaggle/input/<model>/gatgru_selected_model_seed_4.pt
```

Các hướng dẫn trên mô tả một giai đoạn cũ; kiểm tra notebook và evidence của từng run trước khi tái lập. Thiết kế lịch sử ở [RL_DESIGN_PLAN.md](../docs/RL_DESIGN_PLAN.md).
