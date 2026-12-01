# R30-R1 — báo cáo quyết định điều hành (30-11-2026 ICT)

## Quyết định

- **GO cho kiểm tra chỉ đọc và tiếp tục kỹ thuật offline.** Đã kết nối qua WSL SSH agent đến node-app `192.168.120.242`, node-observability `192.168.120.137` và node-loadgen `192.168.120.235`, xác minh hostname và strict host key. Cluster context là `default`; namespace `online-boutique` UID `61d42d55-68d5-4c9b-9aaa-6ff803dd18f4`.
- **NO-GO cho Q workload:** Q có hai HOLD candidate, chưa được owner duyệt; resource admission còn ba Pod kube-system thiếu request rõ ràng, giới hạn an toàn/chênh lệch đồng hồ chưa đăng ký, chưa chứng minh workload bridge và telemetry đầy đủ trong đường chạy mới. Không có workload hoặc scale write.
- **NO-GO cho I/V, PPO, điều khiển active, và kết luận môi trường vật lý hợp lệ.** I/V chưa đăng ký action cụ thể; R30 vẫn giữ quyết định chọn model cho researcher.

## Preflight vật lý hiện hành

Snapshot Kubernetes nằm trong `current_preflight/`, gồm nodes, toàn Pod mọi namespace, deployments, HPA, quota, limit, service và receipts. Ba node Ready theo snapshot, allocatable CPU lần lượt 2/4/4 cores. Mười service điều khiển có vector replica theo `registration/Q_HOLD_ONLY_DRAFT.json`: frontend1, ad1, cart2, checkout1, currency1, email1, payment1, productcatalog2, recommendation1, shipping1; Redis1 cố định. 11 deployments có Ready và Available bằng desired; 13 application Pods Running; HPA trong namespace bằng 0. Điều này là ảnh chụp tức thời, chưa chứng minh controller ownership liên tục hoặc Pod lifecycle khi scale.

Request occupancy hiện biết tại node-app / worker-1 / worker-2 là 0.4 / 1.25 / 1.87 cores, tương ứng 396 / 1536 / 2504 MiB; đây là **cận dưới**, không phải free headroom, vì ba Pod kube-system không khai báo đủ request. Từng Pod UID/request và lý do thiếu nằm trong `registration/POD_EFFECTIVE_REQUESTS_CURRENT.csv`. Lõi E24 admission được tái sử dụng và bổ sung công thức native sidecar `restartPolicy: Always`; vẫn fail-closed với request thiếu. Không gán zero cho Pod thiếu request. Quota/limit và placement constraints lưu trong raw JSON để xét khi hoàn chỉnh registration.

Prometheus trên node-observability trả lời `/-/ready`, build `2.54.1`. Collector E24 query 25 loại, 21 có series trong cửa sổ 60 giây; thiếu Istio request counter/latency bucket và node-exporter CPU/memory. Có app-container CPU counters, throttling, KSM requests/limits/replica/Pod status; source sample age và raw series ở `current_preflight/prometheus_coverage.json` và `prometheus_range_raw.json`. Ở lần đo, cAdvisor CPU sample khoảng 20–25 giây tuổi, không đạt ngưỡng 10 giây lịch sử của E24; KSM gần mới hơn. Không chuyển thiếu metric thành số không. Cần xác định các nguồn HTTP/edge thay thế và điều kiện freshness được owner duyệt.

Loadgen SSH host hiện hành là `node-loadgen`; `/home/ubuntu/load-testing` và `.venv/bin/locust` tồn tại. Hash `d3_remote_runner.py`, `d3_locust_adapter.py`, `arrival_models.py` khớp local; `locustfile.py` trên VM **khác** local, xem `loadgen_readonly.json`. Chưa chạy workload, chưa chứng minh client operation logs live. Nhiều lần đọc giờ ba host qua SSH có các khoảng offset chồng lấn nhưng rộng khoảng 0.4–0.5 giây ở lượt RTT thấp nhất; đây là phép đo thô qua SSH/WSL, không phải hiệu chuẩn đủ cho action timing 100 ms. Clock giữa driver, node-app và Prometheus cần đo theo nguồn triển khai thực tế.

## Triển khai offline và giới hạn

`integrated_pipeline.py` gọi trực tiếp E24 `campaign_executor.py` cho snapshot/admission, optimistic UID/resourceVersion scale, process custody và receipt; dùng E45 `slo_accounting.py` cho operation-start cohort. R30 bổ sung full 11-service allocation, trace bytes/event hash/identity, authorization gắn manifest/cluster/namespace/arm/mutation/expiry/nonce, action sau driver origin, deadline, append-only journal và xử lý stop/restore riêng. Q HOLD không gọi API scale. `readonly_preflight.py` và `telemetry_preflight.py` tái sử dụng command/measurement path, không có network khi import. Nguồn cũ không sửa. Đây là **software integration chưa chạy live**; E24 local WSL backend chưa chứng minh có Locust tại chỗ và không thay thế D3 remote runner hiện có. Việc nối remote runner cần ownership/stop reconciliation và source parity trước live. Mock test không chứng minh backend thực hoặc safety đủ để chạy.

`registration.py` tạo Q hai HOLD candidates NHPP seed 220100 ở multiplier 0.5 và 1 từ trace E24 đã lưu, hash file/event/identity cụ thể, baseline hiện hành, node occupancy và trường null cần bổ sung. Hai multiplier là candidate bracket, chưa được chứng minh là low/near-capacity. `status=DRAFT_BLOCKED`; không thể dùng với CLI execute. `I_V_REGISTRATION_SCHEMA.json` chỉ có contract tương lai sau Q, không tự tiến hành. Lịch sử D1 TRAIN có 33 lệnh, chỉ 5/10 service nhận intervention, không có isolated -1; D2/v5/D3 chưa audit receipt trực tiếp trong lượt này và ghi UNKNOWN. Không chọn arm theo hành vi PPO.

## Blocker và bước owner cần quyết định

1. Xác nhận xử lý ba Pod kube-system request chưa khai báo hoặc chấp nhận chính sách admission khác có chứng minh, không tự mặc định free capacity.
2. Chốt Q ceiling cho errors, p95, unresolved, client lag, concurrency, telemetry age, clock tolerance, timeout, drain/washout và budget; kiểm tra nguồn HTTP/edge và workload process custody. Gắn mọi ngưỡng vào manifest đã hash.
3. Duyệt scope Q HOLD-only chính xác sau khi các mục trên đóng; quyền Q không suy ra quyền I/V. Chưa đề nghị chạy Q với bản `DRAFT_BLOCKED`.

Các tệp raw snapshot và provenance được đóng gói dưới 20 MiB. Không chứa private key, kubeconfig, token hay secret value. Không truy cập sealed D1 TEST.
