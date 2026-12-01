# Hướng dẫn Kaggle GD069

Attach đúng ba input: package `d1_train_only_v5_replay.zip` SHA `5752D1A71FF7B5E2C1B62B9F3A27B079E396985B378D7866B3D155D61DE08996`, frozen model SHA `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`, và notebook chính.

Chạy `RUN_MODE='PREFLIGHT'` trước. Notebook phải tìm schema `kaggle-d1-train-only-package-v5-replay`, verify 234 file hashes, checkpoint hash và contract 105D. Kết quả expected hiện tại là **NO_GO** vì thiếu certified observer.

Không chạy `SMOKE`, `TRAIN` hoặc `RESUME` khi `observer_13ch.ready=false`. Chỉ sau khi có parity GO thật mới chạy SMOKE 512 transitions, kiểm tra finite forecast/mask/reward/update/checkpoint, rồi mới chọn TRAIN/RESUME. Không dùng checkpoint PPO cũ với dynamics fingerprint khác.
