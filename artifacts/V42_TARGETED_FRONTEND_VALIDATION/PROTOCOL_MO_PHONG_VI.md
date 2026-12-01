# Giao thức đánh giá mô phỏng cuối cùng (dự thảo)

Điều kiện bắt đầu là ghi nhận quyết định về frontend, đóng băng mã Environment, hiệu chuẩn, cách reset, reward và Discrete(21), lưu SHA-256 của chúng cùng checkpoint GAT–GRU và contract. Chọn trước ngân sách, seed và mã checkpoint ở bước cuối cố định. Nếu thay semantics, đánh dấu lại tính tương thích trước khi chạy.

Chốt ba seed PPO 2026/2027/2028, mỗi seed 32.768 bước cho cả ba phương pháp. Ghép lịch workload và reset giữa Predictive, Persistence và Reactive. Dùng cùng trace, trạng thái đầu recorded/minimum, thời gian warmup 180 s, 60 quyết định cách nhau 30 s, cooldown 90 s và ngân sách 18 Pod. Giữ nguyên phân bố huấn luyện Mixed Initial. Lưu HOLD, MIN_REPLICAS và hai heuristic CPU trên cùng episode.

Đại lượng chính là chênh lệch return Predictive trừ Persistence theo cặp. Công bố riêng so với Reactive, mean backlog, backlog cuối, p95 proxy, lượng hoàn tất, CPU-request core-second, số UP/DOWN và đảo chiều cùng service. Công bố tất cả seed, family và reset, trọng số bằng nhau theo family và reset. Báo chênh lệch theo seed và trace. Các bin và hai reset trên cùng trace là quan sát phụ thuộc. Giữ bảng sensitivity frontend bên cạnh bảng nominal dù thứ hạng ra sao. So sánh native HPA cần số đo cụm riêng.

Chỉ mở TEST sau khi khóa phương pháp, manifest và quyết định dùng TEST. Nếu thiếu family hoặc dữ liệu đầu vào, ghi thiếu cùng mẫu số. Lưu SHA, phiên bản runtime, trace ID, action mask, từng quyết định và kết quả từng episode. Hiện mới chuẩn bị protocol.

## Preflight ngày 25/11/2026

Context mặc định trên Windows trỏ vào aks-tasktracker-dev. Truy vấn đọc danh sách node thất bại ở DNS. SSH từ WSL tới node-app tại 192.168.120.242 hết thời gian chờ kết nối cổng 22. Trạng thái replica, HPA, namespace, dung lượng và khả năng phục hồi của cụm luận văn đều chưa xác minh.

Sau khi có đúng context và namespace của cụm luận văn, chạy lệnh đọc sau từ checkout trên máy có đường kết nối. Runner ghi snapshot vào thư mục bằng chứng.

```bash
python research/d3/d3_prospective_collection.py --preflight --placement-service frontend \
  --namespace "${THESIS_NAMESPACE:?}" --kube-context "${THESIS_CONTEXT:?}" \
  --out artifacts/V42_TARGETED_FRONTEND_VALIDATION/preflight
```

Lệnh thực thi can thiệp phụ thuộc manifest frontend đã khóa và capacity proof tương ứng đúng pair, UID và replica vector. Bốn cặp trên hai trace cần được đăng ký theo tài liệu quyết định được chỉ định. Chưa có yêu cầu phê duyệt thực thi.

Khóa deadline hiệu chuẩn 1623,16 ms và checkpoint latest tại bước 32.768. Báo replica-seconds, offered work và đảo chiều sau đúng 90 s. Kiểm tra trùng hash trace với fit trước khi diễn giải holdout.
