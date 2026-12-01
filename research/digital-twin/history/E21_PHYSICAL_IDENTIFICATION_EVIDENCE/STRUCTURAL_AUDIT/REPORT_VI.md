# E21-S — Kiểm tra cấu trúc và khả năng định danh

Đã thực thi ba kiểm tra giải tích mới; không chạy lại E20, không nạp policy. Trên calibration Reduced V4.2 đã xuất, factorial frontend/currency ở minimum replicas cho gain frontend riêng 0; currency riêng 0,494851; cả hai 51,297570 client-equivalent/s. Tương tác chéo = 50,802719. Đây là bổ trợ **do công thức global-min**, không phải ước lượng tác động vật lý. Bảng E21-S01 cho cả bốn cấu hình và bottleneck; chưa khẳng định con số này đúng cho cả chín scenario E19 vì chưa có artifact E19 xác minh trực tiếp.

Capacity C=min_i((LIMIT_i-IDLE_i)*ready_i/WORK_i). Nếu offered rate nằm dưới hai candidate capacity, completion=min(rate,C) giống hệt nhau: test rates 5/10/15/20 với C=40 và C=80 cho output giống nhau. Vì vậy residual CPU tốt và rank regression đầy đủ không định danh capacity saturation. Cần plateau hoặc response dưới tải đủ cao, cùng kiểm soát downstream/client constraints.

Discrete(21) bắt buộc cách hai UP ít nhất 30s. Nếu service đầu chưa là bottleneck, lợi ích throughput ngay bằng 0 dù cost physical tăng ngay; sau UP service thứ hai, throughput có thể nhảy mạnh. Đây là hệ quả structural complementarity, không chứng minh policy thiếu năng lực. Giữ cả 10 service; không thêm action preference. Cooldown 90s là ba decision tick. UP cost ngay, capacity sau startup; DOWN mất ready ngay, physical giữ đến drain. Test budget=18 xác nhận desired giảm xuống 17 không cấp chỗ physical cho UP mới. Đây là consistency fixture, chưa xác nhận drain thực.

Queue conservation không xác nhận latency fidelity. Proxy p95 và QoS loss không phải request percentile/deadline miss đo thực. E20 correction tích phân queue-delay được giữ theo quyết định người dùng; không tái tạo bằng E11 prototype rồi gọi là E20. E11 bản cũ chỉ sửa mean queue wait và còn limitation positive-excess integration. Không đề xuất sửa reward hay QoS refit mới.

D3 raw analysis đã tái tính ở E11: first observed ready2 312,953232s, snapshot trước 309,780392s; post-ready p95 DiD +1,918722ms. Chỉ n=1 pair recommendation UP/HOLD; không chứng minh frontend/currency factorial, startup đồng thời hoặc DOWN drain. D1 33 observed replica changes không phải 33 independent interventions. D2 24 pre/post windows có workload confounding. Các file kế thừa được snapshot, không trình bày là phép đo mới E21.

Không tìm thấy Master R6, E17–E20 artifact theo tên trong inventory repository; chỉ có MASTER_RESEARCH_STATE_VI.md cũ. Do đó các kết quả E17 0/9, E18 coverage, E19 deterministic amplification và E20 144 comparisons là [7] external findings được cung cấp, không bị yêu cầu tái xuất training. Không loading/resume checkpoint nào.

Kết luận: **NO_ACTIONABLE_NEW_STRUCTURAL_PATCH** ngoài E20 đã chấp nhận. Không đủ bằng chứng để thay global-min bằng queue network, đổi startup distribution hoặc capacity scaling. Đề xuất đo matched factorial để tách bottleneck thật khỏi tương tác áp đặt; analytical tests không phải GO physical fidelity.
