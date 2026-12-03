# Digital Twin: bằng chứng, giới hạn và bước tiếp theo

| Mốc | Đọc kết quả như thế nào |
| --- | --- |
| [E44](e44_existing_intervention_slo/BAO_CAO_QUYET_DINH_E44_VI.md) | Kiểm lại cohort theo thời điểm bắt đầu operation, ngưỡng 500 ms, lỗi và unresolved. Có so sánh mô tả giữa một số arm, nhưng chưa nhận diện được correction do hành động. Không biến một matched pair thành nhiều lần lặp độc lập bằng cách đếm request. |
| [E46-R1](e46_r1_final_package/README_VI.md) | Kiểm toán accounting và cutoff offline; không chứng minh executor đủ điều kiện chạy live hay tính được chi phí vật lý chính xác. |
| [R31](r31_env_metrics_campaign/CAMPAIGN_STATUS.md) | HOLD gốc vẫn FAILED/NO-GO; có thể dùng làm tham chiếu mô tả hậu kiểm. Frontend UP bị dừng khi dispatch lag tối đa 108,792 ms vượt trần 100 ms. Có bằng chứng cục bộ về phản ứng và rollback, không có full-window action effect được chấp nhận. |
| [R34](r34_observability_contract/MEASUREMENT_CONTRACT.md) | Tách offered demand, completion, in-flight, lỗi và CPU. Kiểm tra đơn vị, độ phủ và độ mới của nguồn trước khi so sánh. Audit offline không xác nhận cluster hiện tại. |
| [R35](r35_lifecycle_offline_readiness/PLAN_OR_NO_GO.md) | Cartservice HOLD/DOWN-1 vẫn NO-GO. Tách ngừng nhận request, app/sidecar kết thúc, Pod biến mất khỏi API và tài nguyên được giải phóng; không suy một mốc từ mốc khác. |

[Kết quả lịch sử E11/E24](digital-twin/history/) chứa cả source và đầu vào mà một số lần tái lập còn dùng. Giữ trace, receipt, checksum và các cửa sổ đã đăng ký. Bảng Markdown chỉ là chỉ mục, không phải bản thay thế cho dữ liệu cắt mẫu.
