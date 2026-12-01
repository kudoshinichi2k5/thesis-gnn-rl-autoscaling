# Bản đồ bằng chứng cho luận văn

| Phần luận văn | Artifact hiện có | Trạng thái |
|---|---|---|
| Phương pháp graph/time-series | `configs/gatgru/feature_contract_v02.json`, graph metadata | Đã định nghĩa 10+3 và thứ tự graph |
| Nguồn D1 TRAIN | `train/v6_manifest_verified.json`, `train_coverage_report.json` | Đã xác minh SHA/11 runs/234 files |
| D1 VALID | `valid/valid_coverage_report.json` | Có 1 run; edge coverage 0.921327; thiếu action events |
| Missingness/identity | `train_*_identity_coverage.csv`, `valid_*_identity_coverage.csv` | Đã tách riêng, redis/edge thiếu không bị biến thành zero observed |
| Action support | `action_support_train.json`, `action_support_valid.json` | TRAIN planned-only; VALID chưa có artifact |
| Simulator integration | `research/ppo105d_v2/observation_adapters.py`, tests | Software path có; scientific parity chưa có |
| GAT-GRU retraining | `notebooks/gatgru/GATGRU10X3_FEATURE_CONTRACT_V02_RETRAIN_KAGGLE.ipynb` | Kaggle-ready, chưa execute |
| PPO outcome | consolidated 105D notebook / GD071 reports | Chưa train; không được gọi là benchmark |

Các claim kết quả cuối chỉ được viết sau khi có raw evidence, source hashes, TRAIN-fit/VALID-evaluation và uncertainty; không suy ra từ shapes hoặc manifests.
