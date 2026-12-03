# E21-P03 — Thiết kế nhận dạng vật lý, chưa thực thi

Mục tiêu là nhận dạng throughput plateau, tương tác F×C và bottleneck migration; không đánh giá reward PPO. Bốn cấu hình (1,1), (2,1), (1,2), (2,2) là HOLD ổn định sau khởi tạo. Các service khác giữ cùng replica vector đã chụp và khóa; vẫn giữ phạm vi điều khiển đủ 10 service. Redis giữ một replica. Không áp dụng budget 18 của simulator cho cluster thật khi chưa có capacity proof CPU/memory/placement.

`prepare_campaign.py` đã tạo 32 arm: 2 family × 2 seed × 2 load level × 4 cấu hình. Đây là mức khởi đầu có replication và load contrast, không phải chứng minh đủ power. Tám arm đơn thuần chỉ một trace/family và một mức tải không phân biệt plateau với underload, cũng không ước lượng biến thiên run. Hai seed hiện vẫn ít cho CI. Hai load multiplier 0.5/1.0 là mức đăng ký dự kiến, chưa có chứng minh an toàn hay đủ gây saturation. Chỉ mở rộng mức tải khi cả safety envelope và authorized manifest cho phép; không tăng tải tự động để tìm plateau.

Mỗi block dùng đúng arrival trace hash, seed, workload composition và duration 900s; thứ tự bốn cấu hình được random bằng seed 20261127. Các block cùng seed ở hai load level không độc lập. Chạy warm/stable tối thiểu 300s rồi phân tích [300,900); nếu readiness không ổn định đủ 60s hoặc còn pending/terminating thì arm không hợp lệ, không tự dời cửa sổ sau khi xem kết quả. CPU phải tách app/sidecar; ghi offered sessions, client HTTP starts/completions/error/timeout/censored, CPU/throttle, endpoint mix, request/limit, desired/ready/available/physical, Pod UID, node placement và observation clock bounds. Jaeger là mẫu spans, không thay thế start/completion counters.

Tiêu chí khóa trước đo: hash trace khớp 4/4 arm, initial state ngoài F/C giống nhau, không HPA/controller cạnh tranh, không còn process tải arm trước, không lost receipt, clock uncertainty ≤100ms; nếu vi phạm thì block không dùng cho causal contrast. Safety đề xuất: dừng khi HTTP errors >5% trên cửa sổ 30s có ≥100 request hoặc p95>5000ms hai cửa sổ liên tiếp; dừng ngay khi node NotReady, OOM/restart mới, telemetry stale>10s, workload heartbeat mất, hoặc physical occupancy vượt proof. Đây là ngưỡng đăng ký đề xuất, không lấy từ kết quả và chưa được quyền chạy.

Phân tích paired theo block: main effects F|C=1, F|C=2, C|F=1, C|F=2 và interaction y22−y21−y12+y11 cho completion throughput, p95, errors. Báo client starts/completions riêng: bằng nhau ở steady không chứng minh headroom. Gọi saturation candidate chỉ nếu tăng offered ≥20% nhưng completion tăng ≤5%, cùng backlog/inflight hoặc latency tăng và đủ demand; xác nhận qua seed lặp, không dựa CPU limit ngoại suy. Sai khác >10% của normalized per-replica throughput là tín hiệu chống giả thuyết tuyến tính, không tự động sửa simulator. Không bootstrap request như independent run; với 2 seed báo từng block/range, chưa công bố CI population. Thêm seed nếu interaction đổi dấu hoặc effect gần ngưỡng 10%; không bỏ Pareto khó.

Factorial static không nhận dạng startup/drain. Chỉ sau khi static chỉ ra bottleneck/interactions mới thêm matched temporal block: HOLD, F-UP, C-UP, F→C với 30s spacing, C→F với 30s spacing, cùng (1,1) ban đầu. Joint timing chỉ cần nếu câu hỏi là scheduling contention, không phải mở action space PPO. DOWN dùng baseline (2,2), đối chứng HOLD và từng DOWN; thu ACK/Ready/delete/termination/inflight riêng. Chưa phát sinh các arm bổ sung trong manifest để tránh tuyên bố quyền thực thi.

Rollback cần chụp baseline Deployment UID, resourceVersion, replicas và controller state trước arm. Khi abort: ngừng đúng process-group workload theo run receipt, xác nhận không còn phát tải, restore từng Deployment về baseline với precondition UID/resourceVersion, chờ physical/ready ổn định, ghi journal và kết quả. Nếu trạng thái process hoặc mutation không chắc chắn: đánh dấu STOP_UNCERTAIN/RESTORE_UNCERTAIN, khóa campaign, không tiếp tục arm sau. Không dùng lệnh kill/scale rộng. Snapshot có stale resourceVersion phải được reconcile, không ghi đè cấu hình ngoài campaign.

## Lệnh offline đã kiểm tra

```text
python prepare_campaign.py
python analyze_factorial.py --self-test
python analyze_factorial.py --input measured_block_summary.csv --out factorial_effects.json
```

`source/` chứa adapter và arrival generator đúng repo. Không có network/live call trong hai script. `E21-P02_dry_run.json` ghi 32 arm, 8 block, tổng 28.800s (8h) chưa kể initialization/recovery. Dry run tạo trace kế hoạch, không tạo traffic.

## Tương thích collector và blocker chính xác

Collector `research/d3/d3_prospective_collection.py` chỉ nhận P0/P1 pair INTERVENTION/MATCHED_HOLD cùng initial vector và live placement-service frontend/recommendationservice. `continuous_intervention.py` v5 chỉ đăng ký frontend four-arm MMPP. Không đưa factorial CSV mới vào một trong hai rồi gọi --execute: schema và semantics không tương thích. Tái sử dụng d3_locust_adapter, raw client logger và telemetry collector, nhưng cần adapter orchestration factorial có admission/rollback trên từng cấu hình; chưa triển khai và chưa test live runner.

Vì vậy campaign đã có executable registration/analysis/dry-run nhưng **chưa có executor live đã kiểm chứng**. Blocker nhỏ nhất cho triển khai là bổ sung adapter factorial vào orchestration hiện có, mock-test failure/restore, xác minh capacity proof/readiness và được người dùng cho phép. Không đưa lệnh live giả có vẻ chạy được. Lệnh preflight của collector hiện hữu chỉ được chạy sau authorization và xác minh đúng context/namespace; không chạy trong E21 này.
