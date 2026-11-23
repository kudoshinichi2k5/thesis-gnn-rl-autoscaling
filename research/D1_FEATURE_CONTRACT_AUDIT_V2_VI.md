# Audit contract D1 TRAIN → GAT–GRU V2

Lệnh chạy:

```powershell
python research/audit_d1_feature_contract_v2.py
python -m unittest -v tests/test_d1_feature_contract_audit_v2.py
```

Contract trong `forecast_data.py` dùng cửa sổ 10 giây. `rps_in` được tạo từ `service_metrics.request_count / 10`; hiệu chỉnh coverage chỉ xảy ra khi caller bật `correct_coverage=True` và có `jaeger_coverage`. Audit không gán `p_sampling=0.1`: bốn run TRAIN được kiểm tra không có khóa sampling/probability rõ ràng trong `meta.json` hoặc `collect_report.json`, nên trạng thái là `unknown`.

Pipeline có 15 node candidates và 4 edge candidates; frozen selected contract hiện hành là 10 node features và 3 edge features (`call_rate`, `call_ratio`, `edge_latency_p95_ms`). Vì vậy audit không coi toàn bộ candidate list là input checkpoint.

CPU, replicas/replicas_desired, memory/network và edge call/latency đều hiện diện trong raw D1 CSV của các run kiểm tra. Điều đó chỉ chứng minh có cột và giá trị, chưa chứng minh simulator tái tạo đúng động lực. `SessionWorkload` operations là response-dependent, không thể dùng thay exogenous arrival trace.

Feature tối thiểu an toàn cho diagnostic hiện tại: `cpu_cores` và `replicas` (kèm trạng thái ready/physical ở lớp simulator). `rps_in`, delta/per-replica và edge rate/ratio bị khóa cho đến khi có bằng chứng sampling/unit bridge; memory/network chỉ được dùng khi giữ giá trị measured, không thay bằng zero sentinel. Frozen GAT–GRU hiện tại không thể nhận feature set rút gọn nếu không có một chu kỳ retraining được phê duyệt.
