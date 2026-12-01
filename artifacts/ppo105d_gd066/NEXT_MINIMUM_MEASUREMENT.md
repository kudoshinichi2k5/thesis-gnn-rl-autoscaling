# Bước đo tối thiểu tiếp theo

Chỉ cần một targeted observer measurement, không mở lại D0/D1/D2/D3:

1. Read-only snapshot từ đúng collector/Prometheus/Jaeger trên một TRAIN window và một VALID window độc lập: trace-id, caller/callee span identity, sampled server/edge spans, CPU trailing 40s, memory working-set bytes, eth0 RX/TX rates, và `kube_deployment_status_replicas_available`, tất cả có timestamp raw.
2. Giữ right-aligned 10s bins, preserve missingness, source hashes và clock lineage; không dùng configured sampling percentage làm correction.
3. Nếu cần action dependence, chỉ sau explicit approval chạy một cặp HOLD/scale-up nhỏ trên một service đã chọn, ghi cửa sổ trước/trong/sau và lifecycle timestamps; đây là potential future intervention, chưa được thực hiện.
4. Accept chỉ khi cả 13 feature có identity/unit/window support, TRAIN calibration tách khỏi VALID audit, và frozen prediction drift/replay được tái lập. Nếu thiếu bất kỳ edge identity hoặc memory/network response nào thì giữ NO_GO.

Cluster resource capacity hiện vẫn cần một lệnh read-only do user/operator chạy khi được phép; không suy ra pod budget từ simulator.
