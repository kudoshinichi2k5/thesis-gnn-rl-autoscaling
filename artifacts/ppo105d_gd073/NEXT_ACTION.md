# NEXT ACTION — GD073

1. Cài/chọn một Kaggle Python runtime có `numpy`, `torch` và source `forecast_torch.py`; không train local.
2. Đưa `d1_train_only_v6_replay.zip` cùng D1 VALID raw package có `capacity_events.jsonl`/source hash vào một versioned input bundle.
3. Chạy builder để tạo raw `18 x 11 x 10` và `18 x 15 x 3` arrays cùng `node_mask`/`edge_mask`; giữ baseline zero-fill của `forecast_data.py` thành nhánh so sánh, không gọi là observation vật lý.
4. Fit scaler/observation-response surrogate trên D1 TRAIN; ghi uncertainty, action support, proposed/applied joint actions và out-of-support.
5. Đánh giá trên D1 VALID độc lập. Nếu dynamic edge identity hoặc memory/network action response vẫn thiếu, giữ `NO_GO` và thực hiện experiment tối thiểu có approval.
6. Chỉ khi parity + action-response gates đạt: train checkpoint GAT-GRU v2 mới trên Kaggle, cập nhật hash vào consolidated PPO 105D notebook, chạy `PREFLIGHT` → 512-step Predictive SMOKE → multi-seed TRAIN/RESUME/EVALUATE.

Không mở sealed TEST và không thay old checkpoint.
