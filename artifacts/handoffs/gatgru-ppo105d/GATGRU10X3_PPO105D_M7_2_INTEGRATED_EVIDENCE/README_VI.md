# M7.2 — Tổng hợp evidence + source cho GAT–GRU 10+3 → PPO 105D (23/11/2026)

**Mô hình chính:** frozen GAT–GRU (11 nodes, 10 selected node features, 15 graph edges, 3 selected edge features) → dự báo +30/+60s → 40 features (10 stateless scalable services) + 65D reactive = MaskablePPO 105D. `redis-cart` vẫn tham gia GAT nhưng không scale. PPO decisions mỗi 30s. **Không phải bản reactive 65D hay DL 3-feature 89D.**

## Kết quả kiểm tra (không phải PPO training)

- `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb` được đưa vào cùng repo handoff; 26 cells / 14 code cells, AST PASS. Một notebook duy nhất: `PREFLIGHT`, `SMOKE`, `TRAIN`, `EVALUATE`.
- Unit/integration tests: **24/24 PASS** trên môi trường kiểm toán (Python 3.13, NumPy/PyTorch có sẵn). Simulator động lực giữ nguyên; test ledger so sánh snapshot với source simulator trước instrumentation.
- D1 TRAIN replay: CPU macro MAE **0.027689 cores**; sim-ready vs real-*available* macro MAE **0.000870 replicas**.
- D1 VALID replay: CPU macro MAE **0.023126 cores**; sim-ready vs real-*available* macro MAE **0.011744 replicas**.
- Cả TRAIN và VALID có **0/3150 edge-bin** sở hữu caller→callee count mô phỏng. Đây là **lỗi thiếu cảm biến cấu trúc**, không phải zero-rate của RPC.
- Đối với *một* run D1 TRAIN, dữ liệu thật có **211 × 11** node-grid entries; `service_metrics` có 2107/2321=**90.78%** ô (không có Redis Jaeger server spans); `edge_metrics` có 2947/3165=**93.11%** ô (không có cartservice→redis-cart spans). D1 VALID lần lượt **2076/2321=89.44%**, **2916/3165=92.13%**. Các con số này là presence của CSV records, **không phải sampling coverage hay measurement parity**.
- `forecast_data.py` TRAIN đã **reindex rồi điền 0** cho `service_metrics`/`edge_metrics` thiếu; phải coi đây là quy ước tiền xử lý của checkpoint, không phải bằng chứng tỷ lệ RPC bằng 0. `redis-cart` dùng plain TCP, không có Jaeger HTTP/gRPC server spans trong campaign này.
- **Quan trọng:** `load-testing/collect_metrics.py` ghi `node_metrics.replicas` từ `kube_deployment_status_replicas_available`, **không phải readyReplicas**. So sánh READY simulator với AVAILABLE K3s là proxy comparison. Chuẩn hóa parity phải sử dụng AVAILABLE theo semantics gốc hoặc trình bày sai khác.
- Feature converter theo `forecast_data.py`: `mem_mib = mem_bytes / 2**20`, `net_rx_kBps = net_rx_bps / 1024`, `net_tx_kBps = net_tx_bps / 1024`, `rps_in = sampled_service_count / 10s` với `correct_coverage=False` mặc định; `call_ratio = sampled edge call_rate / sampled caller service RPS` khi mẫu có RPS>0.
- D1 TRAIN `capacity_events.jsonl`: có `action_start`, `command`, `action_end`, snapshots 5–7s. Đã trích **interval-censored** command→READY/AVAILABLE cho `productcatalogservice`: UP 1→2 `(0.764, 6.232]s`, UP 2→3 `(6.278,12.626]s`, DOWN 3→1 `(0,0.845]s`. Chỉ một run; chưa fit simulator dynamics.

**Kết luận:** `ppo_105d_training_authorized=false` vẫn giữ nguyên. Không có `certified_gatgru_history.py`, `sensor_parity_evidence.npz` hay `sensor_parity_manifest.json` được chế tạo. Không có PPO local training.

## Hướng dẫn thao tác — một lần, không tách lẻ

### A. Ghép phần đã kiểm tra vào repo (sao lưu hoặc git commit hiện tại trước)

ZIP này có path layout đúng: `modeling-common/`, `research/`, `tests/`, `scripts/`, `docs/`, `evidence/`, `notebooks/rl/`, `configs/gatgru/`. Giữ nguyên source trong repo nếu đã có chỉnh sửa mới hơn; **không ghi đè bừa**. Bản `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb` là bản chính, không đổi architecture/reward/physics.

```powershell
$env:PYTHONPATH = 'modeling-common'
python -m unittest discover -s tests -p 'test_*.py' -v
```

### B. Phân tích offline, không dùng GPU hoặc Kaggle

```powershell
python research/audit_10x3_replay_domain.py --train-nodes evidence/replay_full/train/observation_windows.csv --train-edges evidence/replay_full/train/real_edge_telemetry_separate_domain.csv --valid-nodes evidence/replay_full/valid/observation_windows.csv --valid-edges evidence/replay_full/valid/real_edge_telemetry_separate_domain.csv --out evidence/observation_domain_audit.json
python research/audit_historical_10x3_coverage.py --train-dir evidence/real_d1/train --valid-dir evidence/real_d1/valid --out evidence/historical_10x3_availability.json
python research/audit_k3s_transition_intervals.py --events evidence/real_d1/train/capacity_events.jsonl --out evidence/k3s_transition_intervals_train.json
```

### C. Kiểm tra Prometheus/Jaeger thực trên `node-observability`

Chạy ở node có thể truy cập Prometheus (`:9090`) và Jaeger (`:16686`), **không cần thu lại workload**:

```bash
python3 scripts/probe_k3s_10x3_sources.py --prometheus http://127.0.0.1:9090 --jaeger http://127.0.0.1:16686 --out k3s_observation_probe.json
```

Nếu dịch vụ nằm trên máy khác, truyền URL đến đúng host. Trả về metric presence, không phải dữ liệu hội tụ policy và **không tự bật PPO gate**.

## Quyết định nghiên cứu tiếp theo (ưu tiên thứ tự)

1. **Bằng chứng Pod transition đã có:** trích *tất cả D1 TRAIN* `capacity_events.jsonl` (nếu còn đủ), fit distribution/interval per service/scale direction, sau đó xác nhận độc lập trên VALID events nếu có. Không suy ra delay tất cả 11 services từ một `productcatalogservice` run.
2. **Tận dụng metric sẵn:** chạy script probe. Nếu có Istio `istio_requests_total` và histograms với reporter/labels, có thể kiểm tra RPC full metric domain; không đồng nhất chúng với sampled Jaeger spans của checkpoint. Resource CPU/memory/network phụ thuộc selectors gốc (app-only CPU, network eth0) và Pod aggregation.
3. **Bịt thiếu caller–callee events:** truy vết span parent/child hoặc instrument explicit outgoing RPC IDs; mapping *logical stages* của `boutique_request_paths.py` không phải graph RPC chính xác. TRAIN-only hiệu chỉnh cách một RPC được sampled, kiểm tra timestamp skew, coverage, edge ratio và latency.
4. **Đánh giá rollout có can thiệp:** paired D1 TRAIN actions, đánh giá trên VALID. Cần kiểm tra cả measurement parity và fidelity của transitions **dưới action mới**, không chỉ replay factual. Test frozen GAT–GRU forecast drift +30/+60; only then create signed, hash-bound evidence for notebook preflight.
5. **Sau khi evidence thật PASS:** dùng đúng **một notebook** `GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`: PREFLIGHT→SMOKE 512→TRAIN/resume→EVALUATE trên Kaggle. Reactive 65D chỉ là baseline sau khi mô hình chính chạy được.

## Giới hạn

- Chỉ một run TRAIN Pareto và một run VALID Pareto trong bundled replay/raw diagnostics. Không khẳng định generalization qua NHPP/MMPP/ONOFF; *rộng hơn cần đủ raw runs*.
- Simulated invocation count và stage latency là **các miền đo khác** Jaeger sampled spans; không tính MAE stage-vs-Jaeger như parity.
- Test PASS là software correctness, **không chứng minh calibration, action realism, SLO thực hay readiness của model cuối**.
- Đừng tạo các artifact `certified_*` giả để vượt gate. Notebook sẽ tiếp tục ghi `NO_GO` cho đến khi có evidence hợp lệ.
