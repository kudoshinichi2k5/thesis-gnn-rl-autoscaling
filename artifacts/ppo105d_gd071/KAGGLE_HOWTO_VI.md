# Hướng dẫn Kaggle — GD071

## Primary 105D

Attach đúng `d1_train_only_v6_replay` TRAIN-only package và frozen GAT–GRU model SHA `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5`. Chọn `RUN_MODE='PREFLIGHT'`. Kết quả hiện tại phải là `NO_GO` nếu chưa có certified 10+3 observer và independent D1 VALID parity.

Không chạy `SMOKE`, `TRAIN` hoặc `RESUME` 105D khi gate còn false. Không dùng package v4/v5 thay cho v6 và không resume checkpoint PPO với dynamics fingerprint khác.

## Reactive engineering smoke

Trong cùng notebook, chọn `RUN_MODE='REACTIVE_ENGINEERING_SMOKE'`. Đây là nhánh 65D research-only, không dùng GAT forecast và không mở gate 105D. Nó chạy đúng 512 transitions, kiểm tra observation 65D, action mask 30-bit, finite reward, invalid action count và weight update, sau đó tạo:

- `/kaggle/working/REACTIVE_ENGINEERING_SMOKE_RESULTS.zip`
- `reactive_engineering_smoke_65d.zip`
- `reactive_engineering_smoke_summary.json`

Chỉ khi ZIP kết quả tồn tại và summary xác nhận `timesteps=512`, `weights_changed=true`, `finite_rewards=true`, mới ghi nhận engineering smoke đã chạy. Không gọi đây là kết quả predictive 105D.
