# Hành động kế tiếp duy nhất

Chạy preflight chỉ đọc trên đúng thesis K3s context và namespace, lưu snapshot theo schema trong `PREFLIGHT/README_VI.md`, rồi gửi snapshot cùng endpoint Prometheus đã xác nhận để review. Không chạy `--execute`, không scale Deployment và không phát workload trong bước này.
