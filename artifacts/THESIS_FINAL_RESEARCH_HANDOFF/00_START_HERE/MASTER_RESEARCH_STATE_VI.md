# Trạng thái nghiên cứu hiện tại

## Phạm vi và nguyên tắc

Gói này là handoff được dựng từ các file đang có trong repository. Nội dung phân biệt rõ bằng chứng đã tồn tại, kiểm tra chạy được trong môi trường hiện tại và phần chỉ được chuẩn bị cho Kaggle/K3s. Không có D1 TEST sealed data, credential, khóa SSH hay live mutation được đưa vào gói.

## Nguồn canonical

- Frozen GAT–GRU: `GATGRU_10X3_CALIBRATION_EVIDENCE/checkpoint/final_gatgru_finetuned.pt`.
- Simulator: `modeling-common/request_queue_simulator.py`.
- Observation bridge: `modeling-common/gatgru_measurement_adapter.py` và `modeling-common/shared_observation_ledger.py`.
- Feature contract: `configs/gatgru/feature_contract_v01.json`, `modeling-common/shared_feature_contract.py`.
- PPO notebook: `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`.
- Scientific gate và trạng thái: `docs/pre_ppo_gate.md`, `research/THESIS_STATUS.md`, `research/THESIS_RESEARCH_HANDOFF.md`.

## Trạng thái RQ

- RQ1: có model, contract, checkpoint và nhiều evidence forecasting; cần giữ tách biệt các biến thể v01/v05 và không suy diễn từ artifact chuẩn bị.
- RQ2: có simulator, observation bridge, replay và action-support evidence; chưa có cơ sở để chứng nhận đầy đủ sim-to-real hoặc toàn bộ joint-action domain.
- RQ3: có environment/notebook và smoke/handoff artifacts; chưa có bằng chứng công bằng, đầy đủ để kết luận Predictive PPO vượt các baseline.

## Các giới hạn chính

Observation domain còn missing/không đồng nhất ở một số service/edge; Redis trace rows không được coi là bằng chứng traffic bằng không. D1 action support hạn chế và các cửa sổ telemetry không mặc nhiên là các trial độc lập. Readiness/API ACK/Available phải giữ là các mốc khác nhau.

## Quy tắc sử dụng

Không chạy local neural/PPO training, không mở sealed TEST, không mutate K3s. Kaggle và K3s chỉ chạy theo hướng dẫn trong `09_FINAL_ACTIONS/` sau khi preflight và phê duyệt tương ứng hoàn tất.
