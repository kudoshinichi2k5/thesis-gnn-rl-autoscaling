# Báo cáo tích hợp bộ V10 sửa Environment

## Kết luận

**NO-GO cho huấn luyện PPO predictive chính thức.** V10 cho thấy đường chạy phần
mềm đã chuyển action thành trạng thái/feature và dự báo GAT-GRU thay đổi theo
lịch sử action. Điều đó chỉ xác nhận wiring và độ nhạy phần mềm; không xác nhận
telemetry mô phỏng cùng contract với dữ liệu train, không chứng minh latency/SLO
counterfactual đúng, và không phải xác nhận fidelity với K3s.

Nguồn V10 được cung cấp ghi nguyên nhân chính là mismatch ngữ nghĩa feature,
không phải bằng chứng reward sai. Vì vậy giữ nguyên transition/reward/action
equations; không sửa để ép kết quả tốt hơn.

## Những gì đã được đưa vào repo

- `modeling-common/rpc_telemetry_collector.py`: collector event-sourced cho các
  simulated RPC có caller/callee được cung cấp rõ ràng. Không tự suy cạnh từ thứ
  tự stage; không tạo memory/network; đánh dấu `gat_input_ready=False`.
- `tests/test_rpc_telemetry_collector.py`: kiểm thử cạnh, latency, cancellation,
  in-flight conservation, window boundary và timestamp sai.
- `research/v10_environment_repair/training_readiness.py`: audit read-only ZIP,
  không trích xuất file và không gọi PPO.
- `research/v10_environment_repair/readiness_v10.json` và
  `feature_contract_audit.csv`: lưu readiness được cung cấp và ma trận provenance
  của đủ 10 node + 3 edge features.

Collector **chưa được nối vào request-stage engine/Kaggle notebook**. Repo hiện
không có đúng package `d1_train_only_v4_replay` được V10 Kaggle notebook yêu cầu,
không có `V10_CLOSED_LOOP_PREFLIGHT.zip`, và operation-stage model không mang
caller/callee event đã xác minh. Nối collector vào hiện trạng hoặc chia đều rate
cho incoming edges sẽ tạo dữ liệu giả.

## Chẩn đoán contract

| Nhóm | Kết quả |
|---|---|
| `rps_in`, delta, per-replica | Simulator đếm invocation đầy đủ; train dùng sampled Jaeger span rate. Chưa có sampling/coverage mapping đã kiểm chứng. |
| p50/p95 node | Simulator dùng queue/demand proxy, không phải span latency distribution. |
| CPU | Cùng đơn vị cores sau chuẩn hóa theo thời gian, nhưng action-conditioned fidelity chưa được kiểm chứng. |
| memory/network | V10 ghi zero sentinel 100%; không phải giá trị đo. |
| replicas | Simulator dùng desired count; cần xác nhận tương đương replica gauge khi có startup/transition. |
| call rate/ratio | Ước lượng từ destination rate chia số incoming edges, không phải edge-attributed RPC count. |
| edge p95 | Proxy latency của destination, không phải upstream client-span p95. |

Chi tiết từng feature nằm trong
[`feature_contract_audit.csv`](../research/v10_environment_repair/feature_contract_audit.csv).

## Xác minh và giới hạn

- Checkpoint được notebook yêu cầu có SHA-256
  `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`; file
  local khớp hash này.
- V10 notebook được cấu hình preflight-only, không gọi `learn()`.
- `readiness_v10.json` báo structural closed loop đã xác nhận nhưng feature
  contract mismatch; edge feature không đổi sau UP ở NHPP/MMPP/ON-OFF trong
  khoảng quan sát nêu trong báo cáo nguồn. Không tự xem đây là bug.
- Đã chạy unit tests local cho collector; đây không phải integration test với
  Kaggle package hay K3s.
- Không có raw V10 archive để tái chạy `training_readiness.py`; JSON nguồn được
  giữ nguyên và script yêu cầu archive một cách tường minh.
- Không chạy PPO hoặc huấn luyện model.

## Blocker trước lần preflight kế tiếp

1. Cung cấp đúng package V10 Kaggle có `package_manifest.json`, để khóa chính xác
   module/version được notebook nạp và chạy differential test.
2. Xác minh sampling/coverage mapping giữa simulator invocation và D1 Jaeger
   spans; không mặc định sampling 10%.
3. Thu caller/callee RPC events từ callsite đã đối chiếu với Online Boutique
   source; chưa suy caller từ stage sequence.
4. Thu/hiệu chỉnh feature memory và network bằng D1 TRAIN với held-out
   development, hoặc chuẩn bị một variant GAT-GRU tương thích với feature contract
   nếu dữ liệu hiện có không hỗ trợ.
5. Xác nhận latency proxy và replica semantics bằng evidence độc lập.
6. Chạy lại paired preflight và audit feature contract. Chỉ cân nhắc PPO sau khi
   blocker đo lường được giải quyết; quyết định hiện tại vẫn **NO-GO**.

Không có CPU speed benchmark hoặc paired differential run được báo cáo ở đây:
source package V10 và archive đầu vào không có trong repo/kit.
