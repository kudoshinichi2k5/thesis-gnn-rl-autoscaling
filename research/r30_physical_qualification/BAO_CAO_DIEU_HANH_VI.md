# R30 - báo cáo điều hành tạm thời (30-11-2026)

## Quyết định

- **GO cho kiểm tra và phát triển offline:** lõi can thiệp theo thời điểm đã có kiểm thử mock.
- **NO-GO cho workload, scale, I và V:** đã nhận `KLTN_MASTER_R30.md` và `R30_ENV_SELECTION.zip`, nhưng IP cluster hiện hành và SSH agent đã mở khóa chưa được xác nhận; chưa có preflight mới. Chưa có phạm vi chiến dịch cuối cùng để chủ sở hữu phê duyệt.
- **NO-GO cho khẳng định môi trường vật lý hợp lệ hoặc huấn luyện PPO:** chưa có dữ liệu xác nhận độc lập.

## Đã thực hiện và bằng chứng

Đã đọc E46-R1 timed adapter, E22/E24 campaign adapter, measurement ingestion, E44 SLO accounting, manifest E46, R30 protocol và hợp đồng 10 dịch vụ. E46-R1 là gói lịch sử, không sửa. Lõi R30 mới đặt tại `timed_runner.py`: xác nhận manifest, trace identity, baseline, arm, quyền gắn hash, hành động sau workload launch, rollback trong `finally`, kể cả khi launch không chắc chắn. Năm mock test PASS; không có lệnh live.

## Chưa thực hiện

Kiểm tra quyền truy cập WSL: Ubuntu-20.04 chạy dưới root, private key `/root/.ssh/kltn_autoscaling` tồn tại, mode 600, có passphrase; SSH agent chưa chạy. Windows có OpenVPN TAP adapter đang Up; điều này không xác nhận VPN route đến cluster. IP `192.168.120.242` chỉ là hồ sơ E24, chưa được chủ sở hữu xác nhận là IP hiện hành. Không có preflight cluster mới. Các trường cluster/namespace, node allocatable, pod requests/limits, HPA, Prometheus freshness, đồng hồ, client operation log, request latency/error, in-flight, CPU/throttling, lifecycle và resource occupancy đều là **None / chưa đo**, không suy ra từ E24. Không có workload hay mutation trong lượt này.

R30 protocol xác nhận 33 lệnh TRAIN trên 5/10 dịch vụ, 22 lệnh +1 và 11 lệnh -2. Không có DOWN -1 riêng lẻ. Năm dịch vụ chưa có direct intervention là adservice, checkoutservice, emailservice, paymentservice, shippingservice. Đây là bằng chứng lịch sử mang tính mô tả, không phải xác nhận action effect. Danh sách arm hữu hạn, ngưỡng safety, trace hash của Q/I/V chưa thể đóng băng trước preflight và đăng ký với chủ sở hữu. Không dùng hành vi PPO cũ để chọn arm. Q, I, V cần phê duyệt riêng, không tự nối tiếp.

## Điều kiện vận hành

Chủ sở hữu cung cấp đường VPN/SSH và cluster context đã duyệt, sau đó chạy preflight chỉ đọc. Trước workload/scale phải chốt manifest, trace file hash và event hash, toàn vector replicas, ownership/HPA, node admission, clock và telemetry. Quyền vận hành gắn SHA-256 manifest và một arm; mỗi lần chạy phải có restore receipt. Nếu start/stop/restore không chắc chắn, dừng để hòa giải thủ công.

## Giới hạn triển khai

`timed_runner.py` chỉ là lõi mockable. Chưa nối backend Kubernetes, bộ thu operation log, resource admission hay bộ lập lịch Q/I/V. Không được xem kiểm thử này là sẵn sàng chạy vật lý.
