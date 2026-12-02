# Notebooks

```text
notebooks/
├── dataset/       # phân tích workload và chất lượng telemetry
├── gatgru/        # GAT-GRU final và ablation
├── gatlstm/       # baseline graph recurrent
├── lstm/          # baseline temporal
├── gru/           # baseline temporal
├── comparison/    # so sánh dự báo trên frozen split
├── dynamics/      # hiệu chỉnh Digital Twin và phân tích action dynamics
├── deployment_evaluation/  # so sánh HPA và autoscaler trên cùng trace
└── rl/            # Digital Twin + PPO trên Kaggle
```

`deployment_evaluation/` đọc kết quả kiểm tra ngắn trong `dataset/raw-eval/` (do `autoscaler/scripts/run-comparison.sh` tạo), không đọc `dataset/raw/`.

Các notebook forecast đọc raw runs từ `dataset/raw/` và frozen split từ `dataset/splits.json`. Derived preprocessing cache và output của notebook baseline nằm trong `dataset/processed/<model>/`; checkpoint, prediction và metrics của các experiment có version nằm trong `artifacts/<model>/`.

**Notebook PPO hiện hành cho nghiên cứu mô phỏng:** [E80_SINGLE_PREDICTIVE_CRITIC_REUSE_491520.ipynb](rl/E80_SINGLE_PREDICTIVE_CRITIC_REUSE_491520.ipynb). Đây là E80 Predictive PPO chạy đơn với seed 2028 và 491.520 bước, không phải notebook đối chiếu R38 ba seed hay cấu hình triển khai lên cụm.

Các notebook [105D](rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb), [V4.2 mixed reset](rl/GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb) và [bản lưu upstream](rl/archive/train_ppo_kaggle_4ba6f4e.ipynb) là bản lịch sử. Giữ nguyên đường dẫn cũ để các hồ sơ và script tái lập vẫn tìm được đúng nguồn. Các hướng dẫn bên dưới mô tả cấu hình lịch sử.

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

Để tái lập notebook RL lịch sử trên Kaggle, cần attach repo, dataset calibration và checkpoint
`gatgru_selected_model_seed_4.pt`. Có thể override bằng:

```dotenv
KAGGLE_REPO_ROOT=/kaggle/input/<repo-dataset>
KAGGLE_TWIN_MANIFEST=/kaggle/input/<calibration>/digital_twin_manifest.json
KAGGLE_GATGRU_CHECKPOINT=/kaggle/input/<model>/gatgru_selected_model_seed_4.pt
```

Các hướng dẫn trên mô tả một giai đoạn cũ; kiểm tra notebook và evidence của từng run trước khi tái lập. Thiết kế lịch sử ở [RL_DESIGN_PLAN.md](../docs/RL_DESIGN_PLAN.md).
