# PPO: trạng thái nghiên cứu và điều kiện kết luận

- **Tách phiên bản:** reactive 65D, predictive 89D và nhánh chính 105D không dùng chung hợp đồng. [Inventory 105D](../artifacts/ppo105d_next/contract_inventory.json) ghi rõ 89D không phải 105D. Các đường dẫn notebook cũ trong inventory là dấu vết lịch sử.
- **Kết luận theo bằng chứng:** [Feature identifiability](../artifacts/ppo105d_next/feature_identifiability.json) ghi NO-GO cho chứng nhận 105D vì chưa có runtime sensor có nguồn gốc tương đương ở các trường cần thiết; điều đó không phủ nhận giá trị chẩn đoán mô phỏng của [notebook hiện có](../notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb).
- **So sánh công bằng:** dùng cùng trace, seed, allocation ban đầu, cửa sổ và accounting; báo cáo chất lượng phục vụ (latency, lỗi, chưa hoàn tất), ổn định (churn, thời gian hội tụ) và chi phí tài nguyên riêng. Không dùng kết quả proxy để tuyên bố thắng HPA vật lý. Chỉ so policy với baselines để kết luận sau khi vượt đồng thời gate chất lượng và ổn định đã đăng ký.
- **Tái lập:** giữ snapshot cấu hình, ledger và checksum. [Hồ sơ E74](../docs/research-history/e74-archive.md) ghi vị trí và SHA-256 của ZIP, đồng thời giải thích vì sao nhãn nội bộ không đủ để phân biệt E74 Predictive với E63 Control. Không mở sealed TEST trong dọn repo.

Mã kiểm tra hiện còn dùng: [readiness gate](ppo105d_next/readiness_gate.py), [PPO105D v2](ppo105d_v2/) và [test packet](../tests/test_ppo105d_next_packet.py).
