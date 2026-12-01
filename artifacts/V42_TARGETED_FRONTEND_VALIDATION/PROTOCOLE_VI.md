# Đăng ký trước can thiệp frontend

Bốn cặp theo thứ tự trong manifest.csv. Mỗi nhánh 600 s, anchor 240 s, dung sai 2 s. Tải NHPP hệ số 0,75 và vector nền lấy từ D1 TRAIN 1dd565e9b789d6b6cb22. Hai seed mới 426001 và 426002. Lưu trace và hash trong identites.json. Không dùng kết quả thực để chọn seed. Toàn bộ hành vi phiên HTTP theo adapter Locust D3 hiện hữu. Khóa phiên bản source của driver trên node-loadgen trước khi chạy.

Mỗi cặp dùng cùng cấu hình namespace online-boutique. HOLD1 và UP bắt đầu với frontend=1. HOLD2 và DOWN bắt đầu với frontend=2. Bảy hoặc tám lần chạy thành công một phần không thay thế đủ bốn cặp hợp lệ. Lưu inventory gốc, UID, template, HPA và replica vector trước mọi setup. Nếu có HPA hoặc scaler cạnh tranh, dừng. Trước mỗi arm yêu cầu đúng vector đã đăng ký, desired/Ready/Available ổn định ít nhất 90 s, hết request đang xử lý và generator trước đã dừng. Sau mỗi arm drain, restore và xác minh. Sau campaign phục hồi cả vector trước setup. Nếu chưa chứng minh được phục hồi thì dừng mọi arm còn lại.

Ghi started, successful completions, errors/timeouts/censored, mix endpoint, HTTP cohort p95, bin p95, CPU ứng dụng tổng frontend, limits/throttle, per-Pod Ready/Available, API request/ACK, in-flight, coverage và độ lệch đồng hồ. So CPU theo cùng cửa sổ tích phân counter. Báo throughput client và client-equivalent riêng, ghi rõ điều kiện ánh xạ. Dữ liệu thiếu giữ missing.

Cửa sổ cố định theo giây [120,240), [240,300), [300,600). Trừ HOLD trước, rồi trừ chênh lệch tiền kỳ. Phân tích phụ bắt đầu ở biên 10 s đầu sau Ready/settled thực tế và áp cùng offset cho HOLD. Ghi riêng p95 request-start cohort và trung bình p95 theo bin 10 s. Mốc Ready của UP trong mô phỏng bằng 240 s cộng timer frontend; DOWN giải phóng Ready ngay và physical sau drain. Đo độ trễ từ anchor và ACK riêng. Coi chênh lệch thời gian nhỏ hơn độ phân giải quan sát là chưa phân giải được.

Mỗi metric dùng biên nhiễu bằng max trị tuyệt đối chênh lệch giữa hai nhánh trên bốn cửa sổ tiền kỳ 30 s. Nếu thiếu bin/receipt, không xác định được đơn vị hoặc timing, sai trace/vector, sai anchor, không restore, loại cặp và ghi lý do. Nếu |DiD| không vượt biên nhiễu, ghi INCONCLUSIVE. Báo cả sai số tuyệt đối mô phỏng trừ thực đo và dấu của hai đại lượng. Chỉ xem xét correction khi cùng hướng sai lệch vượt nhiễu ở cả hai seed cho cùng hành động và có bằng chứng ảnh hưởng quyết định. Hai seed không cho phép suy ra khoảng tin cậy tổng thể. Không chọn cửa sổ sau khi xem số liệu.

Dừng ngay nếu timing, telemetry, lifecycle hoặc giám sát an toàn mất khả năng quan sát, có competing scaler, pod không Ready bất thường, hoặc vượt ngưỡng D1 TRAIN trong cửa sổ 30 s: error fraction >0,30 hoặc p95 >10 s với ít nhất 100 request, scheduling p99 >1 s với ít nhất 20 mẫu, loadgen available <256 MiB, dropped >0 hoặc sampler gap >5 s. Chỉ chạy sau khi xác minh guard hoạt động, quyền phục hồi và admission thực. Thiếu đường SSH tới node-app nên các điều kiện này chưa được xác minh.

Trên node-app dùng đúng checkout đã dựng dry-run, đặt biến môi trường theo preflight và proof của từng cặp. Chạy lần lượt FE_426001_UP, FE_426001_DOWN, FE_426002_DOWN, FE_426002_UP. Lệnh dưới đây dành cho giai đoạn đã được phê duyệt, mỗi lần một cặp sau khi kiểm tra baseline và guard.

~~~bash
D=artifacts/V42_TARGETED_FRONTEND_VALIDATION
python research/d3/d3_prospective_collection.py --preflight --placement-service frontend --namespace online-boutique --kube-context "${CTX:?}" --out "$D/preflight"
python research/d3/d3_prospective_collection.py --execute --approve-live --manifest "$D/manifest.csv" --namespace online-boutique --kube-context "${CTX:?}" --pair-id "${PAIR:?}" --preflight-artifact "${SNAP:?}" --capacity-proof "${PROOF:?}" --trusted-public-key "${PUBKEY:?}" --allowed-services "${ALLOW:?}" --prometheus "${PROM:?}" --istio-prometheus "${ISTIO:?}" --jaeger "${JAEGER:?}" --out "$D/runs/$PAIR" --workload-command python3 load-testing/d3_ssh_bridge.py "${LOADGEN_SSH:?}" "${FRONTEND_URL:?}"
~~~
