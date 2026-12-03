# Exact next external action

Thu một matched HOLD/control experiment duy nhất trên cùng release và workload.
Raw output bắt buộc gồm action admission/API ACK, Pod Ready, desired/available/
terminating replicas, client request/window IDs, p95, throughput, errors,
Prometheus CPU/memory/network và cross-VM clock bound.

Không cần retrain GAT-GRU và không được chạy local PPO. Sau khi xuất raw
JSONL/CSV, tạo manifest v3 với SHA256, chạy gate v3, rồi quyết định có mở
scientific PPO training hay vẫn `NO_GO`.
