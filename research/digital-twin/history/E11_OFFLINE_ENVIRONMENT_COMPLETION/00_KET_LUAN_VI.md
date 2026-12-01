# Kết luận định lượng E11 offline

80 episode, 4.800 quyết định; tái lập độc lập bằng portable_runtime và replay_portable.py đã kiểm tra toàn bộ 4.800 hàng. Fit CPU 11 service được tái chạy từ dữ liệu trong gói và khớp bảng đã lưu. Không train, không đọc TEST, không kết nối cluster trong nhiệm vụ offline.

Original mean return HOLD=-4.939632; cycle180=-4.661889. Cycle tốt hơn HOLD ở 4/8 trace/reset, không có nghĩa cycle tối ưu hoặc cần thiết. Đây là lịch cố định trên bốn trace development, không tái hiện policy E09.

Prototype sửa left-endpoint queue wait: mean delta return=-0.003549; max |delta|=0.021781. Throughput, backlog và replicas không đổi. Không có căn cứ coi quadrature là nguyên nhân chính hoặc sửa đủ dao động; chưa promote production. Bốn analytic fixture chứng minh bias tăng/giảm queue theo chiều khác nhau.

CPU fit demand frontend=0.008463 và currencyservice=0.008241 core/(client operation/s), R² lần lượt 0.8065 và 0.7288. Max throttle lần lượt 0.5802 và 0.5458, nhưng Redis max 0.8727; vì vậy không được suy dominance độc quyền từ throttling. Tham số đầy đủ, residual, bootstrap theo run và validation có trong B02/B03. Max throughput không phải empirical saturation.

D3 raw snapshot đầu Ready=2 tại 312.953232s, snapshot trước 309.780392s; không đồng nhất thời điểm snapshot với condition Ready. Matched post-ready p95 DiD=+1.918722ms; transition DiD=-13.704072ms. n=1 pair, không đủ kết luận scale-up cải thiện steady latency. D1 33 observed replica changes và D2 24 cửa sổ before/after là descriptive do tải không giữ cố định.

Đề xuất: giữ Discrete(21), single fluid queue, 3 quần thể lifecycle, physical cost, calibration/reward/cooldown nguyên trạng làm baseline. Không thêm joint hay Digital Twin phức tạp. Cần khóa observation causal 225D và quyết định cách báo latency proxy; dữ liệu hiện có chưa nhận dạng saturation hay action-effect toàn bộ service. Đừng chạy thêm PPO để tìm lời giải cho giả định chưa nhận dạng. Chi tiết phương trình, giá trị và giới hạn nằm trong E11O-13/14/15.
