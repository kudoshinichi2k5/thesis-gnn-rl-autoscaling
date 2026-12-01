# V4.2 Mixed Initial — read-only deployment handoff (development candidates)

This package contains existing trained policies, not a training notebook. All policies are from seed 2026 at the same budget of 32,768 steps. They are **research-only, not approved for live scaling**. No cluster mutations or load generator are implemented here.

## Files and usage
- `models/`: latest GAT–GRU PPO (105D), persistence PPO (105D), reactive PPO (65D) and frozen GAT–GRU checkpoint. The PPO weights are for inference, not training resume.
- `shared_observation_functions.py`, `policy_representation.json`: exact exported training contract. The predictor modules are copied from the verified D1 replay package.
- `shadow_policy.py`: read-only inference on a caller-validated snapshot. Defaults to official SB3-Contrib `MaskablePPO.load/predict` with the action mask. `--backend torch` is an independent, exact-architecture numerical reference, not a general loader.
- `reference/synthetic_snapshot.json`: simulator-generated fixture, **not live telemetry**. `reference/numerical_replay_check.csv`: 24 episode-level matches across the three policies. No individual logged action trace was available in these archives; this check matches aggregate return, latency proxy, cost and UP/DOWN counts, not action-by-action identity.
- `reference/development_comparison.csv`: all latest development rows and heuristic baseline rows from both archives. `reference/*manifest.json`: original research-only manifests.
- `sha256.json`: byte hashes of packaged code/model/reference files, excluding itself. Load only these trusted artifacts. The original predictor uses PyTorch pickle loading after hash verification.

Use a separate local environment (CPU); install dependencies compatible with the actual Kaggle runtime: SB3 and SB3-Contrib 2.9.2, PyTorch 2.11.0+cpu, numpy and pandas. Resolve availability with the actual target platform; do not silently substitute versions. No training required.

```bash
python shadow_policy.py reference/synthetic_snapshot.json --backend torch
# On a target with the matching SB3 runtime:
python shadow_policy.py reference/synthetic_snapshot.json --backend sb3
```

The Torch reference was executed locally; SB3 is not installed in the local analysis runtime and its backend is not end-to-end tested here. Compare outputs for the fixture, then for historical/live snapshots. The input flag `telemetry_valid` is NOT a validator: only a caller that actually validates causal timestamps, missingness, identity, measurement windows and freshness may set it. The script never sends API requests. Do not substitute an arbitrary zero or silently reuse a stale observation.

## Contract
18 causal completed 10s bins; node 18x11x10 and edge 18x15x3, exact service/edge ordering in JSON. CPU is application-container cores over trailing 40s, divided by physical pod CPU requests in the operational features; GAT–GRU uses its original preprocessing. Jaeger sampled spans are not unsampled request rate. Preserve sampled span population and delta convention; verify against original acquisition code, including zero/fill rules. The historical `replicas` node feature is available replicas. Operational ready and physical are separate. Redis fixed at 1. 90s cooldown, 30s decisions, Discrete(21): 0 HOLD, odd ids DOWN, even ids UP for ordered service list. Simulator budget 18 is not proof of live schedulability; independently validate live admission and resource requests before eventual active use. No HPA and PPO may control the same target simultaneously in active mode.

## Next step
See `AGENT_TASK.md`. Run only read-only diagnostics now. Final multi-seed training and active benchmark are separate stages after action scope is accepted and deployment compatibility is checked. If telemetry semantics cannot be reproduced, report the exact blocker instead of claiming live readiness.

## Bộ thu thập read-only V4.2 (bổ sung)

`live_read_only_collector.py` gọi lại collector Prometheus/Jaeger hiện có trong repo và preprocessing `forecast_data.py`; không tự định nghĩa metric mới. Script chỉ dùng `kubectl get` cho deployment/pod/HPA/event, kiểm tra CPU request theo contract và từ chối suy schedulability từ simulator budget. Cần quyền đọc telemetry/Kubernetes trên host mục tiêu. Mọi lỗi truy cập, thiếu span/resource, mất event cooldown, tensor sai hoặc timestamp cũ đều dừng.

```powershell
python V42_SHADOW_HANDOFF/live_read_only_collector.py `
  --prometheus http://<observability-host>:9090 `
  --jaeger http://<observability-host>:16686 `
  --namespace online-boutique `
  --out artifacts/V42_FINAL_READINESS_HANDOFF/live_shadow_session.json
```

Backend mặc định là official SB3-Contrib. `--backend torch` chỉ để kiểm tra numerical reference offline; không thay thế xác nhận runtime chính thức. Fixture `reference/synthetic_snapshot.json` là synthetic, không dùng làm dữ liệu live hay kết quả nghiên cứu.

Khi endpoint/Kubernetes truy cập được, mặc định tối đa 20 chu kỳ bóng cách nhau 30 giây. Mỗi chu kỳ hợp lệ ghi một dòng JSONL chi tiết; file `--out` ghi số chu kỳ hợp lệ, lý do bỏ qua và số quyết định theo policy. Nếu nguồn bắt buộc lỗi, script dừng sớm và không lặp truy vấn vô ích.
