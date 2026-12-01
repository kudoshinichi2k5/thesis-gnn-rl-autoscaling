# E25 — Control-relevant observability audit

## Kết quả định lượng

Fixture dùng cùng history/edges/desired/ready/physical/last/mask và capacity 51.29757. Hidden backlog A/B lần lượt 48.58309/1770.72886. Trong 180 giây, HOLD: -0.00440680/-5.35806246; UP currency: -0.12482785/-5.24438434; UP currency rồi frontend: -0.22551206/-2.56560796. Action ranking vì thế xung đột dù 225D bằng nhau.

Observation hiện nhận completed-work-derived RPS, CPU/resource proxies, latency proxy, replicas và lifecycle state; backlog là state fluid nội bộ và không được expose. Reward dùng queue/backlog và QoS proxy, tạo một biến quyết định không quan sát được.

E09 client-flow extension và E15 history candidates không giải quyết được vì chúng vẫn là output completed-work/history cùng contract; tăng history không khôi phục outstanding work khi hai quá trình có cùng quá khứ quan sát nhưng khác backlog.

Raw native causal telemetry không có trong payload E25: không thể xác nhận request starts, completions, inflight, server/client latency hay queue wait. Do đó mọi estimator outstanding-work hiện tại sẽ là simulator-derived hoặc dựa vào proxy không được xác minh.

## Screening và giới hạn

Đã kiểm tra inventory 160 trace summaries, phân bố 4 họ, và giữ các cross-product 9×2 trong audit schema. Không báo cáo counterfactual native returns vì thiếu event/session rows. Không thay reward, mask, Discrete(21), GAT–GRU hay normalizer.

Kết luận actionable mạnh nhất: thu thập sau này một vector congestion có provenance đầy đủ (request starts, completions, inflight hoặc queue metric), rồi đánh giá matched trên cùng trace/scenario/reset; hiện tại giữ E20.
