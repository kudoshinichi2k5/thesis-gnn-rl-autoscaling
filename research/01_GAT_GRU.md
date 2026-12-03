# GAT–GRU: dự báo và dữ liệu đầu vào

## Phần cần tách riêng khi báo cáo

- **Dự báo offline:** đo trên các execution tách biệt. Bộ kiểm tra fold của [runner GAT–GRU](run_kaggle_final_gatgru.py) yêu cầu outer test mỗi execution đúng một lần và tách fit khỏi validation. Không gộp pilot, grouped 5-fold và extended horizon thành một kết quả.
- **Dùng dự báo trong Twin:** phải khớp đơn vị, timestamp, đặc trưng và cách lấy mẫu. Nhận diện được tín hiệu trong D1 không chứng minh simulator có sensor tương đương. Không thay hệ số lấy mẫu `c_op_global` và `p_hop` bằng giá trị đoán để pipeline chạy.
- **Headroom mô phỏng:** benchmark 4 workload × 3 seed so HOLD, REACTIVE, EWMA và ORACLE. Trong phép thử 600 s, p95 trung bình của HOLD/REACTIVE/EWMA/ORACLE lần lượt khoảng 7.896/4.422/7.890/3.983 giây; tỷ lệ vi phạm ngưỡng mô phỏng 300 ms vẫn khoảng 98,75–98,82%. Đây là chẩn đoán simulator, không phải bằng chứng GAT–GRU đã cải thiện SLO thực tế, và ORACLE không phải phương pháp triển khai.

## Nguồn cần giữ

- [Kết quả candidate theo nhóm execution](gatgru_d1_candidate_training_v1/) và [extended horizon](gatgru_d1_extended_horizon_v1/).
- [D1 feature contract audit](D1_FEATURE_CONTRACT_AUDIT_V2_VI.md).
- [Benchmark: thiết kế, bảng kết quả và giới hạn](forecast_headroom_benchmark_v1/README_VI.md), [summary](forecast_headroom_benchmark_v1/summary.json), [so sánh ghép cặp](forecast_headroom_benchmark_v1/paired_differences.csv).
