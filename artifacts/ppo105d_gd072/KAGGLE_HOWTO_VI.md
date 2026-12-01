# Hướng dẫn Kaggle — GAT-GRU v2

1. Tạo một Kaggle Dataset version duy nhất gồm `feature_contract_v02.json`, `train_valid_v02.npz`, `graph_metadata.json`, `v02_training_manifest.json` và source `forecast_torch.py` tương thích.
2. Manifest phải chứa SHA-256 của ba input chính và chính sách `sealed_test_used=false`.
3. Mở `GATGRU10X3_FEATURE_CONTRACT_V02_RETRAIN_KAGGLE.ipynb`; giữ `EXECUTE=False` để preflight.
4. Chỉ chuyển `EXECUTE=True` sau khi bundle đã có paired D1 TRAIN/VALID tensor thật và gate scientific đã được review. Notebook fit scaler trên TRAIN, đánh giá VALID và lưu `gatgru_v02_new.pt`.
5. Không attach hoặc load checkpoint v1 cũ; không chạy sealed TEST; không chạy PPO 105D trong notebook retrain.
6. Sau khi checkpoint mới được review, cập nhật manifest/hash vào notebook PPO chính rồi chạy `PREFLIGHT`, sau đó mới xét `SMOKE`/`TRAIN`.

Notebook không coi tensor synthetic hoặc simulator-only là bằng chứng parity.
