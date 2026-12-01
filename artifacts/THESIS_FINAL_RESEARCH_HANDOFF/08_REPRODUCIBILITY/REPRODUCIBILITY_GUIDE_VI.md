# Hướng dẫn tái lập

1. Dùng đúng repository path và các file được liệt kê trong `SOURCE_HASHES.json`.
2. Cài dependencies theo `modeling-common/requirements-ml.txt` trong môi trường riêng.
3. Chạy non-neural unit tests trước; host hiện tại thiếu `pytest` nên chưa có test collection PASS.
4. Chạy notebook PPO trên Kaggle, không chạy local training.
5. Không mở D1 TEST và không chạy K3s mutation nếu chưa có approval/preflight.
6. Kiểm tra hashes trong manifest trước khi diễn giải kết quả.
