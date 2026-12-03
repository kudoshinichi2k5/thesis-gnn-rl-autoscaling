# Phân tích GAT–GRU

Giao diện frozen được bảo toàn theo contract v01: lịch sử 18 bins, 10 giây/bin, 11 service nodes, 10 node features, 15 edges và 3 edge features. Output dự kiến là `[B,6,11,2]`; PPO dùng các chiều forecast theo contract hiện hành, không tự thay bằng biến thể 89D.

Nguồn, notebook, contract, metadata và checkpoint được đặt trong các thư mục con của `01_GATGRU`. Các ablation và mô hình khác chỉ là evidence lịch sử; không coi chúng là checkpoint canonical.

SHA256 checkpoint canonical: `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`.
