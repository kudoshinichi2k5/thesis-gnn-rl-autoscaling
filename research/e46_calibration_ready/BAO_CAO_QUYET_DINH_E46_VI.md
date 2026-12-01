# E46 — Calibration readiness bounded pilot

## Quyết định

**NOT_READY_FOR_LIVE_PILOT.** E46 đã đóng băng thiết kế Pareto bốn arm counterbalanced và xác minh production path offline, nhưng chưa thể đóng các live gates còn thiếu. Không launch workload, không scale deployment, không sửa HPA, không PPO/checkpoint/GAT–GRU và không sealed TEST.

## Preflight E24 được tái sử dụng

Snapshot E24 xác nhận đúng thesis namespace `online-boutique`, K3s `v1.34.9+k3s1`, 11 Deployments, 13 namespace Pods, 19 cluster Pods, 3 Ready nodes, không HPA và application Pods Ready/Running. Đây là offline snapshot, không phải live current state. Resource admission vẫn bị chặn vì ba kube-system containers thiếu CPU/memory requests.

E46 thử đúng thesis SSH path `ubuntu@192.168.120.242` với key `~/.ssh/kltn_autoscaling`, BatchMode, StrictHostKeyChecking và timeout 5 s. Kết quả hiện tại là Permission denied (identity file không accessible và SSH không kết nối). Không dùng WSL localhost kubeconfig hoặc AKS/EKS context. Vì vậy Prometheus identity, freshness, coverage, clock alignment và endpoint identity vẫn `BLOCKED_NOT_VERIFIED`.

## Thiết kế đã freeze

Chọn Pareto vì E42–E44 đã ghi nhận discrepancy 500 ms rõ nhất. Trace SHA và seed được lấy từ E24 registration: Pareto seed 220100, load 0.5, cùng initial state frontend=1, currencyservice=1, 900 s run, 300 s warmup, 120 s drain. Hai block counterbalance thứ tự HOLD→UP và UP→HOLD; mỗi block phải restore cùng initial state trước arm tiếp theo. Không có arm nào được coi là đã chạy.

## Accounting E45

Kết quả phải dùng operation-start cohort: violation `latency_ms > 500`, errors theo HTTP/transport, unresolved theo censoring hoặc thiếu end timestamp; không impute unresolved. Ghi CPU-request core-seconds, available replicas, action API ACK, first Pod Ready, last-not-ready, rollback/restore và workload/trace identity trong cùng clock domain. Đây là contract được đóng băng trong manifest; chưa có outcome mới.

## Regression và production path

E24 recorded evidence reports 41 tests pass. Current interpreter rerun được 35 supported E24 tests pass; full discovery dừng ở comparator vì môi trường hiện tại thiếu `numpy` (không phải lỗi production path). `campaign_executor.py`, measurement path và E24 production-contract tests được giữ nguyên; không rebuild collection system. Exact commands được lưu nhưng không thực thi.

## Blockers trước live authorization

1. Khôi phục VPN/SSH đến node-app và chạy lại read-only `sudo k3s kubectl` trên đúng thesis path.
2. Xác minh Prometheus endpoint identity, timestamp freshness, required series coverage và endpoint/workload identity.
3. Đóng resource admission hoặc ghi nhận explicit approved exception cho ba kube-system containers thiếu requests.
4. Chỉ sau khi các gate trên PASS mới ký authorization và chạy từng arm; rollback/restore phải được chứng minh ở mỗi arm.

E46 không kết luận PPO readiness hay environment correction. Đây chỉ là bounded calibration readiness package.
