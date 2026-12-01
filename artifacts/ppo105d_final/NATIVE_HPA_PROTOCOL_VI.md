# Protocol benchmark native K3s/HPA — chỉ chuẩn bị, chưa chạy

Benchmark phải tách controller theo deployment và workload episode; không chạy HPA, reactive PPO và predictive PPO đồng thời trên cùng deployment.

Mỗi matched episode cần cùng workload seed, initial replicas, capacity profile, cooldown/stabilization/tolerance, duration và clock protocol. Thu thập client p95/error/SLO, throughput, desired/available replicas, CPU/memory/pod-seconds, churn, rejected/projection actions và raw logs.

Chỉ dùng nhãn `HPA-like` cho policy simulator. Không gọi đó là native Kubernetes HPA nếu chưa có K3s evidence. Preflight phải read-only; run thật cần approval riêng, rollback plan và source hashes.

