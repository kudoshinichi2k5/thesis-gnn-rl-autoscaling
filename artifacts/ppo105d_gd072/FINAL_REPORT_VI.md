# GD072 — Feature Contract v2 và handoff PPO 105D

## Kết quả thực hiện

Đã triển khai `configs/gatgru/feature_contract_v02.json` với đúng 10 node features và 3 dynamic edge features. Mỗi feature có meaning, unit, cửa sổ thời gian, source population, nguồn Prometheus/Jaeger/Kubernetes, cách sinh simulator, quan hệ với action, missingness, TRAIN/VALID availability, bằng chứng và giới hạn khoa học.

Đã thêm:

- `research/ppo105d_v2/observation_adapters.py`: real/simulator adapters dùng chung tensor order, causal history 18 bins và 105D integration; fail-closed khi thiếu channel hoặc lineage.
- `tests/test_feature_contract_v02.py`: kiểm tra contract cardinality, missing-channel rejection, timestamp causal history và đường đi predictor → 105D.
- `notebooks/gatgru/GATGRU10X3_FEATURE_CONTRACT_V02_RETRAIN_KAGGLE.ipynb`: notebook Kaggle-only để fit scaler trên TRAIN, đánh giá VALID và lưu checkpoint v2 mới; mặc định không execute và không load checkpoint cũ.
- `FEATURE_FIDELITY_REPORT_VI.json` và `PROVENANCE_MANIFEST.json`.

## Quyết định khoa học

`NO_GO_FOR_PPO_105D`.

Đây là NO_GO có nguyên nhân cụ thể, không phải do thiếu thêm audit chung. Các blocker độc lập là:

1. `mem_mib`, `net_rx_kBps`, `net_tx_kBps`: dữ liệu thật có kênh lịch sử nhưng simulator chưa có action-response model đã calibration.
2. `call_rate`, `call_ratio`, `edge_latency_p95_ms`: chưa có dynamic caller/callee identity và paired edge tensor đầy đủ.
3. `rps_in`, latency và các feature dẫn xuất: stage-event simulator chưa chứng minh cùng semantics với sampled Jaeger.

## Runtime và bằng chứng

Không truy cập sealed D1 TEST, không train neural/PPO local, không sửa checkpoint cũ, không mutate Kubernetes. Trong checkout hiện tại không có `d1_train_only_v6_replay.zip` hay paired v2 TRAIN/VALID tensor để tính fidelity metrics. Runtime adapter tests chưa chạy được vì Python hiện tại thiếu `numpy`; JSON/AST/compile checks đã thực hiện.

## Gate tối thiểu còn lại

Thu thập một experiment TRAIN có timestamp action, Prometheus memory/network đầy đủ, Jaeger caller-callee identity động và provenance/query hashes. Fit observer/scalers trên TRAIN, đánh giá untouched VALID, báo cáo coverage/uncertainty từng feature, không leakage, forecast shift so với TRAIN reference error và acceptance cho counterfactual action response. Chỉ sau khi tất cả đạt mới retrain checkpoint v2 trên Kaggle và nối vào PPO 105D.
