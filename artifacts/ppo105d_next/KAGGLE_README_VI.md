# Kaggle engineering smoke

Hai nhánh có thể chạy độc lập để kiểm tra engineering, không phải bằng chứng 105D:

- `notebooks/rl/train_ppo_reactive_65d_kaggle_resumable.ipynb`: baseline reactive 65D, có `RESUME_MODEL`, checkpoint và giới hạn thời gian.
- `notebooks/rl/train_ppo_predictive_89d_kaggle_final.ipynb`: nhánh predictive 89D phụ, smoke mặc định; không được gọi là 10+3/105D.

Trong Kaggle, attach source bundle tương ứng và chạy Save & Run All với `RUN_FULL_PPO=False` (89D) hoặc giới hạn timestep nhỏ cho smoke 65D. Chỉ sau khi smoke có observation hữu hạn, action mask hợp lệ, reward invariants và checkpoint load/resume thì người dùng mới tự chọn full PPO trên Kaggle. Không chạy `.learn()` ở local/WSL/cluster. Kết quả cần tải về gồm summary JSON, checkpoint ZIP, source/input manifest và SHA-256.

CPU được ưu tiên cho smoke để kiểm tra tính tái lập; GPU chỉ dành cho full Kaggle run sau khi dependency/import và checkpoint đã được xác nhận.
