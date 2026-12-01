# Quyết định Environment cuối

Khuyến nghị giữ Reduced Environment V4.2 Mixed Initial cho nghiên cứu mô phỏng trong miền giả định đã mô tả. Giá trị return và số test pass xác nhận những thuộc tính riêng được đo.

| Phạm vi | Phân loại | Quyết định |
|---|---|---|
| Bảo toàn work và arithmetic reward | RESOLVED trong các đường chạy đã kiểm tra | Dùng phương trình fluid đã khai báo và ghi residual |
| Triển khai core, mask, lifecycle | PARTIAL theo phạm vi kiểm thử | Tái sử dụng bằng chứng sau đối chiếu source, lưu regression mới |
| Fidelity điều khiển thực | PARTIAL / UNIDENTIFIABLE | Capacity, queue, delay và latency thiếu nhận dạng nhân quả đầy đủ |
| Huấn luyện RL | PARTIAL | Hợp lệ để học objective trong mô hình, diễn giải kết quả theo miền mô phỏng |
| Kết luận simulation-only | PARTIAL | So sánh matched, báo uncertainty và trùng trace, dùng evaluation synthetic mới đã đăng ký |
| Đánh giá thực tiếp theo | EXTERNALLY BLOCKED | Cần quyền can thiệp cụ thể, preflight và evidence phục hồi |

Notebook hiện đặt ACCEPT_SINGLE_ACTION_SIMULATION_SCOPE=False. Nhà nghiên cứu cần chấp nhận Discrete(21) trước khi chạy final study. Phạm vi này cho phép một hành động ở một service mỗi 30 s. Cấu hình final study ghi seed 2026/2027/2028 và 32.768 bước mỗi policy/seed. Phiên điều tra này chỉ chạy inference và các chẩn đoán.

Capacity ×1,194 là stress theo bằng chứng lịch sử. Giữ tham số nominal tới khi có sai lệch vật lý lặp lại, vượt độ bất định đo, phù hợp cùng đơn vị và ảnh hưởng quyết định. Dữ liệu dùng chỉnh tham số cần được đánh dấu calibration. Checkpoint phải được đánh giá lại tương thích khi semantics thay đổi.

Ghi offered work, throughput, backlog cuối, resource cost, đảo chiều theo service và p95 proxy trong báo cáo. Tính độc lập workload cần xét hash trace. Tính độc lập thực nghiệm thực cần xét execution và cấu hình.

Điều kiện chấp nhận hạn chế gồm bất biến transition/accounting, causality ở thời điểm observation, reward consistent, lifecycle/resource admission, mô tả giả định và protocol evaluation độc lập. Các giới hạn chưa nhận dạng được tiếp tục được ghi UNIDENTIFIABLE. Ngưỡng MAE và số cặp can thiệp cần căn cứ vào intended use và độ bất định đo.
