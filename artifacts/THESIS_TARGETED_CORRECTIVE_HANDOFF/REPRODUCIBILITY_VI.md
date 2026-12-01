# Hướng dẫn tái lập

## Lệnh offline đã chạy

```text
python research/corrective_offline_validation.py --repo . --v6-zip C:/Users/pc/Downloads/d1_train_only_v6_replay.zip --out artifacts/THESIS_TARGETED_CORRECTIVE_HANDOFF
python artifacts/THESIS_TARGETED_CORRECTIVE_HANDOFF/latency/latency_correction_experiment.py --source artifacts/THESIS_TARGETED_CORRECTIVE_HANDOFF/source/immutable_v6/modeling-common --output artifacts/THESIS_TARGETED_CORRECTIVE_HANDOFF/latency/latency_correction_result.json
python -m pytest -q tests/test_gd075_scientific_gate.py
python -m py_compile research/ppo105d_v2/scientific_gate.py artifacts/THESIS_TARGETED_CORRECTIVE_HANDOFF/latency/latency_correction_experiment.py
```

Kết quả regression gate: **11 passed**. Không có local neural/PPO training và
không có live Kubernetes mutation/load generation.

## Hợp đồng dữ liệu

- Fit chỉ trên D1 TRAIN.
- Evaluation là D1 VALID development, một execution correlated.
- Sealed D1 TEST không được truy cập.
- Simulator baseline là frozen v6; candidate cadence 0.1 s chỉ là controlled
  research experiment và không thay baseline.

## Dependency snapshot

Môi trường thực thi sử dụng Python 3.10, `numpy`, `torch`, `pytest` và các
dependency đã có trong workspace. Không cài thêm package trong corrective run.
Phiên bản runtime cụ thể được ghi lại bằng lệnh:

```text
python --version
python -c "import numpy, torch, pytest; print(numpy.__version__, torch.__version__, pytest.__version__)"
```
