# E23 — báo cáo hoàn tất engineering readiness

E23 tiếp tục từ E22, không lặp capacity audit và không truy cập cluster. Gói supervisor regression đã được đọc và chạy: cả ba test trước sửa tái hiện lỗi. Sau sửa, chúng PASS.

ResourceVersion custody hiện là stateful: manifest lưu phiên bản baseline ban đầu; state execution lưu phiên bản sau restore. Mỗi arm kiểm tra phiên bản hiện tại, UID, template fingerprint, context/namespace và controller trước mutation. Patches vẫn dùng test UID/resourceVersion/spec replicas. Sau rollback, snapshot stable và resourceVersions mới trở thành baseline hợp lệ cho arm kế tiếp. External RV/UID/template mutation không được hấp thụ.

Stage gate hiện persistent theo `QUALIFICATION`, `BRACKET_QUALIFICATION`, `REPLICATION`; retry cần predecessor, exclusion reason và retry authorization. Authorization có thể giới hạn `permitted_arm_ids`. Arm replication trước qualification bị từ chối trước mutation.

Population ingestion hiện đối chiếu raw request/session/in-flight: orphan request, driver exception, duplicate IDs, reversed/nonfinite times, terminal counter mismatch và in-flight conservation failure đều fail quality. HTTP errors được tính outcome riêng. Window measurement và drain được biểu diễn riêng, nên completion hợp lệ sau measurement boundary không tự động bị censor.

Telemetry contract giữ raw throttled/total periods và seconds, app/sidecar CPU, resource requests/limits, memory, restarts/OOM, replicas, Pod UID/placement, source timestamps và missingness. Jaeger sampled spans không thay HTTP counters. Preflight read-only tách khỏi mutation authorization.

Test suite hiện có 36 test E22/E23; supervisor regression 3/3 PASS; integration mock bốn arm chạy raw ingestion → factorial analyzer → restore. Các mock dùng realistic resourceVersion evolution và không chứng minh cluster readiness.

Qualification tối thiểu chỉ mở một arm NHPP seed 220100 load 0.5 cấu hình (1,1), 900 s sau warmup 300 s và drain 120 s. Kết quả chỉ quyết định UNDERLOAD/SATURATION_CANDIDATE/NOT_IDENTIFIED; không tự mở rộng tải hoặc 32 arm. Quyết định physical tiếp theo vẫn chờ operator snapshot và authorization.
