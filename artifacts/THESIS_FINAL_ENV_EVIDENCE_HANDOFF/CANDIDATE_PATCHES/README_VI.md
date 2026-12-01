# Candidate patches

Không có sửa đổi semantics môi trường nào được chứng minh là cần thiết trong phiên này. Không sửa reward, observation, action space, capacity hay lifecycle; do đó các checkpoint hiện hành không bị đánh dấu incompatible.

Thay đổi runner D3 hiện có chỉ là hỗ trợ manifest/workload multiplier và preflight placement cho protocol frontend. Đây là hạ tầng thí nghiệm, chưa phải patch môi trường và chưa được chạy mutation trên cluster.
