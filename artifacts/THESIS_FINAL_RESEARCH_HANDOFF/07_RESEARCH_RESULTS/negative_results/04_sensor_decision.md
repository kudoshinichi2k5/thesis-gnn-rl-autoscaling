# Quyết định sensor 105D

## NO_GO

Không thể chứng nhận observer 10 node + 3 edge từ input hiện có. D1 dùng sampled Jaeger service/edge spans; simulator chỉ có stage events, thiếu dynamic caller-callee identity, edge latency, memory/network response dưới action. Audit lịch sử ghi 0/3150 attributed edge rows ở cả TRAIN và VALID.

Không tạo `certified_gatgru_history.py`, `sensor_parity_manifest.json` hoặc `sensor_parity_evidence.npz` với Boolean PASS giả. Không suy ra sampling probability từ cấu hình 10%, không điền zero/persistence để giả parity.

## Experiment tối thiểu tiếp theo

Trên một lần đo TRAIN và một lần VALID độc lập, instrument sidecar/collector tại node-app và các service scalable để ghi: trace-id + caller/callee span identity, Jaeger sampled server/edge spans, CPU trailing 40s, memory bytes, RX/TX bytes, available replicas và timestamps controller/collector. Bin phải right-aligned 10s, giữ raw provenance và SHA. Chạy một cặp HOLD/scale-up nhỏ đã được phê duyệt, đủ cửa sổ trước/trong/sau để kiểm tra action-conditioned lineage. Reject nếu bất kỳ 13 kênh nào không có identity/time support hoặc paired VALID prediction drift không thể tái lập.
