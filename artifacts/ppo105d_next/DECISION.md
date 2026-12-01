# Quyết định PPO105D — 24/11/2026

## Kết luận

- **105D full train: NO_GO.** Chưa có sensor action-conditioned tương đương D1 cho 10 node + 3 edge. Simulator có 0/3150 edge attribution rows ở cả TRAIN và VALID; stage RPS/latency không phải sampled Jaeger span. Không tạo `sensor_parity_manifest.json` hay `sensor_parity_evidence.npz` giả.
- **65D: ENGINEERING_SMOKE_READY trên Kaggle.** Notebook reactive có environment, mask, checkpoint và resume; đây không phải kết quả thesis.
- **89D: ENGINEERING_SMOKE_READY_SECONDARY trên Kaggle.** Notebook có smoke/resume nhưng là two-head 3-feature, không thay thế 105D và không được tuyên bố thắng HPA/105D.

## Đã thực hiện và kiểm tra

P0 inventory và provenance đã ghi trong `contract_inventory.json`; P1 lập bảng 13 feature trong `feature_identifiability.json`; P2 giữ gate fail-closed; P3 ghi hướng dẫn Kaggle; P4 giữ D3 immutable và thêm regression readiness floor; P5 tạo packet này. Regression packet kiểm tra không dùng sealed TEST, không train và không nhầm 89D với 105D. Hai hàm regression đã chạy trực tiếp và PASS; `pytest` chưa chạy được vì Python môi trường hiện tại không có module `pytest`.

## Rủi ro còn lại

Thiếu identity caller-callee động, edge latency, Jaeger-equivalent rates/latencies và lineage runtime của memory/network. Không được suy ra sampling probability từ cấu hình 10%, không được điền zero như giá trị vật lý, và không được fit 69.2s từ một lần D3.

## Việc tiếp theo ưu tiên

1. Xây instrument nhỏ trên đúng VM/service để ghi trace identity, sampled spans, memory/network và available replicas trong cùng clock/bin 10s; chạy TRAIN-fit và VALID audit độc lập.
2. Chỉ khi đủ parity metrics và manifest reviewable mới mở lại 105D preflight.
3. Trong lúc chờ, chạy smoke 65D/89D trên Kaggle và giữ nhãn engineering.

## Lệnh tạo handoff cuối

```powershell
Compress-Archive -Path artifacts/ppo105d_next/contract_inventory.json,artifacts/ppo105d_next/feature_identifiability.json,artifacts/ppo105d_next/DECISION.md,artifacts/ppo105d_next/KAGGLE_README_VI.md,tests/test_ppo105d_next_packet.py,configs/gatgru/feature_contract_v01.json,notebooks/rl/train_ppo_reactive_65d_kaggle_resumable.ipynb,notebooks/rl/train_ppo_predictive_89d_kaggle_final.ipynb,notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb -Destination artifacts/ppo105d_next/PPO105D_FINAL_HANDOFF.zip -Force
```

Lệnh trên chỉ đóng source cần thiết và không bao gồm private keys, secrets hay sealed TEST.
