# Hành động tiếp theo chính xác

Trên Kaggle, mount/copy đúng source và frozen checkpoint theo `08_REPRODUCIBILITY`, xác minh hashes, chạy non-neural preflight và evaluation/replay trước. Sau đó mới chạy training budget đã định trước cho reactive và predictive PPO với cùng seeds/config. Không chạy live K3s trong bước này.
