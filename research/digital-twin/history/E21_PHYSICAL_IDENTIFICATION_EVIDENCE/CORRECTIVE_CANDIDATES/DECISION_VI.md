# Quyết định corrective candidate

Giữ correction E20 theo nguồn [7]: mean absolute return impact 0,005222; 0 ranking reversals/144 comparisons. Không phát hành patch E20 giả định khi source exact của E20 chưa có trong inventory hiện kiểm tra. Integration phải dùng source E20 đã được supervisor kiểm chứng, khóa hash cùng calibration và reward; không thay bằng E11 mean-wait prototype cũ.

Không có patch capacity/lifecycle mới được hỗ trợ. Root cause được chứng minh ở mức mô hình: global-min tạo tương tác bổ trợ rất lớn; chưa chứng minh đó là defect vật lý. Thay capacity hoặc bỏ scenario khó sẽ là thay giả định chưa có xác nhận. Đối chứng hai capacity khác nhau dưới tải thấp chứng minh non-identifiability, không chỉ thiếu test.

Tiêu chí trước candidate mới: (1) conservation và physical budget bất biến; (2) residual/out-of-run accuracy cải thiện trên raw development không fit lại; (3) matched factorial throughput/latency interaction nằm trong uncertainty thực; (4) action ranking không chỉ được đánh giá bằng reward simulator; (5) observation giữ causal/missingness contract. Không tự đặt acceptance threshold hiệu ứng sau khi xem số đo.
