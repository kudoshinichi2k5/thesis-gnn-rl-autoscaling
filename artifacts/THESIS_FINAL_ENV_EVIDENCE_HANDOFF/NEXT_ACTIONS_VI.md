# Việc còn lại tối thiểu

1. Ghi nhận chấp thuận rõ ràng rằng luận văn đánh giá action scope `Discrete(21)` hiện tại, hoặc phê duyệt riêng việc đổi action space. Không tự đổi action space.
2. Freeze source notebook, calibration, checkpoint, protocol và seed list `2026/2027/2028`. Sau freeze mới chạy multi-seed final simulation; không dùng sealed TEST trước đó.
3. Khi có quyền truy cập đúng cluster, chạy read-only preflight rồi xin phê duyệt riêng trước mọi workload/replica/HPA mutation. Nếu được phê duyệt, chạy đúng `artifacts/V42_TARGETED_FRONTEND_VALIDATION/PROTOCOLE_VI.md`, lưu raw telemetry, rồi restore configuration.
4. So sánh measured/simulated direction, magnitude và timing theo trace/arm đã khóa. Nếu không có bằng chứng defect, giữ V4.2 với limitation; không tune để đảo ranking.
5. Với final simulation, báo cáo cùng workload traces, initial states, resource envelope, QoS metrics, physical replica-seconds, reversals, truncation và restoration/provenance. Không gọi development VALID là independent TEST.

Các bước trên là điều kiện để nâng PARTIAL/NO-GO; không phải lý do để thay đổi mô hình trong handoff này.
