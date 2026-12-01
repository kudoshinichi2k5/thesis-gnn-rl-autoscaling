# D1 GAT–GRU train/serve bridge — bản sửa toán học và an toàn

**Trạng thái:** SỬA CODE + TESTS PASS, **KHÔNG PHẢI** chứng nhận parity. Không chứa notebook training, không retrain DL/PPO.

## Đã kiểm chứng trên D1 TRAIN

- GAT–GRU input frozen: node 10 features, edge 3 features; 18 bins × 10 s; forecast 6 bins, 2 targets.
- `forecast_data.build_run_arrays(correct_coverage=False)` đặt `rps_in = service_metrics.request_count / 10` và `call_rate = edge_metrics.call_count / 10`. Đây là **observed Jaeger spans**, không phải tổng toàn bộ traffic.
- Istio YAML và D1 metadata cấu hình 10% sampling; không chứng minh effective sampling của mọi service hoặc mỗi span là 10%.
- Run D1 TRAIN pareto `294e916740b8975d3498`: tổng frontend spans=16.390; client_windows tổng arrival_count=104.829; ratio thô 15,6%. Tỷ lệ này không phải sampling probability và hai khái niệm có thể khác định nghĩa.
- D1 uses `replicas = kube_deployment_status_replicas_available`; `replicas_desired` là một gauge khác. Notebook RL khôi phục trước đây dùng `desired`, cần dùng `ready` cho GAT input. Đã sửa trong **bản notebook nội bộ đang staging**, chưa bàn giao training.
- Trên 61 window D1 TRAIN, zero memory/network thay vì số liệu thật làm prediction shift trung bình **6,359 RPS** và **0,0460 CPU cores**. Đây chỉ là sensitivity **giữa hai predictions**, không phải forecast MAE/validation.

## Patch đã sửa

1. **Bỏ hệ số sampling mặc định** `c_op_global=0.12527599`, `p_hop=0.10`. Không tự nhân 10% khi không có chứng cứ thực nghiệm.
2. `source_units='sampled'`: phải khai báo tường minh; giữ nguyên dữ liệu D1 đã ở miền observed span; scaler vẫn do checkpoint xử lý đúng một lần.
3. Không khai báo `source_units` hoặc truyền `source_units='operational'`: **fail-closed**. Nếu cần sensitivity diagnostic, dùng chính xác `'operational_diagnostic'` với cả hai hệ số được khai báo tường minh; provenance luôn `training_parity_verified=false`. **Không dùng nguồn này cho PPO chính thức.**
4. Tính lại `call_ratio = sampled call_rate / sampled caller rps` cho mỗi edge và `rps_per_replica = sampled rps / available replicas`. Bản cũ nhân tỷ lệ khác nhau vào numerator/denominator nhưng giữ nguyên ratio: sai theo định nghĩa `forecast_data.py`.
5. Cảnh báo rõ: module này **không làm xuất hiện** memory/network/latency/RPC events và **không thể** sửa V10 Env chỉ bằng việc copy adapter.

## Kiểm thử

- `python -m unittest discover -s tests -v` : 10/10 PASS, không cần pytest.
- `python -m pytest -q tests/test_gatgru_measurement_adapter.py tests/test_d1_rate_bridge.py`: 22/22 PASS tại môi trường thực thi đã kiểm thử.
- Frozen checkpoint SHA `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c` load được. `predict_twin(source_units='sampled')` == `predict(...)` trên D1 TRAIN input thật, output `(1,6,11,2)`; implicit `operational` bị từ chối.
- Chi tiết: `D1_TRAIN_FROZEN_SENSITIVITY.json`.

## Áp dụng bản sửa nếu repo source chưa thay đổi

```powershell
python apply_to_repo.py --repo "D:\School\HK7\thesis-gnn-rl-autoscaling"
# Chỉ nếu toàn bộ MATCH_ORIGINAL hoặc ALREADY_PATCHED:
python apply_to_repo.py --repo "D:\School\HK7\thesis-gnn-rl-autoscaling" --apply
```

Script **dry-run mặc định**, kiểm tra SHA của `gatgru_measurement_adapter.py` và test file cũ, không ghi đè changes lạ. Khi apply, lưu backup trước khi ghi; test `test_d1_rate_bridge.py` thêm mới. Nếu `SHA_MISMATCH` phải dừng để merge thủ công, tuyệt đối không override.

Sau khi apply:
```powershell
python -m unittest discover -s tests -p test_d1_rate_bridge.py -v
```

## Blocker chính vẫn còn

`SimulatedGATGRUHistory` trong notebook đang dùng synthesized full invocation RPS, proxy service/edge latency và memory/network zero. **Notebook hiện tại gọi `GATGRUPredictor.predict()` trực tiếp**, nên chỉ thay `gatgru_measurement_adapter.py` **KHÔNG THAY ĐỔI hành vi PPO**. Cần xây observer / emission model theo đúng D1 TRAIN measurement process, hoặc chốt tập feature mới nếu thiếu dữ liệu. Không thể gán `training_allowed=true` từ pass của bộ test này.

**Bước tiếp theo:** thực hiện sửa phần tạo observation trong notebook và simulator theo một phương pháp có dữ liệu TRAIN support, xác thực input domain trên VAL. Giữ DL frozen trong lúc tích hợp; chỉ cân nhắc fine-tune một biến thể nếu full 10+3 contract không khả thi. Không tập trung vào thưởng PPO/hyperparameters lúc này.
