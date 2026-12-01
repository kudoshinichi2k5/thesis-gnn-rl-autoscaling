# Reconciliation readiness — interval-censored, chưa phải physical ACK

## Kết luận

D1 TRAIN ghi nhận 33/33 desired/available corroborated theo lưới quan sát 10 giây. D1 VALID có 17/17 event cùng node metrics, nhưng là một run correlated; `exact_api_ack=false` và `causal_qos_effect=false`. Vì vậy các giá trị hiện tại là first-observed intervals, không phải thời điểm API write, Pod Ready hay Available chính xác.

## Kết quả định lượng đang giữ nguyên

- TRAIN-fit candidate profile được fit từ D1 TRAIN; không fit VALID/TEST.
- VALID evaluation: 17 events, MAE theo convention midpoint hiện tại `14,5294 s`; UP `15,1111 s`, DOWN `13,8750 s`.
- Chênh lệch historical cần reconcile: recovered claim `3,5294 s`, pooled claim `9,4118 s`.
- Không chọn giá trị nhỏ hơn để mở gate. Discrepancy tồn tại vì convention action-time/grid khác nhau và audit/script gốc chưa có trong checkout hiện tại.

## Semantics bắt buộc cho lần đo tiếp theo

Mỗi action phải ghi cùng cả monotonic và UTC cho API request/response; lưới 10 giây chỉ được dùng như interval censoring. Đồng thời ghi `spec.replicas`, `status.readyReplicas`, `status.availableReplicas`, Pod lifecycle conditions/events và clock uncertainty. Báo cáo phải giữ `[lower, upper]`, không thay bằng midpoint khi đánh giá calibration chính.

## Quyết định

Readiness adapter hiện là `candidate_only`; không dùng nó làm physical ACK, không tuyên bố causal readiness QoS và không chuyển scientific PPO gate sang PASS. Minimal experiment và acceptance nằm trong `MEASUREMENT_REQUIRED_VI.md`.
