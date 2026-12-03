# Kaggle handoff — PPO 105D

Entrypoint duy nhất: `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`.

Inputs bắt buộc: source package `d1_train_only_v4_replay` có `package_manifest.json` và SHA khớp, frozen `final_gatgru_finetuned.pt` đúng SHA `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`, và khi scientific gate được mở thì thêm đúng một `certified_gatgru_history.py`, `sensor_parity_manifest.json`, `sensor_parity_evidence.npz`. Không attach sealed TEST.

Quy trình: `RUN_MODE='PREFLIGHT'` → kiểm tra source/model/contract và chấp nhận NO_GO hiện tại → sau khi có parity GO thật mới chạy `SMOKE` 512 steps → kiểm tra finite forecast, action masks, reward, update và checkpoint → `TRAIN`/`RESUME`. Không chạy `.learn()` local/WSL/K3s.

`TRAIN`/`RESUME` phải giữ cùng experiment fingerprint gồm environment source, dynamics, provider, model và 105D contract; không resume khác MDP.
