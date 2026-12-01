# E21 — nhận dạng capacity và correction theo bằng chứng

Nhiệm vụ hoàn thành phân tích offline khả thi trong phạm vi nguồn hiện có; chưa hoàn tất executor live hoặc khôi phục artifact không có trong checkout. Không train/load PPO, không retrain GAT–GRU, không mở sealed TEST, không cluster/load generation. Mọi source gốc giữ nguyên.

## Kết quả mới

Tái dựng 9 nhãn original+refit+7LOO: 99 hàng tham số, 36 cấu hình factorial tĩnh. LOO37bac frontend 51,27168 (−1,01%), currency 46,48251 (−9,39%) client-equivalent/s/replica; held-out CPU MAE 0,03334 và 0,11317 cores. Đây là extrapolation của CPU demand, không saturation thực. Bốn hash trace development trùng fit. Chín nhãn không tạo empirical posterior; uniform sampling chỉ là sensitivity assumption.

Nominal global-min cho gain frontend riêng=0, currency riêng=0,494851, cùng tăng=51,297570; interaction=50,802719 client-equivalent/s. Ba kiểm thử giải tích PASS. Complementarity mạnh có thể xuất hiện thuần túy từ min; kết quả này không chứng minh hệ thống thật có cùng tương tác. Giữ đủ 10 service điều khiển và Redis cố định.

E16-P0 đã cho 7 snapshot frontend, 36 currency gần CPU limit với stable-replica proxy; không phải duration plateau độc lập. Tỷ lệ throttled periods không phải phần CPU mất. CPU fit rank/conditioning tốt không xác nhận ngoại suy limit. Completion throughput khác offered arrivals, planned sessions, sampled spans; không coi thiếu metric là 0. D1 pre/post, D2 workload-changing phases và D3 một recommendation UP/HOLD chưa nhận dạng factorial frontend/currency hoặc drain effects.

E20 mean abs return impact 0,005222, không đảo hạng 144 comparison là bằng chứng external được giữ, không chạy lại. Không có lý do promote QoS refit hay sửa reward. E21 không tạo patch vật lý suy đoán; bản correction E20 cần source exact trước Kaggle integration.

## Thiết kế tiếp theo

32 arm chuẩn bị offline: NHPP/Pareto × 2 seed độc lập × 2 mức tải × 4 replica configurations, 8 trace-matched blocks, thứ tự randomized. Khoảng 28.800 giây chưa gồm initialization. Hai mức 0,5/1,0 là design, chưa biết có bracket saturation; phải mở rộng theo tiêu chí đăng ký trước nếu không bracket. Hai seed không đủ CI tin cậy; không coi initial 8 arm là đủ. Dry-run trace matching PASS; analysis synthetic interaction test PASS. Không chạy live. Collector hiện tại chưa hỗ trợ verified arbitrary factorial orchestration; đây là phần còn phải implement/mock-test, không có lệnh execute giả.

## Nguồn và tái lập

CAPACITY_AUDIT chứa script portable và bảng E16 đầu vào; VALIDATION/structural_identification.py có exact calibration snapshot. MEASUREMENT_PROTOCOL có prepare/analysis/source generators và traces. SOURCE_SNAPSHOT/prior giữ kết quả lịch sử với provenance. Các báo cáo nhánh mô tả đơn vị, assumptions và limitations. Manifest ghi hashes/commit; worktree có thay đổi sẵn nên commit không đại diện toàn nội dung, hashes là nguồn nhận diện cụ thể.

Xem EXECUTIVE_DECISION_VI.md cho năm verdict riêng; EXPERIMENT_LINEAGE.md phân biệt lịch sử xác minh trong repo với E17–E20 external. Chưa tìm Master R6 không được diễn giải là đã khôi phục toàn bộ lineage.
