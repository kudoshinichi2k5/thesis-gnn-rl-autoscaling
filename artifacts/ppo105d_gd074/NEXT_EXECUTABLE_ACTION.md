# NEXT EXECUTABLE ACTION

Trên Kaggle, attach:

- v6 D1 TRAIN ZIP SHA `2d7dff...3456b`;
- D1 VALID evidence run `2d98c92cf406e07a4533` và action schedule/source hash;
- complete notebook `GATGRU10X3_FEATURE_CONTRACT_V02_COMPLETE_RETRAIN_KAGGLE.ipynb`;
- `forecast_data.py`, `forecast_torch.py`, graph metadata và contract.

Chạy theo thứ tự:

1. `PREFLIGHT`: kiểm tra bundle, masks, graph order, split policy và hashes.
2. Tạo complete windows, fit scalers TRAIN-only, báo persistence baseline.
3. `TRAIN`: tạo checkpoint GAT-GRU v2 mới; không load checkpoint cũ.
4. `EVALUATE`: đánh giá VALID một lần, xuất uncertainty/coverage.
5. Chỉ khi sensor/action gates đạt mới cập nhật hash vào PPO notebook và chạy `PREFLIGHT` → `PREDICTIVE_SMOKE_512` → TRAIN/RESUME/EVALUATE.

Không mở sealed TEST, không train local, không mutate cluster.
