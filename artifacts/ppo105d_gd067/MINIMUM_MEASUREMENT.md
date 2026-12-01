# Đo lường tối thiểu còn thiếu

1. Đọc read-only từ một collector trên node-app và các service: trace-id, parent span-id, caller/callee service, sampled server/edge span start/end, sampling metadata; không suy ra sampling probability.
2. Đọc Prometheus cùng clock: CPU trailing 40s, `container_memory_working_set_bytes`, eth0 RX/TX rates, và `kube_deployment_status_replicas_available`; giữ raw timestamps và missingness.
3. Ghép right-aligned 10s bins cho một TRAIN run và một VALID run độc lập; giữ execution/run ID, source SHA và clock lineage.
4. Nếu cần action dependence, đề xuất một cặp HOLD/scale-up nhỏ cho một service/edge cụ thể để operator phê duyệt; không tự chạy intervention/D3.
5. Chỉ mở lại gate nếu đủ 13 kênh, có caller identity và action-conditioned response, TRAIN-fit tách khỏi VALID audit, cùng forecast drift/persistence replay tái lập được.
