# GD075 — Báo cáo bridge GAT–GRU v01 → PPO 105D

## Phạm vi đã thực hiện

- Đóng băng interface thực tế của checkpoint `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`.
- Xác nhận input `18×11×10`, `18×15×3`, output `6×11×2`; PPO lấy horizon +30/+60 cho 10 service, tổng 40 forecast dimensions.
- Ghi lại graph order, channel units, sampled Jaeger semantics, scaler D0, transform, zero-fill/ffill convention và giới hạn leakage trong `authoritative_gatgru_interface.json`.
- Thêm `RealV01ObservationBridge` để kiểm tra tensor đã preprocessing với cùng order/shape và không refit scaler.
- Thêm `FrozenV01ObservationBridge` cho simulator snapshot: timestamp 10 giây, reset, action history, lifecycle/resource proxy, missingness và provenance.
- Thêm `admit_joint_action` với capacity profile cấu hình được; mọi projection/rejection được log theo service và nguyên nhân.

## Kết quả phần mềm

Bridge bảo vệ được các invariant sau: không swap node/edge, không nhận timestamp nhảy hoặc tương lai, không trộn cửa sổ qua reset, không dùng static graph để suy ra caller/callee, và không gọi missing channel là physical zero.

Nhánh `engineering_window()` dùng `imputed_model_only` cho latency, memory, network và edge khi simulator không cung cấp measurement. Nhánh `scientific_window()` từ chối các cửa sổ đó. Vì vậy đây là đường chạy engineering có nhãn, không phải parity certificate.

## Bằng chứng real/simulator

Real D1 TRAIN/VALID và readiness/action reconciliation của GD074 được tái sử dụng, không rebuild. D1 VALID vẫn là một run correlated; readiness discrepancy `14.5294s` so với `3.5294s/9.4118s` chưa được chọn giá trị thuận lợi.

Simulator hiện có `ready`, `desired`, `physical`, CPU accounting và service-hop invocation counters. Nó không có Jaeger sampled server spans, Prometheus working-set/network counters, hoặc dynamic caller/callee edge identity trong snapshot. Do đó chưa có forecast-shift/uncertainty evidence đủ cho scientific gate.

## Quyết định

- `ENGINEERING_105D_SMOKE_READY`: `NOT_RUN` — code/preflight đã chuẩn bị, nhưng runtime Kaggle có checkpoint và dependencies chưa được chạy trong session này.
- `SCIENTIFIC_PRIMARY_105D_GO`: `FAIL`.
- `PPO_105D_TRAINING_AUTHORIZED`: `NO`.

Blocker chính xác: cần một matched intervention có cùng action/timestamp với Prometheus memory/network, Jaeger dynamic edge identity và edge latency; acceptance là 18 bins × 11 nodes × 10 features và 15 edges × 3 features có provenance cùng semantics, sau đó forecast shift trên D1 VALID không vượt TRAIN reference error trong action domain đã predeclare.

