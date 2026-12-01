# GD074 — Báo cáo thực thi

## Đã hoàn thành

- Không chạy lại Reactive 65D smoke; đã giữ bằng chứng `results (16).zip` là engineering smoke đã hoàn thành, không phải predictive PPO.
- Xác minh v6 TRAIN ZIP đúng SHA, 11 runs, 234 file hashes và không sealed TEST.
- Chạy pipeline raw D1 TRAIN/VALID: right-aligned 10-second bins, graph order 11 nodes/15 edges, numeric values, `node_mask`, `edge_mask`, provenance và missingness. Không zero-fill missing rows.
- Fit readiness/availability candidate từ 33 TRAIN lifecycle events và đánh giá 17 VALID events. Profile optional đã được tích hợp vào consolidated PPO notebook; fixed simulator benchmark vẫn giữ nguyên.
- Chuẩn bị complete Kaggle retraining notebook với preflight, TRAIN-only scalers, persistence baseline, new checkpoint, VALID evaluation và hash export.

## Kết quả quan trọng

- TRAIN lifecycle: 33 actions, không concurrent actions; support chủ yếu single-service `+1` và bulk `-2`.
- VALID: 17/17 desired→available corroborated ở sampled telemetry, nhưng chỉ một run tương quan.
- Local raw-grid readiness reconstruction: MAE `14.5294 s`; recovered task evidence nêu `3.5294 s` vs pooled `9.4118 s`. Hai kết quả chưa cùng convention vì audit files/scripts recovered không có trong checkout; đã ghi discrepancy thay vì chọn kết quả thuận lợi.
- Raw tensors đã xuất dạng JSONL có mask. `.npz`, scaler và neural fit chưa chạy vì Python hiện tại thiếu `numpy`; Kaggle notebook đã sẵn sàng cho bước này.

## Scientific decision

`NO_GO_FOR_SCIENTIFIC_PPO_105D`.

Readiness delay chỉ là candidate sampled availability parameterization, không phải API ACK/Pod readiness certificate. Không có causal QoS evidence; VALID joint schedule không được dùng để fit interaction model. Contract v2 vẫn không đủ để reuse old checkpoint sau khi thay semantics; new GAT checkpoint phải được train/review riêng trên Kaggle.

## Blocker chính xác

1. Bổ sung/recover các script/evidence `D1_ACTION_RECONCILIATION.json` và `D1_READINESS_TRAIN_FIT_VALID_AUDIT.json` để reconcile action-time/interval convention.
2. Chạy Kaggle runtime có `numpy`, `torch`, `forecast_data.py`, `forecast_torch.py` để tạo NPZ/scalers và train checkpoint mới.
3. Chứng minh service/edge semantics, memory/network action response và out-of-support action policy trước `PREDICTIVE_SMOKE_512`.
