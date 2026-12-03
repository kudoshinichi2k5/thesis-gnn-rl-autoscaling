# E23-Q01 — qualification nhỏ nhất

Arm đầu tiên duy nhất: NHPP, seed `220100`, load `0.5`, cấu hình `(frontend,currencyservice)=(1,1)`, duration 900 s, warmup 300 s, measurement `[300,900)`, arrival-stop 900 s, drain 120 s. Dùng trace đăng ký sẵn, không tạo seed thuận lợi. Giữ các service khác ở baseline snapshot; Redis luôn 1. Thứ tự arm bị khóa trong manifest và không tự mở rộng.

Safety gates: HTTP error fraction >5% trên cửa sổ 30 s có ít nhất 100 request; p95 >5.000 ms hai cửa sổ; scheduler p99 vượt giới hạn; dropped arrival; stale telemetry >10 s; node NotReady/OOM/restart mới; mất heartbeat; resource occupancy vượt proof; readiness hoặc stabilization thất bại. Dừng workload theo process group, xác nhận process chết, restore Deployment bằng UID/resourceVersion precondition, chờ stable và ghi journal. Restore uncertainty khóa campaign.

Tiếp tục sang block bracket chỉ khi arm hợp lệ không censor/acquisition failure, trace/session/HTTP counters đầy đủ, baseline restore PASS và có ít nhất một dấu hiệu demand gần vùng quan tâm. Qualification một mình không chứng minh saturation. Nếu throughput tăng theo offered load, không có backlog/latency growth hoặc resource headroom còn lớn, đánh dấu `UNDERLOAD` và cần mức load kế tiếp chỉ sau authorization. Nếu completion plateau với offered tăng ≥20% nhưng tăng ≤5%, đồng thời backlog/inflight hoặc latency tăng và telemetry đầy đủ, đánh dấu `SATURATION_CANDIDATE`; cần seed/block xác nhận. Nếu dữ liệu không đủ hoặc mâu thuẫn, `NOT_IDENTIFIED`, không chạy 32 arm tự động.

Reference design E22 32 arm/8 block vẫn giữ nguyên trong `REGISTRATION`; E23 chỉ chuẩn bị một qualification arm trước, không xóa replication hay Pareto seed. Không coi một arm hoặc hai load level là CI hay physical capacity.
