# UPDATE — 25/11/2026: Persistence ablation completed; development exit

Current update supersedes conflicting next-step instructions in the archived history below. One week remains. No new diagnostic training or environment redesign planned. No multi-seed until final experiment protocol freeze.

## Verified single-seed mixed initial ablation
- Sources: `results (9)(1).zip` and `results (10)(1).zip`; 9/9 checkpoint SHA256 matches. All three latest policies trained 32,768 steps, seed 2026; same environment hashes, calibration, representation, autonomous replay summary and 547 episode schedule rows. Persistence entire session 206.43s.
- Mean development return: GAT-GRU -1.92811645, persistence -2.27606404, reactive -3.16748863; MIN_REPLICAS -2.612736. GAT-GRU reduces penalty magnitude 15.3% vs persistence and 39.1% vs reactive. Mean bin p95 proxies 802.747/849.116/864.105 ms; CPU request core-seconds 2912.156/2845.031/2882.438; mean backlog 24.836/39.562/56.187. GAT-GRU improves mean backlog but uses more CPU and more actions (192 vs 116 vs 14 over 480 decisions).
- GAT-GRU return exceeds persistence only in NHPP (both initial modes, 2/8 scenarios); no stable cross-workload or multi-seed claim. No latency or SLO claim for real K3s. Scientific GO and deployable remain false.
- Best and latest GAT-GRU/persistence both at 32768; reactive latest is primary, best 24576 secondary. Do not choose final test checkpoint retrospectively.

## Current architecture and scope decision
Keep V4.2 Mixed Initial, frozen GAT-GRU, 65/105D observable contract, 30s decisions, 90s cooldown, fixed traces, 50/50 recorded/minimum reset, reward unchanged. Discrete21 means at most one service per interval; recommended to freeze for the one-week scope subject to user/supervisor acceptance of the deviation from original MultiDiscrete10. Joint-action requirement if mandatory is a real scope blocker; must retrain all comparable methods if changed, no silent switch.

## New artifact: V42_SHADOW_HANDOFF.zip
Contains three latest existing policies, frozen predictor, exact preprocessing and observation contract, read-only inference wrapper, reference comparison, synthetic fixture, numerical replay and one-shot agent task. Numerical torch replay matched all 24 episode-level outcomes (return, mean latency proxy, CPU cost, UP/DOWN counts); max absolute return discrepancy < 9e-15. This is not live telemetry, no action-by-action source trace available, no SB3 backend end-to-end test locally. Official SB3 load/predict must be checked on target. Never use the synthetic fixture as live evidence.

## Next 5 work packages
1. Read-only collector/observation parity and shadow inference; send agent package, no mutations.
2. Freeze action scope and benchmark protocol (real SLO, seeds, independent evaluation traces, cost metrics, native HPA configuration, fallback and rollback, fixed checkpoint rule) before final experiment. Can prepare in parallel with step 1.
3. Final simulation multi-seed experiment once frozen. No tuning on evaluation. Historical D1 development shares traces, and frozen predictor fit used all D1 TRAIN. Sealed TEST is not accessed in this update.
4. Authorized K3s pilot, then matched real benchmarks vs native HPA. If live parity/safety fails, do not scale; report simulation-only scope and limitations.
5. Finish report, thesis tables, analysis, slides and reproducibility.

No new measurements, local training, live mutation or formal multi-seed experiment performed in this update.

---
# Archived preceding history

# Cập nhật hiện hành — Mixed Initial V4.2 (25/11/2026)

**Ưu tiên đọc phần này trước lịch sử phía dưới.** Giữ V4.2 physical environment, frozen GAT–GRU 10+3, MaskablePPO, observable 65/105D, Discrete(21), reward và fixed traces. Chưa multi-seed development; chỉ final experiments. Action space gốc MultiDiscrete 10 services vẫn cần chốt, không tự đổi trong ablation này.

## Kết quả paired comparison cũ (3 seeds đã chạy trước yêu cầu single seed)
Latest development mean P −2.7634, R −2.7364, MIN_REPLICAS −2.6545. Predictive không UP. Không lặp lại 3 seeds.

## Mixed Initial: results (9)(1).zip
- 1 seed 2026, 32768 timesteps/policy, 542.95 s total, cả hai TARGET_REACHED. 6/6 SHA256 checkpoint khớp. Matched training inventory 32768 decisions/policy, zero invalid, 16208 minimum + 16560 recorded transitions/policy. Reset recorded/minimum 50/50 design, không phải xác suất đo. 4 development traces x 2 modes; 7 fit traces x 2 modes; chưa độc lập.
- Latest Predictive −1.9281164502, Reactive −3.1674886338, best Reactive −2.6440656063 tại 24576; Predictive best=latest. Initial −4.35017 và −9.52667 tương ứng. 39.1% giảm độ lớn penalty P vs R, không phải 39% QoS thực. Mean latency proxies 802.747 vs 864.105ms; CPU-request core-seconds 2912.156 vs 2882.438; terminal backlog 18.930 vs 100.938; mean scale operations 24 vs 1.75. P UP89 DOWN103 trên 480 decisions; Pareto scale 60/60 cả hai modes. MMPP/ONOFF minimum HOLD reward 0; P có unnecessary churn. Không coi là real client p95.
- Inference-only persistence substitution trên chính P weights đạt −1.900346 trên development, −1.885147 fit vs GAT–GRU −1.928116 / −1.887346. Chưa chứng minh giá trị forecast GAT–GRU; distribution shift và khác input size giữa P/R là confound. Cần train Persistence PPO 105D cùng init/seed/steps, cùng 65D và 40D repeated latest CPU/RPS, không dùng future data. So sánh latest với 2 policy cũ; best secondary. Không cần train lại P/R, không checkpoint input.
- Notebook tiếp theo: GATGRU10X3_PPO_V42_PERSISTENCE_ABLATION_SINGLE_SEED.ipynb. Source cell 13 unchanged; compile PASS; 480 matched numerical transitions, observation/masks/forecast values PASS. No SB3 training locally. Direct two Kaggle inputs unchanged. Output GATGRU_PPO_V42_PERSISTENCE_ABLATION_RESULTS.zip.
- Sau ablation chốt kết luận forecast, kiểm tra action-space scope và live observation parity; không sửa capacity/reward chỉ để P thắng. Scientific_go=false, deployable=false; no new cluster mutation or sealed TEST access. Final multiseed after freeze.

## Latest development metrics from archive

| policy                     |   episode_return |   mean_bin_p95_proxy_ms |   terminal_backlog |   cpu_request_core_seconds |   scale_operations |
|:---------------------------|-----------------:|------------------------:|-------------------:|---------------------------:|-------------------:|
| HOLD                       |         -4.93963 |                 752.656 |           100.319  |                    3343.5  |               0    |
| MIN_REPLICAS               |         -2.61274 |                 864.961 |           100.938  |                    2755.69 |               2.25 |
| PREDICTIVE_CPU             |         -6.81501 |                 649.977 |             0      |                    4228.97 |              13    |
| PREDICTIVE_PPO             |         -1.92812 |                 802.747 |            18.9298 |                    2912.16 |              24    |
| PREDICTIVE_PPO_PERSISTENCE |         -1.90035 |                 802.133 |            18.9298 |                    2906.81 |              23.25 |
| REACTIVE_CPU               |         -6.61153 |                 654.723 |             0      |                    4183.03 |              12    |
| REACTIVE_PPO               |         -3.16749 |                 864.105 |           100.938  |                    2882.44 |               1.75 |

---
# Lịch sử trước Mixed Initial (không thay thế trạng thái hiện hành)

# HỒ SƠ TỔNG HỢP KHÓA LUẬN — SAU V4.2 (25/11/2026)

**Predictive Microservices Autoscaling using Edge-aware GAT–GRU and MaskablePPO on Kubernetes**

## 0. Đọc tài liệu này như thế nào

Phần I dưới đây là trạng thái có hiệu lực hiện nay, bao gồm lịch sử Environment bổ sung từ các khung chat ngày 19–24/11, kết quả V4.2 và quyết định mới của người nghiên cứu: chỉ một seed ở development; multi-seed dành cho thực nghiệm chính thức cuối cùng. Phần II lưu nguyên báo cáo chi tiết sau V4.1 để bảo toàn tất cả số liệu, handoffs, các lần thu metrics, feature ablations và tài liệu tham khảo. Các nhận định “hiện tại”, “tiếp theo”, “chưa chạy” trong Phần II là lịch sử, không phải kế hoạch có hiệu lực. Một số nhánh trước 24/11 được truy hồi từ tóm tắt chat, chưa có đủ source/results để tái lập độc lập; không suy diễn rằng tất cả đều là implementation đã chạy.

# PHẦN I — TRẠNG THÁI HIỆN HÀNH VÀ LỊCH SỬ BỔ SUNG

## 1. Bài toán gốc và đích đến

Kết hợp DL dự báo RPS/CPU của microservices với PPO quyết định horizontal scaling. Đối tượng Google Online Boutique, 11 services, 10 stateless services điều khiển được, redis-cart cố định một replica. Mục tiêu là cân bằng client-facing latency/SLO, tài nguyên cấp phát, throughput/errors và ổn định scaling. Đóng góp cần chứng minh là giá trị gia tăng của forecasting đối với controller, không phải độ phức tạp của Digital Twin. Không train neural model trên local, không retrain GAT–GRU đang đóng băng, không nhúng checkpoint PPO vào lần fresh training. Không đưa đáp án hoặc trạng thái ẩn không đo được vào agent. Không sửa reward chỉ để ép UP/DOWN/HOLD.

RQ1: forecasting accuracy và giá trị của graph. RQ2: môi trường xấp xỉ đủ cho mục đích điều khiển và observation tương thích deployment. RQ3: predictive PPO vs reactive PPO/heuristics trong simulation, sau đó controller thật vs native HPA. Quy trình: dữ liệu thật → GAT–GRU → simulator → PPO development → chốt thiết kế → thực nghiệm multi-seed → shadow-mode/inference → real-world evaluation. Có thể xây/kiểm tra read-only adapter song song trước khi chạy thực nghiệm chính thức; không thực thi scaling trên cụm khi chưa có phê duyệt.

## 2. Hạ tầng, metrics và provenance

OpenStack: K3s ba node node-app, node-app-worker-1, node-app-worker-2; Locust node-loadgen và Prometheus/Grafana/Jaeger node-observability nằm ngoài cluster; ServiceLB HTTP/80; cAdvisor/Prometheus, Istio/Envoy tracing, Kubernetes API, client logs. Workload NHPP, MMPP, ON/OFF, Pareto. Canonical order: frontend, adservice, cartservice, checkoutservice, currencyservice, emailservice, paymentservice, productcatalogservice, recommendationservice, redis-cart, shippingservice. 15 directed edges theo model contract.

| Đợt | Quy mô | Mục đích/giới hạn |
|---|---|---|
| D0 | 32 runs, 24 TRAIN/4 VALID/4 TEST, 3661/609/611 windows | Forecasting; historical HPA, không xác định counterfactual scaling. TEST D0 đã xem lịch sử. |
| D1 | 30 executions, 11 TRAIN/8 VALID/8 sealed TEST/3 CONTROL | Calibration, fine-tune, intervention; TRAIN 22 UP+1, 11 reset DOWN−2, 297 HOLD components. Thiếu isolated DOWN−1 và joint-action evidence. VALID đã dùng adaptive development. |
| D2 | 6 diagnostics | Lifecycle, chủ yếu frontend/currencyservice. |
| Pilot v5 | 4 arms HOLD1/UP/HOLD2/DOWN; 2368 sessions, 13712 operations, 743 inventory observations | Continuous observation; fixed order, không phải randomized matched causal evidence. |
| P2 | Kế hoạch | Không đếm là đã thu. |
| D3 B7_11001 | 2 completed matched runs, Pareto seed 11001, 600s/arm, 1800 planned events và 11964 client rows/arm | Recommendationservice 1→2 vs HOLD, baseline restored. Anchor 240s, API request 243.434, ACK 243.758, Pod Ready 309.189, sampled Available 312.953. Chỉ một cặp; không chứng minh scale luôn cải thiện latency. |

D1 TRAIN-only hiện dùng 7 calibration/fit runs, 4 development runs. Cả bốn dev arrival traces trùng với population fit; predictor đã fit trên D1 TRAIN. Không gọi đây là independent workload generalization, không mở sealed TEST trong development. Sampled Jaeger spans khác unsampled service RPS; zero fill là quy ước không phải đo zero. Desired/Ready/Available/physical khác nhau. CPU requests/limits khác CPU usage; mean bin-level p95 proxy khác actual episode client p95. In-flight HTTP outstanding khác simulator backlog. D3 chưa cần đo lại chỉ vì một bảng join chưa có.

## 3. Deep Learning: lịch sử, contract và bằng chứng

D0: preprocess, GRU/LSTM/persistence, node feature selection, graph/edge ablations, edge controls, Optuna/final selection. D1 fine-tune frozen original 10+3, 2002 windows/14 epochs; Huber train loss 0.027303→0.014484 (không phải held-out accuracy). Nhánh 3-feature/two-head được thử để giảm feature mismatch nhưng không đủ cải thiện, trở về frozen 10+3. D0 VALID RPS MAE persistence/GAT–GRU/LSTM = 1.3166/1.0101/0.9955; CPU = .02227/.01368/.01391 cores. GAT–GRU tốt hơn persistence, không thắng mọi LSTM metric. Chi tiết D0/D1 và ablation ở Phần II.

- Input node `[B,18,11,10]`: rps_in, rps_in_delta, rps_per_replica, latency_p50_ms, latency_p95_ms, cpu_cores, mem_mib, net_rx_kBps, net_tx_kBps, replicas.
- Input edge `[B,18,15,3]`: call_rate, call_ratio, edge_latency_p95_ms.
- History 180s, bins 10s, CPU trailing 40s; output `[B,6,11,2]` RPS/CPU tại +10…60s. PPO lấy 10 services × 2 horizons (+30/+60s) × 2 targets, CPU30/RPS30/CPU60/RPS60 theo từng service. Inference mỗi decision trên history mới, không future ground truth, không replay forecast cố định. Frozen SHA256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`.

## 4. Toàn bộ các nhánh Environment (không chỉ Reduced V1–V4.2)

| Nhánh | Thay đổi/động cơ | Kết quả, quyết định |
|---|---|---|
| Digital Twin v1–v11.10 | Grey-box graph, resource/queue, lifecycle, latency/MDN, calibration/gates | v11.9 14/17 internal gates; startup, conditional rollout skill và SLO calibration chưa đạt. Changelog nhỏ chưa đầy đủ. |
| Restricted control-oriented twin | 5 services, MultiDiscrete([3]*5), 243 tổ hợp | Historical chat ghi 22/80 supported cells, thiếu downscale; không phù hợp phạm vi 10 services. |
| Phase-based ARX/Ridge | 99 variable-duration phase transitions | History-based regression không cung cấp fixed-step counterfactual đáng tin; không dùng chính thức. |
| Fixed-step Dynamics v1 | 11 executions, 2310 rows 10s, 770 windows 30s, 33 commands | So sánh persistence/history/action-conditioned; history-only tốt hơn trong một số kiểm định, action gain chưa rõ. |
| Expanded Development Dynamics v2 | 19 executions, 4620 rows, 1540 windows, 169 commands, 65 action groups; base + residual effect | Thiếu counterfactual support; 8 VALID bị dùng development. |
| Grey-box Transition v1 | Per-action regressions | 748 eligible windows, HOLD 726, UP 22, DOWN 0. Sparse action evidence. |
| Grey-box Transition v2 | Shared action regression | Comparable coverage 367/748, UP 4/22; action gain ~0.26ms, error interval coverage 0% (theo lịch sử chat); artifact được nhắc `greybox_calibration_v2_results.zip`. Loại regression-heavy branch. |
| Profile v1 | State/configuration lookup | Schema/predictor/inventory coverage không đủ. |
| Profile v2 | Lookup/interpolation và history preprocessing | 2092 encoded bins/cohorts, 1344 histories, 743 pilot inventories, 61 tests; factual inference được nhưng counterfactual rollout blocked. |
| CPU-oriented | Thu hẹp modeling về CPU/resource | Hướng trung gian; không xem là PPO production-ready. |
| Reference Replay / reduced-order proposal | Historical observation/reference | Diagnostic; replay cố định không phản ánh scaling actions. |
| Graph-structured resource-aware | Trở lại đủ 10 services, graph/workload/capacity/lifecycle | Tiền thân của structural simulator. |
| Request-stage structural simulator | RPC/request stages, fan-out/join, per-service queues, Pod lifecycle, 1s tick, 30s control | Action-conditioned nhưng p95 mismatch, chậm. |
| Request-stage calibration v3 / factual replay | Fit demand/capacity/timers | Factual p95 có sai lệch lớn; không đủ causal evidence. |
| Environment Transition Audit v1 | Đồng nhất mask/scale, accounting | 19/19 software tests theo lịch sử chat; không chứng minh fidelity. |
| CPU optimization / feature parity / v6 packaging | V7/V10 performance overlays, 10s observation, frozen predictor, GD066–GD075 | Engineering smoke 512 steps mỗi reactive/predictive. Synthetic telemetry lệch domain; reference telemetry không closed-loop. Notebook `RL_GATGRU_PPO_FULL_RECOVERED_BLOCKED_UNTIL_PARITY.ipynb` từng fail-closed. |
| Reduced V1 | Một aggregate fluid queue thay request simulation | Giảm overhead; giữ delayed replica capacity. |
| FAST V2 | Sửa terminal/truncation reward accounting | 8192 steps, ~111.8 FPS; critic gần 0, pressure/backlog lớn. |
| FAST V3 | Signed/log scale, hidden backlog observation, reward divisor 100 | 32768 steps, ~120.1 FPS, best -15.650; hidden backlog không deployable. |
| V3 Fresh | Giữ V3, train từ đầu 65536 steps | Best -22.037, không tốt hơn V3 trước. |
| V4 | Observable-only 105D, startup fit, QoS replay recalibration, offered exposure + mean backlog reward | 32768 steps; trained policy kém initial. |
| V4.1 | Giữ V4, bỏ divisor 100 | 32768 steps; hypothesis chưa được ủng hộ. |
| Capacity diagnostics | Family-specific CPU rồi endpoint-conditioned CPU | Family-specific giảm CPU MAE nhưng backlog xấu hơn, REJECT; endpoint conditional candidate chưa dùng trong dynamics. Không mở nhánh multiclass simulator mới. |
| V4.2 fixed trace | Tắt arrival augmentation 0.8–1.2; giữ dynamics/reward/state | 32768 steps, cải thiện rõ; 7 fit + 4 dev báo cáo riêng. |
| V4.2 Reviewed | Trace selection, output isolation, checkpoint integrity | Bản đã chạy tạo results(10).zip. |
| V4.2 Single-seed Comparison | Cùng V4.2, predictive vs reactive + heuristic controls, một seed 2026 | Notebook đã chuẩn bị, chưa có kết quả. Không phải phiên bản Environment mới. |

Các số liệu restricted/phase/fixed-step/expanded/grey-box/profile là lịch sử phục hồi từ chat, chưa được tái chạy hoặc xác minh đủ mọi artifact trong lượt tổng hợp. Không gộp nhầm nhánh V6/V9 telemetry lịch sử với Reduced V4.2. Nhánh GD066–GD075, provenance source/hash và các gates chi tiết được giữ trong Phần II.

## 5. Thiết kế hiện hành V4.2 và hợp đồng triển khai

Physical simulator giữ desired/ready/physical replicas, timers startup/drain/cooldown, workload, CPU/capacity, global fluid backlog. CPU idle + work per client-equivalent rate; system cap = min per-service cap. Conserved aggregate work queue, QoS regression + TRAIN-calibrated queue contribution, modeled node/edge telemetry. Không phải request-stage simulator; graph được dùng trực tiếp trong GAT–GRU và observation mapping, không có full graph queue dynamics. Startup fitted từ D1 cho service có evidence (frontend ~16.35s, cart ~26.58s, currency ~12.06s, productcatalog ~6.47s, recommendation ~70.24s); fallback cho phần thiếu. Budget 18 theo fit grid không phải năng lực K3s được chứng nhận. Initial replicas từ D1; cooldown 90s; 180s warmup, 60 decisions ×30s; 10s bins; fresh training từ observed traces, augmentation tắt.

| Pha | Input | Output |
|---|---|---|
| Workload | Planned arrival trace, causal lag mapping | Offered client-equivalent work |
| Transition | Internal state + applied action + workload | Ready/physical capacity, CPU, completions, backlog, QoS |
| Observation adapter | Modeled telemetry, replica snapshots | Node 18×11×10, edge 18×15×3; operational 65D |
| Frozen GAT–GRU | Node/edge history | 6×11×2; chọn 40D |
| Policy preprocessing | 65D + 40D | 105D signed log normalization; reactive 65D |
| MaskablePPO | Observation và feasibility mask | Actor 21 logits/action; critic scalar value |
| Reward | Hậu quả action | Scalar, không nhập reward components vào policy |

Operational 60D: 6/service gồm application CPU cores/physical Pod CPU requests, sampled RPS mean 30s, desired, ready, physical, cooldown fraction. 5 global: frontend sampled RPS mean 30s, latest sampled-span p95, 30s RPS trend, Redis CPU utilization, frontend span availability. Không hidden backlog, bottleneck ID, future workload, action recommendation. Signed log1p fixed scales, frozen predictor preprocessing không đổi. GAT–GRU inference thật mỗi decision. Deployment dùng chung `build_raw_observation`, `policy_observation`, action mask; live collector, freshness, semantics, timestamp alignment, missingness, resource admission chưa được xác minh. Simulator có thể giữ state ẩn để tính transition/reward nhưng không cấp cho policy. Actual HPA utilization khác operational CPU denominator hiện tại.

Action hiện tại Discrete(21) = HOLD + DOWN/UP một service mỗi 30s, 10 services được chọn. Mask chỉ giới hạn feasibility/lifecycle/resource. **Yêu cầu gốc người dùng ngày 20/11 là MultiDiscrete([3]*10), 30 logits, 59049 joint combinations và cho phép scale đồng thời; không đồng ý rút thành 21 ở thiết kế gốc.** Discrete(21) là quyết định tạm thời của assistant, chưa được coi là final contract. Sau comparison development phải giải quyết action scope; nếu phục hồi MultiDiscrete, cần coupled admission rõ ràng và kiểm định consistency trước khi freeze. Không giả định K8s scheduler tuần tự hoàn toàn. Không phải 59049 logits; MultiDiscrete 30 logits nhưng joint feasibility không tự được bảo đảm bởi independent masks.

Reward raw = −(0.8×QoS + 0.2×resource + 0.02×churn). QoS = (offered-operation-weighted latency exceedance + time-averaged backlog)/reference operations; deadline ~1623.16ms là TRAIN-derived research threshold, không phải SLO chính thức. Resource = normalized excess CPU-request cost; churn là số scaling action theo quy ước /10. Reward_scale=1.0. HTTP errors chưa modeled; không diễn giải penalty là actual SLO fraction. Không thay objective để ép agent. PPO MLP [128,128], lr 3e−4, gamma .99, GAE .95, n_steps 512, batch 64, epochs 5, clip .2, entropy .005, target KL .03, max grad .5, CPU, 32768 steps/policy trong development.

## 6. Lịch sử training và phép kiểm tra bổ sung

| Run | Steps | Kết quả chính |
|---|---:|---|
| Reactive smoke (`results (16).zip`) | 512 | Engineering E2E, 95.73s; không scientific. |
| Predictive smoke (`results(4).zip`) | 512 | Frozen model inference + PPO update/save/reload; không scientific. |
| V2 (`results(5).zip`) | 8192 | 111.8 FPS; raw reward/step −7.403, critic EV gần 0. |
| V3 (`results(6).zip`) | 32768 | Initial −44.866, best snapshot −15.650 tại 8192 (weights không lưu), latest −20.951. |
| V3 Fresh (`results(7).zip`) | 65536 | Best −22.037, elapsed ~447s. |
| V4 (`results(8).zip`) | 32768 | Initial −6.1294, best trained −8.4761, latest −8.6649. |
| V4.1 (`results(9).zip`) | 32768 | Initial −6.1294, best trained −8.0463, latest −9.3714; scale-only diagnostic chưa giải quyết vấn đề. |
| V4.2 (`results(10).zip`) | 32768 | Initial −6.1294, best −2.7250 (28672), latest −2.7496, 413.69s; selected best verified. |

V3 reward/observation khác V4, không so sánh return trực tiếp. V4.1 audit: backlog 54.64%, Pareto ~72.9% penalty; NHPP backlog max 1157 vs in-flight 244 (khác đại lượng). Observed throughput vượt candidate cap ở 61/2175 currency windows, 57/2171 frontend windows. Family-specific CPU fit cải thiện MAE nhưng NHPP backlog 2690 và MMPP 797, loại. Endpoint-conditioned regression cải thiện conditional MAE, chưa autonomous; không dùng làm lý do mở kiến trúc mới. V41 lookahead 120s diagnostic return −1.18 vs HOLD −7.31, có future workload access, không phải baseline deployable. Augmentation 120% ở Pareto fit example khiến HOLD return −550.96 vs −9.88 tại 100%; synthetic overload ngoài calibration. Tắt augmentation là giả thuyết được V4.2 single-seed ủng hộ, chưa kết luận universal.

## 7. Kết quả V4.2 — bằng chứng hiện hành

Đọc trực tiếp results(10).zip, SHA256 initial/best/latest khớp manifest. Environment ID `456ccaa80e92124f2f1cd0478384745eed1b76c78d10831c61bb92d4b219c270`. Seed 2026, 32768 steps, CANDIDATE_IMPROVES_INITIAL, research_only=true, scientific_go=false, deployable=false. Fit return initial −6.6768, best −2.7829, latest −2.7857. Dev raw penalty giảm 55.5% so với initial; một seed, reused traces. Best có 16 DOWN, 0 UP, 224 HOLD trên 240 decisions; đã học giảm tài nguyên, chưa chứng minh proactive scaling. Dev CPU-request core-seconds 3681.75→2903.25 (−21.1%), latency proxy 636.24→837.26ms (+31.6%), completions 58463.76 và terminal backlog 99.70 không đổi.

| Policy | Return | Mean bin p95 proxy ms | CPU-request core-seconds |
|---|---:|---:|---:|
| HOLD | −7.3083 | 636.23 | 3951.00 |
| Reactive CPU | −6.6338 | 644.28 | 4218.94 |
| Predictive CPU | −6.8298 | 639.50 | 4263.19 |
| Predictive PPO V4.2 best | −2.7250 | 837.26 | 2903.25 |
| MIN_REPLICAS | −2.6545 | 860.84 | 2775.38 |

MIN_REPLICAS hơi tốt hơn theo reward nhưng latency cao hơn; không phải khuyến nghị triển khai. Baselines là diagnostic simulator, không native HPA; PPO best selected vs fixed heuristic chưa là final protocol. Chưa có Reactive PPO full-budget đối chứng. Cần kiểm tra liệu initial replica configuration/research deadline/workload support tạo bài toán thiên về downscaling hay predictive features thực sự có giá trị. Không sửa reward chỉ để buộc predictive thắng.

## 8. Gemini literature review và các bài học

File `Pasted text(20261125-095333).txt`: gym interface, DL forecast/RL control, lifecycle delay, action and safety, reward multi-objective, sim-to-real. Các bài tham khảo gym-hpa (2023), Gwydion (2025), AWARE (2023), FIRM (2020), CoScal (Docker Swarm), HGraphScale, NimbusGuard và MARL variants. Theo đối chiếu paper text ở lượt trước, gym-hpa/Gwydion MultiDiscrete chọn service và scaling magnitude, không phải 10 action heads đồng thời. Không lấy kết luận sai này làm lý do bỏ yêu cầu joint action của đề tài; HPA không có một target 80% mặc định chung. Không chuyển sang VPA/MARL/LLM/meta-learning. Chi tiết và nguồn ở Phần II; không xác minh lại toàn bộ literature ở lượt cập nhật này.

## 9. Quyết định hiện tại: development single-seed, multi-seed ở cuối

1. Chạy notebook `GATGRU10X3_PPO_V42_SINGLE_SEED_COMPARISON.ipynb` trên Kaggle CPU, đúng hai mounted inputs bên dưới. Train fresh predictive 105D và reactive 65D, seed 2026 duy nhất, 32768 steps mỗi policy. Cùng trace bank, masks, reward, hyperparameters. Có HOLD/MIN_REPLICAS/reactive CPU/predictive CPU. Primary comparison latest fixed-budget; best-on-dev secondary. Không dùng checkpoint cũ làm input. Output `GATGRU_PPO_V42_SINGLE_SEED_COMPARISON_RESULTS.zip`. Không chạy 3 seeds bây giờ.
2. Đọc kết quả matched comparison, cả reward/QoS/cost/backlog/throughput/churn. Nếu predictive không hơn reactive hoặc MIN_REPLICAS, không vội claim thất bại toàn bộ DL, không tăng timesteps/mutate reward ngẫu nhiên; xác định forecast information value, action scope và độ khó control. Nếu tốt hơn, vẫn chỉ là development evidence.
3. Chốt action contract theo yêu cầu gốc 10 service, kiểm tra single-action bottleneck và joint constraints nếu phục hồi MultiDiscrete. Chốt research SLO/metrics, observation/live adapter, kiểm định phù hợp phạm vi deployment. Dùng dữ liệu hiện có trước, không tự thu mới. Không xây Digital Twin chi tiết trở lại.
4. Freeze source, split, preprocessing, action/reward/algorithm, checkpoint selection và evaluation scenarios. Lúc đó mới train multi-seed (số seeds và budget chốt trước), đủ predictive/reactive + baselines, đánh giá trên independent/sealed protocol khi được phép. D1 VALID đã reuse nên không gọi independent. Báo cáo per-seed, variability và per-family trade-offs; không coi seed mới là workload trace mới.
5. Shadow-mode trên K3s (read-only), kiểm tra live telemetry → frozen predictor → policy → valid action, không scale. Sau phê duyệt, triển khai policy và benchmark native HPA với cùng workload/initial conditions; đo actual client latency/errors/throughput/CPU-request cost/churn và rollback safeguards. Native HPA không phải CPU heuristic trong notebook.

Kaggle:
```
DATA_ROOT = '/kaggle/input/thesis-kienle/d1_train_only_v6_replay'
MODEL_FILE = '/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/3/final_gatgru_finetuned.pt'
SEED = 2026
SEEDS = [SEED]
TARGET_TOTAL_TIMESTEPS = 32768
AUGMENT_TRAIN_ARRIVALS = False
REWARD_SCALE = 1.0
```
Notebook mới chỉ đổi config/description/output path và assert một seed. Source cell Environment và comparison logic giữ nguyên byte, environment cell SHA256 `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`. Compile toàn bộ code cells, validate nbformat, chưa thực thi SB3 learning. Dự kiến chạy một cặp policy, không phải sáu; thời gian phụ thuộc Kaggle. MAX_RUN_MINUTES có trong config cũ nhưng loop comparison không enforce timeout, không cam kết hard stop; target timesteps hữu hạn. Không khẳng định đã kiểm thử E2E notebook mới.

## 10. Nguồn và giới hạn của cập nhật

- `results(10).zip` (manifest, CSV và checkpoint hashes được kiểm tra trực tiếp lần này); `V42_BASELINE_DIAGNOSTIC.csv` (đọc và tính lại trung bình). Các báo cáo về V2–V4.1 và metrics/DL trước đó được bảo toàn từ báo cáo lịch sử, không chạy lại tất cả.
- `GATGRU10X3_PPO_V42_PAIRED_COMPARISON.ipynb` (source đọc trực tiếp, cơ sở patch single-seed); `GATGRU10X3_PPO105D_V42_REVIEWED_TRAIN.ipynb` (notebook lần V4.2 đã chạy).
- Chat 20/11/2026 yêu cầu MultiDiscrete 10 service và chat 23/11 tổng hợp các nhánh transition; phục hồi từ lịch sử chat. Một số version names, artifact và exact test results chưa có source trực tiếp trong lượt này; không giả vờ là independent verification.
- `BAO_CAO_TONG_HOP_KLTN_25-11-2026_SAU_V41.md` là archive chi tiết bên dưới. `V41_TRANSITION_AUDIT_RESULTS.zip`, `V41_CONTROL_FEASIBILITY.csv`, `V41_AUGMENTATION_CHECK.csv` giữ evidence cho quyết định V4.2.

**Trạng thái:** Infrastructure/D0–D3/frozen DL/integration đã có evidence. Environment PARTIAL_SUPPORT; V4.2 policy có tiến bộ development, chưa scientific GO. Action contract cuối, predictive advantage, independent evaluation và cluster deployment còn chưa hoàn thành. Không tạo thêm nhánh architecture, không tăng seeds cho development. Next user action: chạy đúng notebook single-seed.

---

# PHẦN II — ARCHIVE CHI TIẾT LỊCH SỬ ĐẾN SAU V4.1 (KHÔNG PHẢI KẾ HOẠCH HIỆN HÀNH)

# CẬP NHẬT MỚI NHẤT — SAU KẾT QUẢ V4.1

# Cập nhật nghiên cứu V4.1 — 25/11/2026

## Kết luận
NO_TRAINED_IMPROVEMENT; dừng tuning PPO. Chưa tạo notebook training V5, không thay reward weights, không thêm feature, không đo K3s mới, không retrain GAT–GRU. V4.1 chạy 32768 bước, 333,92 s toàn phiên; best 8192 bước, raw return -8,046326; initial -6,129363; latest -9,371448. V4 best -8,476123. Cùng source physical dynamics/observation, reward divisor 100 → 1; single seed, không chứng minh mọi reward scale đều không hiệu quả. Manifest selected_trained_checkpoint=null.

## Audit mới thực thi
Đọc 11 D1 TRAIN runs từ GD075_REVISED_V01_BRIDGE_TO_PPO_HANDOFF.zip; 7 fit, 4 development, shared arrival traces. Không mở D1 VALID/TEST. Kiểm tra in_flight: requests_started - requests_completed == requests_in_flight trên các snapshots trong khoảng active. In-flight gồm cả requests đang xử lý, không phải queue length; simulator backlog là client-equivalent work gồm cả workload mapping. NHPP development sim max backlog 1157,18 so với real max in-flight 244; Pareto 253,95 vs 99. Đối chiếu 10s bins dựa trên clock origin floor(meta.start/10)*10. Tổng modeled offers gần real starts, nhưng không loại trừ sai số temporal shape hoặc partly-open session mapping. D1 CPU throughput check dùng raw stable replica windows và trailing 40s completions, không hoàn toàn giống preprocessing GAT–GRU và không phải chứng nhận saturation. Currencyservice 61/2175, frontend 57/2171 cửa sổ có observed rate vượt modeled per-service capacity, max ratios 1,206 và 1,194. Candidate hard cap chưa được xác nhận; CPU per-pod không vượt cap, p95 throttling ratios currency 0,261, frontend 0,192, Redis 0,255. Không được tự tăng CPU limit.

Reward V4.1: Pareto tạo 10042,89/13772,37 tổng penalty (~72,9%); backlog 54,64%, latency 17,32%, resource 27,64%, churn 0,41%. Đây là phân rã đúng objective đã chạy, không phải đề xuất cân bằng bằng trọng số tùy tiện.

## Candidate thực nghiệm
Đã thực thi numerical core V4.1 từ notebook, original D1 preprocessing và frozen GAT–GRU thật. Pooled replay khớp kết quả Kaggle. Family-specific CPU coefficients fit trên 7 runs, QoS refit TRAIN-only, đánh giá 4 dev runs. CPU MAE giảm nhưng NHPP max backlog 1157→2690, MMPP 0→797, completion MAE tăng. REJECT candidate; không đưa vào PPO. Không phải training SB3, chỉ inference và NNLS calibration.

Thử thêm endpoint-conditioned CPU demand trên raw telemetry (6 HTTP endpoint classes; trailing 40s successful completion rates, cùng ổn định replica snapshots). Conditional CPU MAE pooled→endpoint: MMPP .013956→.010381, NHPP .029494→.028171, ON/OFF .017773→.013300, Pareto .034122→.018848. Đây là conditional evidence, chưa dùng autonomous workload generation và chưa xác nhận action response. Không sử dụng future endpoint completions để sinh state trong training. Cần test endpoint/workflow-aware exogenous demand + per-service work accounting, resource limits + timers, QoS surrogate. Giữ observable 105D, action Discrete(21) trong phép thử đầu, original GAT–GRU. Kiểm tra closed-loop arrivals, completions, outstanding work, CPU, QoS, forecast compatibility; D3 UP/HOLD. So sánh với V4.1 trước khi quyết định train từ đầu.

## Tài liệu tham khảo
Sinan, ASPLOS 2021: https://arxiv.org/abs/2105.13424 (dependencies, performance models). AWARE, ATC 2023: https://www.usenix.org/conference/atc23/presentation/qiu-haoran (workload change and deployment). Multiclass queueing demand estimation: https://research.ibm.com/publications/workload-service-requirements-analysis-a-queueing-network-optimization-approach. Không sao chép kết quả của các bài này để chứng nhận simulator.

## Reproduce
`python V41_TRANSITION_AUDIT.py --handoff GD075_REVISED_V01_BRIDGE_TO_PPO_HANDOFF.zip --results 'results(9).zip' --out audit`.
`python family_replay.py --notebook GATGRU10X3_PPO105D_V41_SCALE_DIAGNOSTIC.ipynb --data-root <extracted D1 TRAIN-only package> --model-file <frozen checkpoint> --out family_replay`.
Wrapper portable được tạo từ script local đã chạy; đã compile, chưa chạy lại riêng wrapper. Không cần user thực thi lại các audits đã hoàn thành.

---

# Báo cáo lịch sử trước kết quả V4.1

# BÁO CÁO TỔNG HỢP KHÓA LUẬN — 25/11/2026, 16:53 (UTC+7)

**Predictive Microservices Autoscaling using Edge-aware GAT–GRU and MaskablePPO on Kubernetes**

Bản tổng hợp này có hai phần: Phần A là trạng thái hiện hành và cập nhật các thực nghiệm Reduced Env/PPO mới nhất; Phần B lưu nguyên nội dung báo cáo lịch sử chi tiết đến trước Reduced Env, để không mất các lần thu metrics, nghiên cứu DL, phiên bản simulator và handoff. Khi có khác biệt, Phần A là trạng thái hiện hành, Phần B chỉ là lịch sử. Không coi kế hoạch, notebook chưa chạy, engineering smoke hoặc software test là kết quả thực nghiệm khoa học.

## A1. Kết luận điều hành và phạm vi nghiên cứu

Đề tài kiểm tra giá trị gia tăng của forecast RPS/CPU từ GAT–GRU cho controller horizontal autoscaling, xét QoS/SLO, chi phí tài nguyên và ổn định scaling. Đích cuối: học PPO trong simulator, so sánh với các baseline, freeze policy, kiểm tra shadow-mode, triển khai trên cụm thật và so sánh với native HPA. Digital Twin là công cụ huấn luyện, không phải yêu cầu tái tạo toàn bộ Kubernetes. Không cần mô phỏng tất cả trạng thái Pod; cần đủ đúng về thời gian xuất hiện capacity, phản ứng workload–capacity–QoS và các giới hạn vật lý.

| RQ | Trạng thái hiện tại |
|---|---|
| RQ1 Forecasting | Frozen GAT–GRU 10+3 có kết quả D0/D1, không thắng mọi baseline. |
| RQ2 Environment | Reduced Env chạy nhanh, có software tests, autonomous replay và observation builder; PARTIAL_SUPPORT, chưa đủ causal/sim-to-real evidence. |
| RQ3 RL effectiveness | Reactive/Predictive engineering smoke thành công; Predictive V2/V3/V4 train thực tế; chưa có comparison chính thức nhiều seed, chưa có policy chứng minh thắng HPA thật. |

Notebook ứng viên hiện tại: `GATGRU10X3_PPO105D_V41_SCALE_DIAGNOSTIC.ipynb`. Kết quả thực tế mới nhất: `results(8).zip` (V4, không phải V4.1). Chưa có kết quả V4.1 tại thời điểm này. Không mở sealed D1 TEST, không train neural model local, không thu metrics hoặc mutate cluster mới trong lượt tổng hợp.

## A2. Hạ tầng và các chiến dịch metrics

Google Online Boutique gồm 11 thành phần, 10 stateless services được scale và redis-cart cố định một replica. Canonical node order: frontend, adservice, cartservice, checkoutservice, currencyservice, emailservice, paymentservice, productcatalogservice, recommendationservice, redis-cart, shippingservice. 15 directed edges trong hợp đồng GAT–GRU. K3s ba node (node-app, node-app-worker-1/2), Locust node-loadgen và Prometheus/Grafana/Jaeger node-observability bên ngoài cluster. cAdvisor, Istio/Envoy, Kubernetes API và client logs là nguồn telemetry. Workload NHPP, MMPP, ON/OFF, Pareto.

| Đợt | Quy mô | Mục đích và kết quả | Giới hạn |
|---|---|---|---|
| D0 | 32 runs: 24 TRAIN, 4 VALID, 4 TEST | Forecasting và graph/feature ablations; 3661/609/611 windows | HPA lịch sử, không định danh counterfactual; TEST D0 đã được xem lịch sử |
| D1 | 30 executions: 11 TRAIN, 8 VALID, 8 sealed TEST, 3 CONTROL | Fine-tune GAT–GRU, calibration, recorded scale schedules, metrics/lifecycle | D1 VALID đã dùng development; TRAIN có 22 UP+1, 11 reset DOWN−2, 297 HOLD components; thiếu isolated DOWN−1 và concurrent action evidence |
| D2 | 6 diagnostic runs | Startup/READY, chủ yếu frontend/currencyservice | Hẹp về service và workload |
| Continuous pilot v5 | 4 arms HOLD1/UP/HOLD2/DOWN, 2368 sessions, 13712 client operations, 743 inventory observations (historical report) | Lifecycle/continuous observation; readiness khoảng 19,11 s trong bối cảnh riêng | Fixed arm order, không đủ external causal validation |
| P2 | Kế hoạch | Frontend MMPP/counterbalancing | Không tính campaign chưa hoàn thành |
| D3 B7_11001 | 2 completed runs, Pareto seed 11001, 600 s/run | Matched UP recommendationservice 1→2 vs HOLD, baseline restored | Một cặp, không chứng nhận toàn action space |

D3: 1800 arrival events planned/run, 11964 client rows/run, 238/243 telemetry samples. Scheduled anchor 240 s; API request 243,434; ACK 243,758; Pod Ready 309,189; first sampled Available=2 312,953. Anchor→Ready 69,189 s, ACK→Ready 65,431 s. Probe initialDelay=60 s không đồng nghĩa action→Ready=60 s. p95 theo request-start cohort: trước 240 s 232,419/228,243 ms (UP/HOLD); [240,300) 234,888/237,113; [300,600) 253,413/251,401. Không có lợi ích latency rõ rệt từ cặp này; sau 300 s còn chứa khoảng chưa Ready. D3 chứa API journal, Pod conditions, per-Pod metrics, Istio counters, client logs, clock bounds; Jaeger frontend query giới hạn và sampling chưa biết. Không thu lại chỉ để tạo bảng join.

### Các nguyên tắc metric

- Jaeger sampled server spans/s không phải total HTTP request rate; Redis không có đầy đủ server spans/edge measurement, zero-fill là quy ước preprocessing, không phải measured zero.
- Arrival events, client operation starts/completions và service invocation rates là các population khác nhau. Phải đồng bộ timestamp theo meta.start, giữ 10 s bins, CPU rate trailing 40 s theo model contract.
- Desired, Ready, Available, physical replicas khác nhau; Available snapshot thường chỉ cho interval-censored onset, không phải exact Pod Ready time.
- p95 client cohort thật khác frontend sampled-span p95 và mean bin-level p95 proxy. Không gọi proxy là episode-level request p95 hoặc SLO violation fraction.
- CPU request/limit ở D1 Deployment-level là aggregate; per-Pod specification phải được suy từ stable configurations đúng population. Pod budget 18 của Reduced Env là max observed desired total trên fit grid, không chứng nhận giới hạn vật lý K3s. D1 development sub-splits trùng arrival trace hashes; không gọi đây là independent workload generalization.

## A3. DL: quá trình và hợp đồng hiện hành

D0 ban đầu so sánh GRU/LSTM/persistence/GAT–GRU, chọn node/edge features, Optuna và graph/edge ablations. D1 adaptation fine-tune model gốc (2002 windows, 14 epochs; Huber training loss giảm 0,027303→0,014484). Nhánh thay thế 3 node features/two-head/static graph và PPO 89D đã thử để giảm observation mismatch, nhưng VALID forecasting kém persistence tại các horizons quan trọng; giữ kết quả âm, không retrain. Frozen v01 10+3 là nhánh chính, không sửa kiến trúc/scalers/order.

D0 VALID MAE RPS/CPU: persistence 1,3166/0,02227; GAT–GRU 1,0101/0,01368; joint LSTM 0,9955/0,01391. D0 historical TEST GAT–GRU: RPS MAE 0,987760, RMSE 2,974199; CPU MAE 0,012718 cores, RMSE 0,036282. Kết quả không chứng minh GAT thắng mọi baseline hay causal topology benefit; giữ ablation và negative controls.

Input node `[B,18,11,10]`: rps_in, rps_in_delta, rps_per_replica, latency_p50_ms, latency_p95_ms, cpu_cores, mem_mib, net_rx_kBps, net_tx_kBps, replicas. Input edge `[B,18,15,3]`: call_rate, call_ratio, edge_latency_p95_ms. Output `[B,6,11,2]`: sampled RPS và aggregate CPU cores, +10..+60s. PPO lấy +30/+60s trên 10 controllable services, thứ tự CPU30/RPS30/CPU60/RPS60 cho từng service = 40D. History 180s; không dùng tương lai thật. Frozen checkpoint `final_gatgru_finetuned.pt` SHA256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`. Forecast inference trực tiếp mỗi decision, không forecast replay ở nhánh chính V4.1. Không cập nhật GAT/GRU weights khi PPO học.

## A4. Lịch sử Environment — lý do sửa, kết quả và vấn đề còn lại

| Giai đoạn | Điều chỉnh | Kết quả / lý do chuyển hướng |
|---|---|---|
| Grey-box ban đầu → v11.9 | Graph, resources, queue, latency, Pod lifecycle/scheduling/pull/startup | 14/17 internal gates; không chuyển kết quả sang simulator khác |
| D2/pilot | Readiness, state timing, action response | Hiểu delay và clock, chưa đủ mọi services |
| RequestQueueSimulator v6 | Request stages, fan-out/join, service queues, job work, lifecycle, 1s tick | Cơ chế rõ nhưng chậm; p95 residual lớn và observation mismatch |
| GD066–GD075 | Hash verification, history bridge, 65D/89D/105D, sensor semantics, action admission | Khôi phục 10+3; hai engineering smokes PASS; scientific gate chưa đạt |
| Final research/scientific/targeted handoffs | Audit raw evidence, NaN/provenance, readiness, factual replay, hybrid forecasts, gate v3 | Tick controlled fixture p95 990→140 ms khi 1s→0,1s; chưa chứng minh sửa factual D1. Gate từng false-PASS với synthetic invalid identity; không lấy gate làm mục tiêu chính |
| Reduced Env V1 | Thay request-level bằng aggregate client-equivalent fluid queue, fit 7 D1 TRAIN runs, 4 development; single-service Discrete(21), per-Pod resource specs | RPS forecast gap 0,589/0,737; CPU 0,01914/0,02255 còn cao. Numerical tests và frozen inference, chưa PPO learning |
| FAST V2 | Bỏ double terminal backlog penalty tại time-limit truncation, bỏ baseline, train 8192 | Tốc độ 111,8 FPS; critic gần 0; reward magnitude lệch nhiều giữa workload |
| FAST V3 | Giữ dynamics, thêm backlog nội bộ vào slot 62, fixed-scale log compression, raw reward chia 100 | Critic và training return cải thiện, nhưng backlog không deployable; checkpoint 8192 tốt hơn cuối 32768 |
| V3 continuation | Chuẩn bị resume, 12 synthetic stress scenarios, lưu best | Chỉ notebook chuẩn bị; không có result continuation. User yêu cầu bỏ resume |
| V3 Fresh | Direct Kaggle paths, fresh PPO 65536, lưu best/latest | Chạy thực tế, best -22,037 kém best V3 trước đó; không giải quyết env |
| V4 | Loại hidden backlog khỏi observation, shared builder, initial replicas từ D1, startup fit, autonomous QoS calibration, offered-weighted QoS/mean backlog | 128 recorded 105D checks, NHPP p95 MAE giảm; training không cải thiện initial policy |
| V4.1 | Giữ V4 physical dynamics, observation, objective, seed/hyperparams; reward divisor 100→1; đánh giá initial vs best trained | Diagnostic được chuẩn bị, chưa có kết quả |

Reference frozen v6 SHA `db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c`; repository snapshot khác `66c1777a…`; giữ immutable reference và candidate fingerprints riêng. Factual replay v6 p95 MAE nominal theo NHPP/MMPP/ONOFF/Pareto = 3786,6/2034,7/1813,0/3816,5 ms. Readiness reconciliation 17 development events MAE lower/upper/midpoint = 9,784/4,344/7,055 s; đây là các timestamp conventions, không phải một accuracy cải thiện liên tục. Hybrid forecast trên một run có 192 overlapping windows, thay RPS channel giảm mixed-unit gap mạnh nhưng không hợp lệ dùng mixed-unit MAE làm threshold. Không kết luận các kênh mem/net/edges không quan trọng khi chúng được giữ thực hoặc chưa perturb.

### Physical transition hiện hành (V4/V4.1)

Mỗi 30 s decision gồm 3 bins 10 s. Internal state: desired/ready/physical replicas, startup/drain/cooldown timers, workload cursor, global backlog, history. CPU model fit phi âm C_i ≈ alpha_i*n_i + beta_i*processing_rate. Capacity candidate mu_i ≈ n_ready*(CPU_limit_per_pod-alpha_i)/beta_i; system capacity = min_i mu_i. Completion d = min(q+lambda*dt, mu_system*dt); q_next=q+lambda*dt-d. QoS surrogate = calibrated load/pressure features + fitted queue delay contribution. V4 TRAIN-only autonomous refit queue gain ~0,0213; TRAIN p95 MAE 613,82→251,72 ms. Startup delays fit từ sampled action evidence: frontend 16,35 s, cart 26,58, currency 12,06, productcatalog 6,47, recommendation 70,24; các service thiếu evidence dùng fallback. Termination/cooldown candidate, không coi là chính xác mọi trường hợp. Workload lag regression theo family, demand multiplier 0,8–1,2 khi train.

Mô hình global bottleneck không có full per-service workflow propagation; capacity chưa có independent saturation validation; có thể sai về local bottleneck và complementary scale effects. Không giải quyết bằng cách đưa bottleneck ID, optimal action hay backlog ẩn vào PPO observation.

### V4 validation (tái đọc từ results(8).zip)

| Family | Autonomous replay p95 MAE trước fit (ms) | Sau fit (ms) |
|---|---:|---:|
| MMPP | 116,71 | 118,83 |
| NHPP | 2725,30 | 872,59 |
| ON/OFF | 274,22 | 270,65 |
| Pareto | 465,61 | 406,83 |

| Target | Horizon | Autonomous forecast gap MAE | Reference forecast MAE |
|---|---:|---:|---:|
| RPS | 30 s | 0,577071 | 0,924527 |
| RPS | 60 s | 0,718642 | 1,080193 |
| CPU cores | 30 s | 0,019123 | 0,013019 |
| CPU cores | 60 s | 0,022388 | 0,017757 |

RPS đạt diagnostic criterion, CPU chưa đạt. Macro mean theo bốn development runs; overlapping windows, reused traces, predictor từng fit D1 TRAIN. Không phải sealed TEST. D3 conditional V4 replay báo cáo UP/HOLD same proxy 392,40ms và real mean-bin difference +27,92ms trong 330–600s; đây là metric khác cohort p95 ở A2, không trộn hai định nghĩa. Một pair chưa xác nhận general action fidelity. Chưa có model HTTP error hoặc timeout/drop probability được hiệu chỉnh.

## A5. Thiết kế RL hiện hành V4.1 — input, output và train/serve contract

- Single centralized MaskablePPO, MLP Actor/Critic [128,128]; 10 scalable services, Redis fixed. Simulation-based on-policy learning, không phải offline RL trên fixed transitions.
- Operational observation 65D: 10×6 [CPU cores / CPU requests của physical Pods theo đúng population, sampled RPS 30 s, desired, Ready, physical, cooldown fraction]; 5 global features [frontend sampled RPS 30s, latest frontend span p95 ms (được chuẩn hóa), signed recent RPS trend, Redis CPU utilization, frontend span availability]. Forecast 40D như A3. Tổng 105D; reactive 65D. Signed log1p(o/scale) với scales freeze từ fit. Không có simulator hidden backlog/future/optimal replicas; reward không cung cấp như feature.
- Shared observation builder `build_raw_observation(node_history,edge_history,desired,ready,physical,cooldown,request_per_pod,predictive=True)`; live collector chưa hoàn thành. Định nghĩa live 10s bin alignment, timestamp freshness, Jaeger sampling/population, CPU rolling 40s, missing/stale handling, READY/Available semantics phải tương đương. 128 historical observations finite đúng dimension chưa phải live parity.
- Action Discrete(21): 0 HOLD; 1+2j DOWN; 2+2j UP, j theo thứ tự 10 controllable services. Tối đa một service ±1 mỗi decision, các actions đang pending ở services khác có thể chồng lấn theo thời gian. Mask chỉ feasibility (minimum/cooldown/in-flight/budget), không dùng CPU/forecast để ép agent. Budget 18 bao gồm Redis, startup/termination physical Pods. Max per service chưa khai báo universal ceiling, tổng budget vẫn giới hạn; live cần node/resource admission theo actual cluster.
- 60 decisions/episode (1800s) + history warmup 180s. Truncation time limit, không double terminal backlog penalty. No future truth.
- Raw reward V4/V4.1 = −(0,8 L_QoS + 0,2 L_cost + 0,02 L_churn). L_QoS = (sum_bin offered_ops*max(0,L_proxy/D−1) + time-averaged backlog)/N_ref; D=1623,1598 ms derived from fit p95 quantile, N_ref=1134. Đây là research deadline, không phải SLO production. Cost normalized CPU-request core-seconds trên baseline; churn applied scale indicator/10. V4 chia 100 trước optimizer, V4.1 divisor 1. Objective không đổi giữa hai phiên. QoS backlog có thể chồng đóng góp với latency; cần audit, không thay weights để ép HOLD. HTTP errors chưa có, không tuyên bố giảm lỗi thật.
- Hyperparams: lr 3e-4, gamma .99, GAE .95, n_steps 512, batch 64, epochs 5, clip .2, entropy .005, target KL .03, max grad norm .5, seed 2026, CPU, fresh 32768 steps V4.1, no baseline. GAT–GRU frozen. User muốn train fresh không resume, input paths trực tiếp; output best/latest chỉ là output.

Kaggle paths: `/kaggle/input/thesis-kienle/d1_train_only_v6_replay` và `/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/3/final_gatgru_finetuned.pt`. Không upload thêm dataset/checkpoint PPO, không train local.

## A6. Lịch sử training thực tế và kết quả đã kiểm tra

| Result artifact | Version | Actual steps | Learning time / speed | Development result |
|---|---|---:|---|---|
| results (16).zip | v6 Reactive engineering | 512 | 95,73 s (historical) | Weights update/reload, engineering only |
| results(4).zip | v6 Predictive 105D engineering | 512 | Engineering only | Target reached, checkpoint reload |
| results(5).zip | FAST V2 | 8192 | 73,266 s / 111,812 FPS | Critic near zero, reward skew |
| results(6).zip | FAST V3 | 32768 | 272,819 s / 120,109 FPS | Initial −44,866; best −15,650 at 8192, latest −20,951 |
| results(7).zip | V3 Fresh | 65536 | 386,022 s / 169,773 FPS; session 446,670 s | Best/latest −22,037, initial −44,866 |
| results(8).zip | V4 | 32768 | 315,672 s / 103,804 FPS; session 393,323 s | Initial −6,129; best trained −8,476 at 28672; latest −8,665 |
| Chưa có | V4.1 | Target 32768 | Chưa đo | Chưa có kết quả |

Learning times là tổng chunk duration từ training_progress.jsonl; session clocks có setup/evaluation overhead, không mặc định gồm Kaggle queue/dependency startup. Không so sánh raw returns V3 vs V4 vì objective và transition đã sửa. V3 best 8192 chỉ có metrics, không có weights lưu tại mốc đó. V3 Fresh không tái tạo best cũ; cùng seed không đảm bảo identical trajectories khi chunking/logging/code khác. V4 best trained vẫn thua initial; không lựa chọn initial random network làm deployable controller. Tất cả manifests research_only=true, scientific_go=false, deployable=false ở các lần Reduced Env đã chạy; no sealed test accessed theo manifest.

V2: 4007 UP, 3171 DOWN, 1014 HOLD; explained variance gần 0; mean raw reward -7,403, std 22,965, worst -199,863. V3: EV mean .559, training backlog giảm, latest 240-decision replay khớp logged actions; offline heuristic tốt hơn PPO ở NHPP, HOLD tốt hơn theo objective ở MMPP/ONOFF, PPO tốt hơn các heuristic đã thử ở Pareto. 232 short-horizon states, HOLD tốt hơn chosen action 67 lần. V4 EV mean .655, raw mean reward -0,208, std .470, worst -9,019; best policy scaling 240/240 eval decisions. V4 HOLD vs best PPO raw return: MMPP -4,737/-7,834; NHPP -11,498/-10,472; ONOFF -5,921/-7,794; Pareto -7,077/-7,804. Mean HOLD -7,308 > PPO -8,476. 228 short-horizon states, 116 HOLD better than chosen action over 120s under subsequent HOLD. Đây là internal simulator diagnostics, không phải optimal Q hoặc live evidence.

V4.1 kiểm tra một giả thuyết numerical scaling: reward magnitude V4 đã nhỏ hơn V2 nhiều, divisor 100 có thể làm value/entropy/actor optimization tradeoff không phù hợp. Advantage normalization trong PPO làm quan hệ này không đơn giản; không kết luận chắc chắn scale là root cause. Giữ nguyên raw objective, so cùng scenarios, lưu initial reference và best trained, selection_status NO_TRAINED_IMPROVEMENT nếu không hơn initial. Không train vô hạn hoặc tune hyperparams ngẫu nhiên.

## A7. Phản biện nghiên cứu Gemini mới (Pasted text 20261125-095333)

Gemini tổng hợp gym-hpa/Gwydion, FIRM, AWARE, CoScal, HGraphScale, MARLISE, NimbusGuard, KubeScalingEnv, EKS-MPA và Digital Twin MAPPO. Điểm đáng giữ: tách forecasting–policy–environment, dùng Gym-like interface chung, modeling startup delay, deployable state, multiple objectives, safety feasibility, real benchmark. Không cần áp dụng mọi công trình cùng lúc (vertical/brownout/MARL/meta-learning/LLM guardrail nằm ngoài phạm vi). Các số % cải thiện của bài khác không chuyển sang đề tài này.

**Đính chính quan trọng đã đối chiếu bài báo gốc:** gym-hpa (NOMS 2023, Section V-C) và Gwydion (JNCA 2025, Section 5.2, Table 3) đều mô tả MultiDiscrete gồm lựa chọn deployment và lựa chọn scale magnitude. Chúng không mô tả 10 independent per-service scaling heads trong action này. Một action chọn một service, mức scale có thể ±1/±2/±3 tùy giới hạn. Do đó Discrete(21) hiện tại có cơ sở nghiên cứu, và không phải vì MultiDiscrete tên như vậy mà có simultaneous multi-service. Gwydion abstract cũng nói các actions được kích hoạt tuần tự qua deployments. Nguồn: https://imec-publications.be/server/api/core/bitstreams/c2d3a71b-09d8-421a-abf6-3090b1676e12/content và https://backoffice.biblio.ugent.be/download/01JFA38QRDQYNTHGYXJ4Z641K1/01JFA3A7FW5NVXTHSKEGFDXVHJ (đọc text trích xuất Section/Table; truy xuất screenshot không thành công).

| Action design | Ý nghĩa | Nhận định |
|---|---|---|
| Discrete(21) | HOLD hoặc chọn 1 service và ±1 | Dễ audit, support D1 hẹp, có thể chậm ở burst; giữ hiện tại |
| MultiDiscrete([10,7]) ví dụ | Chọn service và magnitude {-3..+3} | Hai heads, vẫn một service; có HOLD trùng lặp; bounds phối hợp cần xử lý |
| MultiDiscrete([3]*10) | 10 service heads, từng head DOWN/HOLD/UP | 30 logits, 59049 joint combinations, không cần 59049 output logits; head masks riêng không đảm bảo global budget, need joint admission/coupling |
| MARL/MPA | Multi-agent hoặc horizontal+vertical | Ngoài phạm vi luận văn hiện tại |

Từ 30s interval, nếu cần 5 distinct service UPs thì action cuối sớm nhất sau 120s cộng startup. Đây là ràng buộc năng lực điều khiển, không chỉ learning issue. Có thể đo offline upper-bound reachability/sensitivity với các action sequences khả thi; chỉ đổi action space khi chứng minh giới hạn này là blocker, không dựa trên một tổng thuật. Nếu mở rộng multi-action, cần data/action support và fair baseline, mask/admission thống nhất train/serve. Không dùng heuristic chọn bottleneck làm input hoặc action filter để ép RL, trừ safety constraints.

AWARE ATC23: Gym-like wrapper và bootstrapping/meta-learning/safe exploration trên cloud thật, là precedent cho tách policy/runtime, không phải lý do chuyển sang DDPG hoặc offline replay buffer trong luận văn. https://www.usenix.org/conference/atc23/presentation/qiu-haoran . MaskablePPO hỗ trợ Discrete/MultiDiscrete; tài liệu https://sb3-contrib.readthedocs.io/en/master/modules/ppo_mask.html . Native HPA target utilization do người dùng cấu hình, không có mặc định universal 80%, sync period mặc định 15s, thuật toán có tolerance/stabilization/missing metrics. Không giả định HPA luôn mất 2–3 phút. https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/ . Các nguồn còn lại của Gemini chưa được kiểm tra độc lập từng con số/công thức trong lượt này.

## A8. Quyết định tiếp theo — một kế hoạch có điểm dừng

1. V4.1 đã có notebook, chỉ chạy một lần controlled reward-scale diagnostic nếu chưa chạy. Không đổi thêm input/weights/architecture, không tăng steps. Kết quả dự kiến xuất `GATGRU_PPO_V41_REWARD_SCALE_DIAGNOSTIC_RESULTS.zip`. Khoảng 6–8 phút theo V4, không phải đo V4.1.
2. Song song với chẩn đoán PPO, offline audit physical model bằng D1 raw evidence: xác nhận ngữ nghĩa in_flight.csv (in-flight không tự động là queue), fit/validate CPU per-Pod capacity và workflow mix, request accounting, compare recorded schedules, examine matched action effects D3 và sensitivity across plausible capacity/readiness ranges. Kiểm tra score/reward components dưới HOLD, simple feasible heuristics và bounded lookahead diagnostic để biết model có bài toán hữu ích hay không; không đưa oracle/heuristic vào observation. Không dựa vào 17 gates lịch sử, không tạo phiên bản vô hạn.
3. Nếu V4.1 vẫn kém, dừng PPO tuning. Chốt một candidate physical revision có evidence (nếu cần, service-level/workflow-class aggregate thay global min, không nhất thiết per-request simulation). Nếu V4.1 cải thiện, không tự gọi scientific GO; vẫn cần kiểm định capacity/QoS effects, observation consistency, SLO justification. D1 TRAIN sub-splits reused trace nên phát triển workload stress traces độc lập theo generator, không gọi synthetic là real holdout.
4. Freeze environment/action/reward/observation/protocol trước scientific training. Chốt SLO dựa trên requirement hoặc research target khai báo trước, không tune vì muốn PPO thắng. Dùng same action domain, resources, seeds, workload, reward. Primary comparison predictive 105D vs reactive 65D; HOLD, reactive heuristic, predictive CPU HPA-like, HPA-like simulation. Tắt baselines trong training diagnostics theo user; bật lại evaluation cuối. Ít nhất 3 seeds là thiết kế đề xuất, report uncertainty/paired outcomes; không đảm bảo kết quả tốt hơn. Chọn model bằng development, final evaluation không dùng để tune.
5. Shadow-mode read-only trên K3s: shared preprocessing, real collector, stale/missing data, latency semantics, model/scaler order, action mask, inference timing, feasible resource budget. Không cho policy scale. Sau khi có policy đạt tiêu chí và user phê duyệt, run live benchmark native HPA vs selected policy/necessary ablation trên matched workloads, balanced arm order, reset/restore, không đồng thời controller ownership. Report p95/p99 thật, SLO violations, successful ops, errors, CPU request core-seconds, churn. Nếu offline evidence không đủ, thiết kế đúng phép đo bổ sung cần thiết thay vì đo rộng; không hứa simulator fidelity PASS.

**Điểm dừng:** Không retrain GAT–GRU, không quay lại 89D, không xây lại chi tiết scheduler, không mở sealed TEST để tune, không train local, không gửi thêm checkpoint input. V4.1 là diagnostic, chưa phải policy cuối. Hướng nghiên cứu giữ centralized predictive autoscaling; multi-action chỉ là phương án nếu có bằng chứng giới hạn single-action ảnh hưởng mục tiêu. Mục tiêu không phải tối ưu reward trên Kaggle bằng mọi giá; là policy có khả năng triển khai và được đánh giá công bằng.

## A9. Nguồn và mức độ kiểm tra cập nhật

- Đọc lại báo cáo lịch sử `BAO_CAO_TONG_KET_KLTN_25-11-2026.md` (Phần B bên dưới), các bảng/calibration/readiness/D3 và handoffs từ các lượt trước. Không chạy lại toàn bộ thí nghiệm cũ trong lần tổng hợp.
- Đối chiếu trực tiếp manifests của results(4)–(8), training_progress.jsonl, policy_learning_snapshots.csv, V4 autonomous_forecast_validation.csv, qos_replay_before_after.csv, recorded_telemetry_observation_checks.csv và reduced_calibration.json. Tính lại learning duration/FPS và mean development returns. Các kết quả offline action sensitivity và replay đã thực hiện trong các lượt trước, giữ giới hạn như báo cáo.
- Đọc source notebook V4.1 để kiểm tra REWARD_SCALE=1, direct paths, target 32768, training flag, no baseline, selection status, physical/observation contract. Chưa chạy V4.1, không tạo notebook mới trong lượt tổng hợp.
- Đọc toàn văn tài liệu Gemini được user cung cấp; đối chiếu gym-hpa/Gwydion, AWARE, HPA và MaskablePPO qua nguồn gốc. Chưa xác minh toàn bộ literature table hoặc con số cải thiện khác. PDF text được truy xuất, screenshot không tải được.

---

# PHẦN B — LỊCH SỬ CHI TIẾT TRƯỚC REDUCED ENV (ARCHIVE)

Phần dưới giữ nguyên bản báo cáo lịch sử 25/11 trước các lần V1–V4.1. Những đoạn "hiện tại", "đang huấn luyện", "next action", "chưa train" ở phần này chỉ đúng tại mốc cũ, không thay thế Phần A. Hợp đồng MultiDiscrete([3]*10), reward v6 và các kế hoạch 89D là historical implementation. Giữ nguyên để truy vết các lần thu metrics và thay đổi đã thực hiện.


> **Phạm vi và mức độ xác nhận.** Bản cập nhật ngày 25/11/2026, kế thừa báo cáo 23/11. Phân biệt số liệu lịch sử, kết quả đo K3s, kết quả Kaggle, kiểm thử phần mềm, mô hình ứng viên và kế hoạch chưa thực hiện. Đối chiếu trực tiếp ZIP `THESIS_FINAL_RESEARCH_HANDOFF.zip`, `results (16).zip`, `results(4).zip`, báo cáo GD073–GD075 và dữ liệu phân tích D3 trong handoff. Những kết quả lịch sử không được tái tính toàn bộ trong phiên cập nhật này. Không xem tài liệu này là chứng nhận một PPO policy đã hội tụ hoặc đã thắng HPA trên K3s.

# TÓM TẮT ĐIỀU HÀNH

**Bài toán.** Kiểm chứng liệu dự báo sampled per-service RPS và CPU bằng Edge-aware GAT–GRU có giúp MaskablePPO chọn replicas tốt hơn reactive control, xét đồng thời client-facing QoS/SLO, chi phí tài nguyên và scaling stability. Ứng dụng Google Online Boutique (11 thành phần, 10 scalable services, Redis cố định) trên K3s/OpenStack. Training RL sử dụng request-stage simulator; K3s thật là nguồn dữ liệu và môi trường external evaluation.

**Thành quả tích lũy.** Đã triển khai hạ tầng/observability; thu D0 (32 runs), D1 (30 executions), D2 (6 diagnostic runs), continuous pilot v5 và D3 (một matched pair hoàn chỉnh ngày 24/11). Có GAT–GRU gốc 10 node + 3 dynamic edge features, D0 training/ablation và D1 fine-tuning; có thêm nhánh two-head 3-feature đã train Kaggle ngày 23/11. Đã xây Grey-box Digital Twin v11.9 (14/17 internal gates), request-stage simulator, causal history, action admission và MaskablePPO.

**Thay đổi chính từ 23/11.** Kiến trúc chính được chốt lại là **frozen Edge-aware GAT–GRU v01 10+3 → 65D operational + 40D forecast → MaskablePPO 105D**. Nhánh 89D chỉ là alternative experimental track. Reactive PPO 65D và Predictive PPO 105D đã thực hiện engineering smoke 512 timesteps mỗi nhánh trên Kaggle, có cập nhật trọng số và checkpoint reload. Không còn blocker về khả năng chạy cơ bản của PPO.

**Chưa hoàn thành.** Scientific observation parity, quantitative action-response fidelity, đối chiếu readiness conventions, consistency giữa simulator source được đóng gói và source từng chạy Kaggle, scientific gate còn false-PASS vulnerability. Chưa có scientific multi-seed PPO training trên environment chung và native HPA benchmark. D3 cung cấp evidence có giá trị nhưng không chứng nhận toàn bộ 10 services.

**Quyết định.** Không retrain GAT–GRU, không chạy lại engineering smoke khi không cần regression, không mở sealed D1 TEST và chưa thu mới K3s. Ưu tiên định lượng bằng D1/D2/D3 có sẵn, sửa các lỗi kiểm định offline và xác định supported action domain. Chỉ đo bổ sung khi xác định được thông tin không thể phục hồi; nếu cần calibration mới trước training, benchmark policy thật phải diễn ra sau training. Không hứa mọi gate chắc chắn PASS.

| RQ | Trạng thái 25/11 | Evidence chính |
|:--|:--|:--|
| RQ1 Forecasting | Có kết quả, không thắng mọi baseline | D0/D1, frozen checkpoint, ablations, 3-feature negative results |
| RQ2 Digital Twin | Partial support; scientific GO chưa đạt | D1/D2/D3, request-stage dynamics, feature coverage, lifecycle |
| RQ3 PPO | Engineering integration PASS; policy efficacy chưa kết luận | 65D/105D smoke, chưa có fair full training và native benchmark |

# 1. CÂU HỎI NGHIÊN CỨU, MỤC TIÊU VÀ GIẢ THUYẾT

## 1.1. Động cơ

Autoscaling Kubernetes kiểu reactive thường quyết định dựa trên metrics đã quan sát. Tuy nhiên, workload microservices biến đổi theo thời gian và lan truyền qua call graph; scale-up còn chịu trễ do tạo/khởi động Pod. Chỉ phản ứng tại lúc CPU tăng có thể đến muộn. Ngược lại, tăng replicas quá sớm gây tài nguyên thừa, còn tăng/giảm liên tục gây churn.

Giả thuyết nghiên cứu của đề tài là: **thông tin dự báo workload/CPU tại +30s và +60s, kết hợp với trạng thái hiện tại và hành động có ràng buộc, có thể cải thiện quyết định autoscaling so với không dự báo**. Đây vẫn là giả thuyết cần thực nghiệm; không thể kết luận chỉ từ forecast MAE.

## 1.2. Ba câu hỏi nghiên cứu

| Mã | Câu hỏi | Bằng chứng cần có |
|:--|:--|:--|
| RQ1 | Graph-based temporal forecasting có ích hơn persistence/GRU/LSTM không? | MAE theo target, service, horizon, workload; split độc lập; ablation graph/edge. |
| RQ2 | Simulator có phản ánh đủ tác động action lên Pod, capacity, queue và client-facing QoS không? | Causal state transition; so khớp action response có đo thật; không dùng future trace/oracle. |
| RQ3 | Forecast giúp PPO autoscaling tốt hơn reactive và rule-based baselines không? | Paired policy evaluation: SLO, p95, throughput, failures, cost, churn; K3s thực nếu tuyên bố native-HPA superiority. |

## 1.3. Phân vai thành phần

- **Load generator:** tạo bốn loại workload NHPP, MMPP, ON/OFF và Pareto; ghi sự kiện load đã phát, không cung cấp sự kiện tương lai cho policy.
- **Online Boutique trên K3s:** nguồn telemetry thật và nơi có thể triển khai policy về sau.
- **Prometheus/Grafana/Jaeger/Istio:** CPU, memory, network, replica status, traces và quan hệ services để xây dataset/đánh giá.
- **Feature adapter:** đồng bộ timestamps, đơn vị, service order, rolling windows, masks và TRAIN scalers.
- **GAT–GRU:** dự báo tương lai từ lịch sử; **không** quyết định replicas và **không** tạo trạng thái vật lý sau action.
- **MaskablePPO:** học một stochastic policy chọn DOWN/HOLD/UP cho từng service, có action masks.
- **Request-stage simulator:** mô phỏng hậu quả action và trả observation, reward, termination; không được đồng nhất với Kubernetes thật đã hiệu chỉnh đầy đủ.
- **Kubernetes controller (mục tiêu triển khai):** chuyển scaling decision thành Kubernetes API actions khi runtime telemetry đáp ứng contract.

# 2. HẠ TẦNG, ỨNG DỤNG VÀ SERVICE GRAPH

## 2.1. Hạ tầng chính

OpenStack gồm cụm K3s ba node: `node-app` (control-plane), `node-app-worker-1`, `node-app-worker-2`. `node-loadgen` triển khai Locust và các công cụ đo tải; `node-observability` thu thập Prometheus/Grafana/Jaeger. Hai node này nằm ngoài cụm K3s. Thực nghiệm đã sử dụng ServiceLB, Istio/Envoy/cAdvisor và các công cụ truy xuất metrics, trong phạm vi đã được cấu hình theo từng campaign.

Đừng đánh đồng các lớp địa chỉ/port, khả năng quan sát telemetry hoặc quyền truy cập Prometheus giữa các lần thí nghiệm: các thay đổi infrastructure/sampling có thể làm dữ liệu thuộc phân phối khác nhau.

## 2.2. Mười một services và quyền điều khiển

| Thứ tự canonical | Service | Vai trò | PPO scale? |
|--:|:--|:--|:--:|
| 0 | `frontend` | HTTP frontend/entry point | Có |
| 1 | `adservice` | Quảng cáo | Có |
| 2 | `cartservice` | Giỏ hàng | Có |
| 3 | `checkoutservice` | Điều phối checkout | Có |
| 4 | `currencyservice` | Tiền tệ | Có |
| 5 | `emailservice` | Email xác nhận | Có |
| 6 | `paymentservice` | Thanh toán | Có |
| 7 | `productcatalogservice` | Danh mục sản phẩm | Có |
| 8 | `recommendationservice` | Gợi ý sản phẩm | Có |
| 9 | `redis-cart` | Data store giỏ hàng | **Không, 1 replica** |
| 10 | `shippingservice` | Giao hàng | Có |

Graph có 15 directed edges: `frontend → {productcatalogservice, currencyservice, cartservice, recommendationservice, shippingservice, checkoutservice, adservice}` (7), `recommendationservice → productcatalogservice` (1), `checkoutservice → {paymentservice, productcatalogservice, shippingservice, emailservice, currencyservice, cartservice}` (6), `cartservice → redis-cart` (1). Tổng 15. Đây là topology hợp đồng mô hình; không tuyên bố ứng dụng không có edge/runtime calls nào khác.

# 3. NHẬT KÝ CÁC LẦN THU DỮ LIỆU VÀ ĐIỀU TRA THỰC NGHIỆM

## 3.1. D0 — Chiến dịch forecasting đầu tiên (32 runs)

**Mục đích:** hình thành dataset thật để so sánh các mô hình chuỗi thời gian và GNN. Bốn workload families, mỗi family tám runs, dưới HPA lịch sử. Split frozen: **24 TRAIN, 4 VALIDATION, 4 TEST**. Metadata D0 ghi 3.661 TRAIN windows, 609 VALID windows, 611 TEST windows ở cấu hình history=18, horizon=6. Các windows không được vượt qua ranh giới run/split.

**Metrics:** per-service sampled Jaeger spans/RPS, latency, CPU, memory, network, replicas, edge call rate/ratio/latency; xây 10 node + 3 edge features. HPA quyết định scaling trong campaign này, vì vậy `replicas` và demand đồng biến theo chính sách đã sử dụng; D0 không định danh được kết quả của mọi counterfactual scaling action.

**Bài học:** đủ làm supervised forecasting và đánh giá trên miền D0, không đủ để chứng minh Digital Twin causal fidelity. **D0 TEST đã được dùng trong đánh giá lịch sử**, nên không được gọi là blind test mới cho mọi quyết định sau đó.

## 3.2. D1 — Campaign calibration/validation và fine-tuning (30 executions)

**Phân tách:** 11 TRAIN, 8 VALID, 8 sealed TEST, 3 CONTROL theo `campaign_order.json`. Các tập dùng cho phát triển mô hình và simulator được kiểm soát theo execution ID, không trộn windows của cùng run vào những split khác nhau. TEST D1 **chưa mở cho development hiện tại**.

**Nguồn:** `meta.json`, `arrival_trace.csv`, `node_metrics.csv`, tracing/service metrics, Pod timestamps và các outputs từ campaign. Đây là dữ liệu thật của những trạng thái và can thiệp đã chạy, không phải dữ liệu cho mọi action mà PPO có thể thử trong simulator.

**Điểm kỹ thuật đã sửa qua các lần:** timestamps trong `arrival_trace.csv` là elapsed time từ `meta.start`; node timestamps là epoch; ở một representative run node metrics xuất hiện sớm hơn origin 7 giây. Dùng `meta.start` làm đồng hồ gốc, tránh gán lệch 10s bins. `node_metrics.replicas` là Kubernetes **available replicas**, không phải desired replicas. CPU target/feature phải tôn trọng khoảng đo Prometheus 40s. Tracing sampled spans không tự động là HTTP RPS tuyệt đối.

**Sử dụng:** D1 TRAIN/VALID phục vụ DL adaptation và các phép đo simulator; D1 TEST giữ kín cho evaluation cuối, không dùng để tune.

## 3.3. D2 — Diagnostic intervention (6 runs)

**Mục tiêu:** khảo sát hành vi scaling thực tế như startup/READY, response khi đổi replicas, clock alignment và các trạng thái vận hành chưa đo rõ từ D1. Bằng chứng lịch sử mô tả D2 tập trung vào frontend/currencyservice trong bối cảnh MMPP. Vì phạm vi can thiệp hẹp, D2 **không chứng minh tác động đồng thời trên 10 services hoặc đầy đủ bốn workloads**.

## 3.4. Continuous pilot v5 — 4 experimental arms

Có bốn arms hoàn tất trong source/handoff lịch sử, báo cáo **13.712 client operations và 743 inventory observations**. Mục tiêu là kiểm tra cơ chế can thiệp/quan sát liên tục, phục vụ hiểu trạng thái thực. Kết quả hữu ích làm diagnostics; không đủ để coi là thử nghiệm ngẫu nhiên đối chứng toàn diện cho PPO.

## 3.5. P2 và các kế hoạch can thiệp tiếp theo

Các hồ sơ lịch sử có P2 fixed-counterbalanced/front-end MMPP và một phương án mở rộng nhiều workload/intensity; báo cáo audit ngày 18/11 nêu **P2 v3 chưa có paired runs hoàn tất**. Không được tính kế hoạch chưa thực thi thành campaign đã thu dữ liệu. Không tính P2 vào dữ liệu đã hoàn tất; quyết định campaign mới phải dựa trên phần evidence còn thiếu sau offline validation.

## 3.6. D3 B7_11001 — prospective matched intervention (24/11/2026)

**Mục tiêu:** đo hậu quả thực của scale-up và độ trễ Pod readiness, kiểm tra simulator dự báo capacity/QoS sau hành động, bổ sung evidence API/clock/rollback mà D1 sampled telemetry chưa cung cấp.

| Thông số | Giá trị |
|:--|:--|
| Workload, seed | Pareto, 11001 |
| Duration | 600s mỗi run |
| Registered arrival events | 1.800 mỗi nhánh |
| Action anchor | t=240s |
| Intervention | `recommendationservice` 1→2, sau đó restore 2→1 |
| Control | MATCHED_HOLD, không gọi scale API |
| Kết quả | Hai runs COMPLETED, structural audit complete, baseline restored |
| Client request rows | 11.964 mỗi run |
| Telemetry samples | 238 intervention / 243 HOLD |
| Action-anchor lateness | 0,000452s / 0,001658s, trong tolerance 2s |

Run IDs: `D3-B7_11001-INTERVENTION-0119f58b0435` và `D3-B7_11001-MATCHED_HOLD-993f769e2117`. Attempt `attempt_20261124T034209Z_1271373`. Có START/FINAL receipts, clock bound và API ACK. Registered trace identity giống nhau; không đồng nghĩa mọi operation timestamps giống nhau.

**Vấn đề vận hành trước khi chạy thành công:** checkout redirect POST→GET do URL double slash; SSH/ControlPersist và nested SSH stdin; capacity preflight, resource request semantics với init/native sidecar và Pod overhead; taint control plane; evidence/receipt paths; action scheduler bị telemetry capture chặn. Một attempt có lateness 2,163s vượt tolerance, không tính là matched pair hoàn tất. Sau khi tách action scheduling path, pair chính thức chạy thành công. Đây là sửa collection infrastructure, không phải cải thiện trực tiếp forecasting accuracy.

### 3.6.1. Lifecycle timeline

| Mốc (elapsed từ run anchor) | Giá trị |
|:--|--:|
| Scheduled action anchor | 240,000s |
| Actual API request | 243,434s |
| API ACK | 243,758s |
| Pod Ready-condition | 309,189s |
| First sampled Deployment Available=2 | 312,953s |

Khoảng cách anchor→Ready là 69,189s; API ACK→Ready khoảng 65,431s. Không đồng nhất với container startup time. `recommendationservice` sử dụng gRPC readiness probe `initialDelaySeconds=60`, `periodSeconds=5`, `minReadySeconds=0`; một Pod hiện hữu có container start→Ready khoảng 61s. Diagnostic simulator cũ dự kiến Ready tại t=265s, sớm hơn Ready thực 44,189s. Startup floor 60s là candidate correction cần xét thứ tự override và tách các phase, không phải tham số fit 69,189s dùng chung.

### 3.6.2. Client QoS

| Request-start cohort | UP p95 (ms) | HOLD p95 (ms) | UP − HOLD (ms) | Completed UP/HOLD |
|:--|--:|--:|--:|:--|
| [0,240) | 232,419 | 228,243 | +4,176 | 4.711/4.711 |
| [240,300) | 234,888 | 237,113 | −2,226 | 1.134/1.135 |
| [300,600) | 253,413 | 251,401 | +2,013 | 6.034/6.033 |

Các cohorts trên không ghi nhận lỗi/censoring. Tổng request rows mỗi run lớn hơn tổng ba cohorts, vì vậy không thay thế full-log accounting bằng số ở bảng. Đây là completed-uncensored p95 theo request-start cohorts. Cửa sổ [300,600) chứa thời gian trước Ready; baseline p95 cũng khác nhau. Không khẳng định scale-up làm xấu hệ thống hoặc không có ích ở mọi workload. Một pair không đủ định lượng between-run uncertainty, order effects hay general causal effect.

**D3 thực sự cải thiện điều gì?** Có API/Ready evidence, phát hiện simulator capacity onset quá sớm và cho thấy scale-up có thể tăng cost mà chưa giảm p95. D3 chưa chứng minh candidate lifecycle model tốt hơn trên independent validation; chưa giải quyết observation parity, memory/network, Redis trace identity hay joint scaling. Nếu dùng D3 để fit, không được gọi chính D3 là independent holdout.

## 3.7. D1 action support và raw coverage cập nhật

Audit GD073/GD074 kiểm tra TRAIN v6: 11 runs, 234 manifest file hashes. Có 33 scheduled intervention events: 22 UP+1, 11 reset DOWN−2 và 297 HOLD service-components; không có concurrent scheduled actions trong TRAIN, chưa xác lập isolated DOWN−1. 33/33 TRAIN events có desired/available corroboration trên sampled grid. Một VALID run `2d98c92cf406e07a4533` có 17/17 corroborated changes, nhưng là run tương quan, có joint schedules; không phải 17 exact API ACKs hoặc independent causal trials. D1 VALID 8 runs là split toàn campaign; audit parity hiện chỉ trên một run, không nhầm hai phạm vi.

## 3.8. Cảnh báo data semantics và phạm vi thực nghiệm

1. Jaeger sampled span rate không bằng total ingress HTTP RPS; sampling configuration không tự xác định effective sampling probability cho mọi service.
2. Exogenous arrival events/s không bằng client operation rate hay internal RPC rate.
3. Desired, Ready, Available và physical Pod counts khác nhau; sampled availability là interval-censored.
4. Run-level split không làm overlapping windows thành independent replicates.
5. D1 VALID đã được xem nhiều lần để development; giữ D1 sealed TEST kín, không tự gọi VALID là blind confirmatory test.
6. Không lấy dữ liệu diagnostic ghép hồi tố vào TRAIN để cải thiện kết quả; cần version/split mới nếu thay đổi protocol.
7. Một matched pair không tự chứng nhận cả action space. Không sử dụng planned schedule làm exact action timestamp.

# 4. LỊCH SỬ CHỈNH SỬA DEEP LEARNING

## 4.1. Các phiên phát triển DL trước khi có PPO

| Lần/giai đoạn | Can thiệp chính | Vì sao | Kết quả / ranh giới |
|:--|:--|:--|:--|
| DL-1 | Forecast baseline RNN/LSTM/GRU và GAT–GRU trên D0 | Cần học temporal load/resource | Có đối chứng nhiều model; không có winner tuyệt đối ở cả hai targets. |
| DL-2 | Feature engineering, chọn 10 node + 3 dynamic edge | Khai thác dependency graph và telemetry thật | Feature contract được phê duyệt; không phải mọi đặc trưng causal/action-conditioned. |
| DL-3 | GAT–GRU v05; Optuna 24 trials, final 5 seeds | Chọn cấu hình và kiểm tra ổn định training | Frozen artifact D0, inference/handoff và đánh giá lịch sử. |
| DL-4 | Graph/edge/topology ablations, GRU node-only và LSTM comparisons | Kiểm tra đóng góp graph | GAT giúp về một số metric, nhưng shuffled topology có thể ngang/vượt real graph trong một negative control. |
| DL-5 | D0 → D1 transfer và D1 fine-tuning | Domain shift khiến model cũ suy giảm | Có `final_gatgru_finetuned.pt`; đây vẫn là model 10+3 cùng mục tiêu sampled service RPS/CPU. |
| DL-6 | Thử horizon dài, smoothing, lag và các diagnostics | Khảo sát sai số theo workload/phase | Không khóa những candidate thiếu kết quả thành mô hình chính. |
| DL-7 | Phát hiện lệch DL–RL measurement domain | Simulator không có 10+3 quan sát tương đương | Không chèn số 0 giả cho memory/network hoặc tự suy edge Jaeger latency. |
| DL-8 | Thiết kế two-head shared-contract 3 features | Cho D1 và simulator dùng chung feature definitions | Target và input mới; **không phải fine-tune cùng một network 10+3**. |
| DL-9 | Huấn luyện two-head trên Kaggle 23/11/2026 | Cần checkpoint dùng được với PPO 89D | Có checkpoint/scalers/SHA/VALID metrics; **không cần retrain trước PPO smoke**. |

## 4.2. Kiến trúc edge-aware GAT–GRU 10 node + 3 edge features (gốc)

**Node input** `[B,18,11,10]` với features: `rps_in`, `rps_in_delta`, `rps_per_replica`, `latency_p50_ms`, `latency_p95_ms`, `cpu_cores`, `mem_mib`, `net_rx_kBps`, `net_tx_kBps`, `replicas`. **Edge input** `[B,18,15,3]`: `call_rate`, `call_ratio`, `edge_latency_p95_ms`. Graph topology có 15 named edges.

Model dùng edge-aware attention qua node nguồn, node đích và edge attributes, tiếp theo GRU theo thời gian cho từng service. **Output** `[B,6,11,2]`: sampled service `rps_in` và `cpu_cores` ở +10..+60s. Checkpoint fine-tuned D1 gốc: `final_gatgru_finetuned.pt` (SHA-256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`). Không đưa checkpoint này vào model class three-feature bằng cách ép shapes.

Một số D0 VALID matched-window kết quả 18 bước lịch sử: persistence RPS MAE 1,3166 / CPU MAE 0,02227; GAT–GRU 1,0101 / 0,01368; joint LSTM 0,9955 / 0,01391. Nghĩa là GAT–GRU cải thiện hơn persistence trên miền D0, nhưng LSTM có RPS tốt hơn ở so sánh này, GAT–GRU có CPU tốt hơn. Đây là các metrics cho target **sampled spans/s**, không so trực tiếp với exogenous events/s ở model mới.

## 4.3. Kiến trúc two-head GAT–GRU 3 node features + static graph (nhánh thay thế ngày 23/11)

**Input:** `[B,18,11,3]` từ 18 bins lịch sử ×10s. Features theo thứ tự: `exogenous_arrival_rps` (events/s đã phát từ load generator; lặp như global feature trên mỗi node), `cpu_cores` (CPU từ cửa sổ trailing 40s), `replicas` (available/READY). Giữ 15 topology edges, **không có ba dynamic edge attributes**. Target forecast 6 bước 10s:

- Global demand head: `[B,6,1]` cho exogenous arrival events/s, chỉ tính loss một lần ở graph level.
- CPU per-service head: `[B,6,11,1]` cho 11 services, gồm Redis.
- Train theo supervised Huber loss trong scaled space; mã hiện tại dùng 0,5 demand + 0,5 CPU, TRAIN-only scalers, early stopping, validation theo run.

**Trong nhánh 89D, PPO chỉ lấy index horizon 2 và 5**, tức +30s/+60s: `2 × (1 demand + 11 CPU) = 24` forecast values. Forecaster frozen trong RL; hành động PPO ảnh hưởng forecast tương lai **thông qua observation mới do simulator tạo**, chứ không qua DL tự sinh physical transition.

## 4.4. Vì sao từng chuyển từ 10+3 sang 3 features, và vì sao khôi phục 10+3?

**Về thuật ngữ:** “10 + 3” nghĩa là **10 feature trên mỗi node** và **3 dynamic feature trên mỗi cạnh**, không phải 13 cột trong một tensor; “3” mới nghĩa là **3 node features trên 11 services, dùng graph topology tĩnh**, không phải ba edges.

**Vấn đề phát sinh thực tế:** DL gốc được train với memory/network/Jaeger tracing và sampled service/edge latency từ K3s. Khi PPO đưa action `UP/DOWN` vào **request-stage simulator**, simulator biết được CPU, READY/desired/physical Pod count, invocations và queue; nó **không tự biết** memory, network hay phân phối *sampled traces theo đúng Jaeger measurement semantics* tương ứng với trạng thái phản thực mới. D1 chỉ có những trạng thái đã thu, không thể “chép” memory/network của một run lịch sử vào bất kỳ state mới do PPO tạo.

**Lỗi nếu cố giữ 10+3 mà không xử lý:** điền missing memory/network bằng 0, nhân sample rate giả định, hoặc tạo edge p95 từ request stages sẽ khiến model có tensor đúng shape nhưng **sai miền dữ liệu**. Một diagnostic lịch sử cho thấy zero memory/network trong 61 TRAIN windows làm thay đổi output khoảng 6,36 RPS và 0,046 CPU core; đó là **prediction shift**, không phải prediction error, nhưng đủ để bác bỏ lập luận “zero placeholders vô hại”.

**Tại sao chọn 3:** chọn các tín hiệu có thể xây trên cả D1 và simulator theo **một định nghĩa nhân quả**: past emitted arrival-event count, CPU rate đo theo cửa sổ tương đương, available replicas. Từ đó tạo forecaster mới + 89D PPO. Lựa chọn này là **giải pháp khả thi tích hợp**, **không phải chứng minh 3 features tốt hơn 10+3**. Nó đánh đổi một phần thông tin động của service call graph lấy measurement compatibility.

**Đánh đổi khoa học:** mô hình mới dự báo **global exogenous events**, không còn dự báo sampled service RPC RPS theo từng node như mô hình cũ. Nó có thể mất thông tin `edge_call_rate/call_ratio/edge_p95`, do đó kết luận “PPO sử dụng GAT edge-aware dynamic telemetry” sẽ sai nếu thực tế policy dùng two-head 3-feature. Một graph tĩnh vẫn cho message passing, nhưng **không đồng nghĩa đã kiểm chứng giá trị dynamic edges**.

**Có bắt buộc train lại DL?** Không về nguyên lý PPO: policy có thể nhận bất kỳ forecast tensor hợp lệ. Để dùng frozen 10+3 model trong simulator, cần một adapter sinh tất cả 10+3 theo measurement semantics, hoặc thay environment/thu thập đủ can thiệp; thời gian/khả năng chứng minh chưa đảm bảo. Nhánh 3-feature đã được huấn luyện để giải bài toán tích hợp, không thay thế checkpoint 10+3. **Không có thêm yêu cầu retrain lần nữa sau khi checkpoint 3-feature đã tồn tại.**

**Lối đi khác hợp lệ trong tương lai:** (A) dùng 10+3 cùng runtime K3s telemetry đúng sampling, tránh simulator rich-feature gap; (B) bổ sung memory/network/edge observation models đã được kiểm chứng cho simulator; (C) triển khai 3-feature với loadgen past-arrival counter và công khai giới hạn rằng K3s controller độc lập chưa chắc có tín hiệu arrival như môi trường thí nghiệm. Lựa chọn A/B cần kiểm định riêng. Quyết định ngày 25/11: ưu tiên B, giữ frozen v01 10+3 và cải thiện observation adapter, dùng nhánh 89D như thực nghiệm thay thế. Không retrain v01 nếu không có thay đổi hợp đồng được phê duyệt.

# 5. KẾT QUẢ DL VÀ CÁCH DIỄN GIẢI

## 5.1. Artifact two-head lịch sử ngày 23/11

Nguồn theo báo cáo ngày 23/11: `results (14).zip` (không tái mở trong lượt cập nhật này), bên trong có `D1_TWO_HEAD_RESULTS.zip`, `d1_two_head_results/two_head_gatgru_best.pt`, `train_scalers.pkl`, `train_scalers.npz`, `metrics.json`, `checkpoint.sha256`. Hash file checkpoint thực tế khớp text: **`14801332d17139f084efa402555c0cbb0f48f74b871b8245b3b8529d190c710f`**.

Kaggle log báo **1.991 TRAIN windows/11 runs và 1.450 VALID windows/8 runs**, không dùng TEST; graph validation loss tốt nhất `0.0716659`, no-graph GRU validation loss `0.0674633`. Các loss normalized-space **không phải** physical MAE nên không so trực tiếp với bảng sau. Báo cáo code có field `model_weights_updated=False` từ phase dữ liệu; nó không phủ định epochs training trong log nhưng cần xem metadata provenance nếu dùng trong publication.

## 5.2. So sánh MAE trên VALID

| Model | Global demand MAE TB 6 horizons (events/s) | CPU MAE TB 6 horizons (cores) | Nhận xét |
|:--|--:|--:|:--|
| **Static-graph two-head GAT–GRU** | 1,61857 | 0,02372 | Tốt hơn GRU về demand, kém persistence ở cả hai mục tiêu TB. |
| No-graph GRU | 1,90193 | 0,02316 | Ablation không message passing, CPU khá gần GAT–GRU. |
| **Persistence** | **1,61752** | **0,01486** | Demand ngang GAT–GRU và CPU tốt nhất. |

**Đúng hai horizons PPO sử dụng:**

| Target | Mốc | GAT–GRU | No-graph GRU | Persistence |
|:--|:--|--:|--:|--:|
| Demand (events/s) | +30s | 1,64080 | 1,92381 | **1,60241** |
| Demand (events/s) | +60s | 1,78820 | 2,02796 | **1,70945** |
| CPU (cores) | +30s | 0,02364 | 0,02255 | **0,01479** |
| CPU (cores) | +60s | 0,02513 | 0,02553 | **0,01809** |

**Diễn giải khoa học cho nhánh 3-feature:** GAT–GRU **chưa chứng minh thắng persistence** ở những forecast channels PPO dùng, nhất là CPU. Không đổi reward, train lại vô hạn hoặc bỏ metrics. Có thể chạy downstream policy evaluation để kiểm tra liệu tín hiệu dự báo dù MAE kém hơn vẫn hữu ích ở những thời điểm cần scaling; đây là giả thuyết, không phải kết luận. Không so các giá trị events/s này với MAE sampled spans/s của 10+3 model cũ như hai thí nghiệm giống nhau.

## 5.3. Frozen v01 10+3: checkpoint và kết quả gốc được giữ

| Artifact/metric | Giá trị |
|:--|:--|
| Frozen D1 checkpoint | `final_gatgru_finetuned.pt` |
| SHA-256 | `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c` |
| D1 final-fit TRAIN windows | 2.002 |
| Epochs | 14 (median epoch count từ inner development folds) |
| Batch size / LR | 32 / 5,35e−5 |
| Loss | Huber(delta=1), D0-scaled targets |
| Scaling | Frozen D0 scalers, không refit D1 |
| TRAIN loss đầu/cuối | 0,027303 → 0,014484 |

D0 historical TEST của selected GAT–GRU: RPS MAE 0,987760 ± 0,012423; RMSE 2,974199 ± 0,029794; CPU MAE 0,012718 ± 0,000153; RMSE 0,036282 ± 0,000621 (mean ± std qua kết quả model được lưu). Không gọi TRAIN loss hoặc TRAIN predictions của final fit là independent generalization. D0 TEST đã được sử dụng trước đây. Nguồn: `01_GATGRU/checkpoint_metadata/final_fit_report.json`, `07_RESEARCH_RESULTS/RQ1/gatgru_selected_test_metrics_summary.json` trong handoff.

## 5.4. Kiến trúc chính thức và feature lineage sau GD075

Giữ input `[B,18,11,10]` và `[B,18,15,3]`, output `[B,6,11,2]`, dự báo sampled spans/s và CPU cores tại +10…+60s. Lấy horizon indices 2 và 5, 10 controllable services, hai targets: `2×10×2=40`. Redis vẫn trong graph nhưng không lấy forecast trực tiếp vào 40D control branch. PPO 105D = 65+40. V01 sử dụng `CORRECT_COVERAGE=False`; không tự suy true RPS từ sampled span rates. Historical preprocessing có bounded causal forward-fill tối đa 3 bins cho gauges, sau đó defaults; reindex/zero-fill service/edge là preprocessing convention, không phải observed physical zero. Delta có signed log transform theo source. V02 là candidate contract về masks/provenance, không tự tương thích với checkpoint v01 nếu đổi population hoặc preprocessing.

GD072–GD074 từng chuẩn bị retraining notebook v02; GD075 cũ không chạy, GD075 revised giữ checkpoint v01. Không có bằng chứng một checkpoint v02 đã train hoặc thay thế v01. Frozen inference đã chạy trong 105D engineering smoke.

# 6. LỊCH SỬ DIGITAL TWIN VÀ RL ENVIRONMENT

## 6.1. Các lần chỉnh environment

| Phiên/giai đoạn | Điều chỉnh/động cơ | Những gì đã được chứng minh / chưa chứng minh |
|:--|:--|:--|
| ENV-1: Grey-box ban đầu | Graph, capacity, resource/queue, latency surrogate | Có mô hình cơ chế, chưa phải causal autoscaler. |
| ENV-2: Pod lifecycle | Desired → starting → ready; terminating/draining; timestamps | Pod không scale tức thì; hỗ trợ kiểm thử clock và readiness. |
| ENV-3: Calibration/validation gates | D1 factual traces, conditional replay, 14/17 internal gates (v11.9) | Còn thiếu conditional rollout skill, conditional SLO calibration và randomized intervention evidence. |
| ENV-4: Diagnostic D2/v5 | Startup/READY/action response, time alignment | Cải thiện hiểu cơ chế; không đủ làm full causal model mọi workload. |
| ENV-5: Request-stage simulator | Workflow stages, service queues, accepted/completed/rejected/cancelled/unfinished, Pod CPU/capacity | Có action-conditioned transitions, không đồng nhất latency distribution thật. |
| ENV-6: Scaling nhiều service | 10-dimensional actions, lifecycle in-flight, cooldown, budget/accounting | Các lệnh có thể đồng thời; K8s scheduler không được mô tả sai là xử lý hoàn toàn tuần tự. |
| ENV-7: CPU optimization | Giảm overhead request/session stepping, V7/V10 performance overlay, SHA-matched source | Có bằng chứng tối ưu source, chưa mặc định PPO wall-clock FPS tăng theo cùng tỷ lệ. |
| ENV-8: Feature parity | Tách exogenous vs endogenous; lịch sử 18×10s; 40s CPU rate; READY replica | Source shared history và preflight; engineering E2E 105D được xác nhận ở giai đoạn sau. |
| ENV-9: Source packaging | V4 replay package, V10 embedded prelude, source discovery, hash manifests | Parse/compile PASS ở giai đoạn này; runtime smoke 105D đã chạy sau khi chuyển v6. |

## 6.2. Dynamics của request-stage simulator

Simulator dùng 1-second ticks, control interval 30s. Mỗi Pod có trạng thái `starting`, `ready`, `terminating`/draining, `removed`. Request có thể `waiting`, `active`, `completed`, `cancelled`; các operation groups có graph dependencies và join/parallel stages. CPU work gắn với capacity của từng Pod READY; queue tích lũy khi offered load vượt khả năng phục vụ. Trong hiện thực simulation, source có admissions/limits và các counters bảo toàn. Scale-up thay đổi desired/physical trước khi Ready tăng; scale-down có thể gây khoảng chồng lấn tài nguyên khi draining.

**Ranh giới khoa học:** latency surrogate và queue-to-SLO response chưa được định danh chính xác từ counterfactual K3s. 14/17 gates là tiêu chí nội bộ, không phải chứng nhận Digital Twin đủ fidelity để dự đoán lợi ích Kubernetes. Muốn tuyên bố thắng native HPA cần experimental validation riêng.

## 6.3. M7/GD066–GD075 — lịch sử khép kín observation bridge

| Giai đoạn | Thực hiện | Kết quả/giới hạn |
|:--|:--|:--|
| M7.2/M7.3 | Audit measurement domain, stage/trace identity, timestamp và action response | Stage events không tự tương đương sampled Jaeger; chưa causal fidelity |
| GD066–GD067 | Feature lineage, source sync, parity audit | Behavioral fixtures 5/5; scientific NO_GO |
| GD068 | Candidate observer causal/resettable, provenance | Software tests, chưa đủ fitted channels |
| GD069 | TRAIN-only v5 package và resource provenance | CPU/available có support một phần |
| GD071 | Reactive engineering smoke mode | Kaggle 65D đã thực hiện sau đó |
| GD072 | Feature Contract v02, adapter, retrain preparation | Candidate; chưa chứng nhận hoặc retrain thực |
| GD073 | V6 package, coverage, service/edge order, action inventory | 11 TRAIN runs, 234 hashes; thiếu dynamic parity |
| GD074 | Right-aligned 10s raw JSONL tensors, masks, readiness fit | 33 TRAIN/17 VALID corroborated; discrepancy readiness chưa thống nhất |
| GD075 revised | Frozen v01 bridge, joint admission, fingerprints | Implementation; không chạy old GD075 retrain prompt |
| Final implementation | Hợp nhất main notebook, source verifier, engineering-only unbounded variant | 9 non-neural tests PASS theo Codex; không đủ scientific certification |
| Kaggle minimal-input revision | Nhúng helper code có hash, dùng lại v6 + model, HOLD-vs-UP probe | Predictive engineering 512 timesteps chạy thật |
| Final research handoff | Tập hợp 121 manifest entries, code/data evidence | Integrity khớp; chưa thực hiện đủ quantitative validation |

## 6.4. Tách physical dynamics và measurement model

`state_next = T(state, applied_action, workload, randomness)`; `observation_next = O(state_next, measurement_process)`. T bao gồm request queues, CPU work, service dependency stages, capacity và lifecycle. O bao gồm cửa sổ quan sát, sampling, feature mapping, imputation và preprocessing. GAT–GRU chỉ xử lý causal history từ O, không tạo physical state. Đây là hướng giữ RequestQueueSimulator thay vì sao chép CSV rows hay xây simulator khác. Đặc biệt, source-guided request stages không phải dynamic Jaeger spans. Không cho capacity tăng trước Ready; không xem scheduler là hoàn toàn tuần tự. Pending/terminating Pods còn có thể chiếm resource; Redis và system allocations phải được xét trong scientific capacity profile.

### Readiness candidate GD074

Fit từ 33 TRAIN events theo median service/direction, pooled-direction fallback khi support nhỏ. Một correlated VALID run gồm 17 events cho MAE 14,5294s, UP 15,1111s, DOWN 13,8750s. Các historical audits ghi 3,5294s và 9,4118s; chưa tái hiện nhất quán từ cùng scripts/event definitions. Không chọn con số thấp nhất. Readiness/availability interval midpoint là candidate observation, không phải exact API ACK/Pod Ready. D3 probe-delay evidence phải được tách khỏi effective startup, scheduling/controller delay và sampling lag; candidate correction cần validation trên dữ liệu chưa dùng fit.

### Measurement coverage và các channel chưa được chứng nhận

| Split audit | Node grid rows | Dynamic edge rows | Redis sampled service rows | Cart→Redis edge rows |
|:--|:--|:--|--:|--:|
| D1 TRAIN, 11 runs | 25.531/25.531 | 26.335/34.815 (75,64%) | 0 | 0 |
| D1 VALID, 1 run | 2.321/2.321 | 2.916/3.165 (92,13%) | 0 | 0 |

Node grid đầy đủ không có nghĩa mọi feature measured. Missing Redis rows không chứng minh zero traffic. Redis CLIENT span không đồng nhất SERVER span; static graph không chứng minh dynamic trace attribution. Coverage không phải prediction accuracy và không cần 100% edge rows ở mọi bin nếu population thực sự trống; cần phân biệt measured, observed zero, missing, imputed, proxy.

| Feature | Measurement population | Candidate simulator mapping / giới hạn |
|:--|:--|:--|
| `rps_in` | Sampled Jaeger service spans/s, 10s | Stage invocation proxy, chưa equivalent |
| `rps_in_delta` | Delta causal từ cùng RPS population | Kế thừa mismatch |
| `rps_per_replica` | Sampled spans/s/available replica | Proxy rate/Ready, chưa parity |
| `latency_p50_ms`, `latency_p95_ms` | Service-span duration quantiles | Stage durations không mặc nhiên tương đương |
| `cpu_cores` | Prometheus trailing 40s rate | CPU accounting, calibration support một phần |
| `mem_mib` | Working-set gauge, 10s | Chưa có validated action-response model |
| `net_rx_kBps`, `net_tx_kBps` | Counter rates, 40s theo audit | Chưa có validated network response |
| `replicas` | Deployment Available gauge | Lifecycle/Ready candidate; cần alignment |
| `call_rate` | Dynamic caller/callee sampled spans/s | Thiếu identity equivalent |
| `call_ratio` | Edge rate / caller rate | Kế thừa population mismatch |
| `edge_latency_p95_ms` | Correlated edge-span duration p95 | Chưa validated model |

### Hai loại fidelity cần kiểm định riêng

- Factual observation/forecast fidelity: dùng cùng frozen predictor `f`, so sánh `f(X_real,E_real)` và `f(X_sim,E_sim)` trên aligned histories. Đo native-unit MAE/bias theo service, horizon, workload, transition; đối chiếu với forecast error thật và persistence, grouped feature occlusion. Không coi drift là forecast error, không ép forecast ít thay đổi sau UP.
- Action-response fidelity: so sánh `Δreal = Y_real(action) − Y_real(HOLD)` với `Δsim = Y_sim(action) − Y_sim(HOLD)` đối với Ready, throughput, p95, errors, resource cost. Dùng matched workload/initial state; independent episodes là statistical unit. Nếu thiếu real matched arm thì chỉ báo descriptive replay, không bịa counterfactual.

Dữ liệu hiện có đủ để thử các phép kiểm định offline và fit candidate từ TRAIN. Chưa đủ kết luận tất cả actions đạt. Giới hạn action domain theo support matrix; một simulator phù hợp mục đích không cần tái tạo hoàn hảo mọi counter, nhưng không được bỏ qua các lỗi ảnh hưởng đến quyết định và QoS.

# 7. LỊCH SỬ CHỈNH SỬA REINFORCEMENT LEARNING

## 7.1. Diễn biến phiên RL

| Phiên | Những phần đã thử/sửa | Trạng thái cần nhớ |
|:--|:--|:--|
| RL-V6 | MaskablePPO exploratory, action space/reward/state; các policy development ban đầu | Kết quả yếu/chi phí cao theo log lịch sử; không có bằng chứng thắng native HPA. |
| RL-V7 | CPU/performance overlay và SHA compatibility | Có phiên source SHA mismatch; sau đó hotfix đúng source và kiểm thử hẹp. |
| RL-V8 | Full training logic, masks/evaluation/logging/checkpoints, báo cáo CPU reliability | Có source và exploratory artifacts; không tự suy thành predictive policy cuối cùng. |
| RL-V10 | Closed-loop measurement, Env reset/step, GAT inference, action response, CPU optimization | Notebook 14-cell V10 đã kiểm tra là **preflight**, không chứa `learn()` hoàn chỉnh. |
| RL-V11 | Thử phục hồi full training, chẩn đoán feature mismatch | Một notebook skeleton 5-cell; không phải full trainer. |
| RL recovered | Khôi phục full PPO training với fail-closed feature parity | Bảo vệ khỏi dùng dummy missing telemetry; chưa train predictive policy cuối. |
| RL shared-contract | Current 65D + two-head 24D forecasts = 89D | Causal history adapter, checkpoint bridge, train-only scalers. |
| RL Kaggle final-mile | Self-contained notebook, V4 source, 512-step smoke, SHA, checkpoint 2.048 steps, time-budget stop, resume | Source-ready tại 23/11; 89D smoke chưa xác nhận. |
| RL105D recovery/GD075 | Frozen v01 10+3, 65+40D, source verifier, joint admission | Primary branch. |
| RL65D engineering | 512 timesteps trên Kaggle | Đã chạy, research-only. |
| RL105D engineering | 512 timesteps, frozen forecast, checkpoint reload | Đã chạy, research-only; scientific training chưa hoàn thành. |

Lưu ý một số bản RL trung gian trước đó có 5 services/101D hoặc obs 105D/160D tùy contract. Chúng là phiên lịch sử, không phải input schema cuối. Không báo cáo 101D/89D là state của primary 105D hiện nay.

## 7.2. RL action space và masks

**Action:** `MultiDiscrete([3]*10)` trên 10 scalable services. Theo thứ tự canonical bỏ `redis-cart`: `[frontend, adservice, cartservice, checkoutservice, currencyservice, emailservice, paymentservice, productcatalogservice, recommendationservice, shippingservice]`. Mỗi service: `0=DOWN(-1)`, `1=HOLD(0)`, `2=UP(+1)`. Có `3^10 = 59.049` tổ hợp lý thuyết trước masks.

**Ràng buộc hiện tại:** min=1, Redis fixed=1, cooldown 90s, mask `[30]`, HOLD hợp lệ. Bản cũ giới hạn max=4; notebook 105D mới `MAX_REPLICAS=None`, `CAPACITY_PROFILE_PATH=None` chỉ phù hợp engineering unbounded mode, không đại diện tài nguyên Kubernetes vô hạn. Scientific mode cần capacity profile phù hợp cluster. Independent masks theo từng head không đảm bảo joint feasibility; admission kiểm tra proposed → translated → projected → applied. Ví dụ baseline 10 controllable replicas, budget 12 và unit CPU requests thì tối đa hai UP theo fixture; phải tính thêm Redis, pending/terminating và resource reservations khi dùng physical capacity. Không resume qua source/dynamics/reward fingerprints không tương thích.

## 7.3. Observation 65D reactive — từng chiều

Tổng 65 = **10 services × 6 features + 5 global features**. Với service thứ `i` (theo controlled service order), indices `[6i ... 6i+5]` có:

| Offset trong service | Feature | Định nghĩa trong Env | Ý nghĩa điều khiển |
|--:|:--|:--|:--|
| +0 | CPU utilization | CPU window gần nhất / effective capacity (có epsilon guard) | Mức sử dụng CPU hiện tại. |
| +1 | `invocations_rps` | Số service invocations enqueued trong control window / 30s | Offered load theo service, không phải sampled Jaeger RPS. |
| +2 | Desired replicas | Count yêu cầu bởi controller | Capacity dự kiến. |
| +3 | READY replicas | Count sẵn sàng thực hiện request | Capacity có thể sử dụng. |
| +4 | Physical replicas | Pod tồn tại, gồm transition | Pod overhead và lifecycle. |
| +5 | Cooldown fraction | Cooldown remaining / 90s | Kiểm soát oscillation / action legality. |

Năm global indices 60–64:

| Index | Định nghĩa | Lưu ý |
|--:|:--|:--|
| 60 | Client operations started/s (30s) | **Endogenous**; không phải exogenous arrivals/s. |
| 61 | Completed-request p95 / simulation SLO surrogate deadline | Nếu không có latency sample, dùng cờ ở index 64. |
| 62 | Cancellation/error fraction theo cửa sổ | Phụ thuộc completed/cancelled counts. |
| 63 | Redis CPU utilization | Redis không scale nhưng vẫn có bottleneck/context. |
| 64 | Has completed latency sample (0/1) | Phân biệt p95=0 với không có sample. |

Reactive CPU sử dụng interval 30s, trong khi GAT–GRU CPU history dùng trailing 40s: hai channels quan sát liên quan nhưng **không identically defined**.

## 7.4. Observation 105D predictive — hợp đồng chính thức

`o_t = concat(65D operational state, 40D frozen v01 forecasts)`.

| Index PPO | Nội dung |
|:--|:--|
| 0–59 | 10 scalable services × 6 current features |
| 60–64 | 5 global current features |
| 65–104 | 2 horizons (+30/+60s) × 10 controllable services × 2 targets (sampled RPS, CPU cores) |

Flattening order chính xác theo source bridge/checkpoint; không suy ra thứ tự target/horizon chỉ từ shape. Forecast inverse-scaled; negative-value/clipping diagnostics phải ghi nhận. Không đưa forecast vào physical transition. 89D cũ sử dụng 24 forecast dimensions (global arrivals + 11 CPU mỗi horizon), không tương thích checkpoint PPO 105D.

## 7.5. Reward đang huấn luyện

Theo source hiện tại, `r_t = -(0.8·L_SLO + 0.2·L_cost + 0.02·L_churn)`. `L_SLO` phạt new breaches, failed/cancelled, overdue still-live và terminal unfinished; failed operations, gồm rejected/cancelled theo accounting, có trọng số 3 bên trong SLO component; chuẩn hóa theo HOLD TRAIN rate. `L_cost` chuẩn hóa CPU-request/Pod-time **incremental physical allocation cost**; gồm Pod transitions, không phải hóa đơn thực tế. `L_churn` tỷ lệ number of actually applied service scale changes/10.

Không sửa reward để ép agent chọn HOLD/UP/DOWN; reward âm vẫn có thể cung cấp tín hiệu tối ưu nếu các outcomes được phân biệt. `SLO_SURROGATE_SECONDS` lấy từ simulation TRAIN/HOLD, **không tự động là SLO thực của Kubernetes**.

## 7.6. Episode và MaskablePPO hyperparameters

Cấu hình đọc từ main notebook 31 cells trong final handoff, không lấy cấu hình 89D cũ:

| Cấu hình | Giá trị |
|:--|:--|
| Run mode mặc định | PREFLIGHT |
| Environment tick / measurement bin | 1s / 10s |
| History / warm-up | 18 bins / 180s (cần kiểm tra trailing 40s CPU window) |
| Control interval / episode decisions | 30s / 60 = 1.800s control time |
| Cooldown | 90s |
| `n_steps`, `batch_size`, `n_epochs` | 512 / 64 / 5 |
| LR, gamma, GAE lambda | 3e-4 / 0,99 / 0,95 |
| Clip range, entropy | 0,2 / 0,005 |
| Target KL, max grad norm | 0,03 / 0,5 |
| Seed | 2026 |
| Absolute target timesteps | 120.320 |
| Session budget / reserve | 300 / 12 phút |
| Max replicas / capacity profile | None / None (engineering only) |

Các thông số là configuration, không phải kết quả đã thực hiện hoặc universal optimal settings. Checkpoint/resume cần khớp model, provider, dynamics, reward, capacity và action domain. Không coi resume là bitwise continuation của RNG/episode trajectory. Không train local.

## 7.7. Reactive PPO 65D — Kaggle engineering smoke đã chạy

Nguồn `results (16).zip`, nested `reactive_engineering_smoke_summary.json`: 512 timesteps, observation 65D, 10 action heads, mask 30, weights_changed=true, finite_rewards=true, invalid_action_count=0, joint_capacity_rejections=0, checkpoint_reload_verified=true, elapsed 95,7325s. `research_only=true`, `frozen_forecast_used=false`, `main_105d_result=false`, status `COMPLETED_ENGINEERING_ONLY`. Top-level manifest chứa metadata 105D và completed_steps=0 của primary branch; không dùng các trường đó để phủ định nested reactive run. Không cần lặp lại smoke nếu source không thay đổi.

## 7.8. Predictive PPO 105D — Kaggle engineering smoke đã chạy

Nguồn `results(4).zip`, `run_manifest.json`, `ENGINEERING_105D_RESET_STEP.json`, `train_episode_returns.jsonl`, checkpoint `latest.zip`.

| Metric | Kết quả |
|:--|:--|
| Mode / effective mode | PREDICTIVE_ENGINEERING_SMOKE / SMOKE |
| Status | TARGET_REACHED |
| Timesteps | 512 |
| PPO update counter | 5 (optimization epochs; không phải 5 independent rollouts) |
| Observation/forecast/mask | 105/40/30 |
| Checkpoint reload | true |
| Source sync | true |
| Sensor parity gate | false |
| Research only | true |
| Simulator variant | V6_ENGINEERING_UNBOUNDED_SENTINEL |
| Reward/dynamics changed flags | true / true |
| Sealed TEST used | false |

Frozen SHA khớp `7ea7cab1…8feac5c`; runtime queue simulator SHA `db36f429…b665c`. Đây là bằng chứng PPO learning kỹ thuật thật, không chứng minh full training/convergence. `MAIN_OBSERVATION_GATE.json` ghi thiếu certified observer module và parity NPZ/manifest; `ppo_training_executed=false` ở gate phản ánh preflight/scientific status, không phủ định actual engineering run manifest/checkpoint.

### Paired simulator probe

Cùng seed 2026, so HOLD với `frontend +1`. Applied action có thật trong simulator; scale branch READY=2 và HOLD=1 tại decision sau. Forecast L1 differences tại t=210/240/270s lần lượt 3,0506 / 16,3134 / 38,6823; operational L1 3,8831 / 14,7571 / 24,1136. Đây là sensitivity trong simulated observation space, không phải physical error metric hay real-world causal evidence. Hai nhánh probe không có negative/clipped forecast values trong 160 values được ghi mỗi nhánh; không suy rộng mọi state đều in-domain.

| Episode | Workload | Return |
|--:|:--|--:|
| 1 | Pareto | −26,3019 |
| 2 | ON/OFF | −23,7951 |
| 3 | ON/OFF | −26,9680 |
| 4 | NHPP | −27,4659 |
| 5 | MMPP | −19,2876 |
| 6 | ON/OFF | −32,3062 |
| 7 | NHPP | −28,2088 |
| 8 | Pareto | −62,8296 |

8 complete episodes, mean return khoảng −30,90; 512 steps chỉ một rollout với 5 epochs. Không kết luận learning trend từ khác biệt difficulty giữa workload. Reactive và Predictive engineering manifests có dynamics/provider fingerprints khác nhau, không dùng chúng làm fair ablation về performance.

# 8. FLOW ĐẦU-CUỐI: DL → RL → SIMULATOR → KUBERNETES

## 8.1. Training DL offline

`D0 supervised training → feature/graph ablations → D1 TRAIN fine-tuning với frozen D0 scalers → freeze v01 checkpoint + metadata + preprocessing → inference`. Nhánh two-head ngày 23/11 có pipeline riêng 3-feature, TRAIN-only scalers; không thay thế v01. Không train lại DL trong giai đoạn hiện tại.

## 8.2. Training RL offline

`TRAIN-only exogenous workload → reset/warm-up → physical state → 65D operational state + causal 18-bin measurement history → frozen v01 GAT–GRU → 40D forecast → 105D observation → mask → PPO proposes 10 service actions → joint admission → applied action → simulator advances 30×1s ticks → request/lifecycle/resource/QoS updates → reward và next observation → rollout → PPO update`. GAT–GRU frozen, chỉ actor/critic học weights. Engineering path đã chạy; scientific path cần validation. Reactive comparator bỏ 40D forecast và giữ cùng dynamics, reward, budget, workload và constraints trong nghiên cứu chính.

## 8.3. K3s deployment và native HPA evaluation

`K3s causal telemetry → đúng v01 measurement adapter → frozen forecast → PPO inference → safety/admission → scale API → observe Ready/Available/QoS`. Đây là target architecture; chưa có scientific policy deployment xác nhận. Native HPA phải chạy controller thật, tách quyền ghi Deployment với PPO, cùng matched workload/initial state và predeclared protocol. HPA-like simulator không phải native HPA.

## 8.4. Leakage và interpretation risks

- Không đọc future arrival schedule từ policy/forecast history; không dùng endogenous operations thay exogenous arrivals.
- Không fit scaler hoặc simulator trên sealed TEST, không trộn episode boundaries.
- Không đưa historical memory/network của action khác vào counterfactual state và tự gọi measured.
- Không dùng graph topology làm observed edge identity; giữ provenance/masks, missingness conventions.
- Không chỉ đánh giá completed p95 mà bỏ failures, overdue, unfinished.
- Không coi overlapping windows là trials độc lập; không chọn threshold sau khi nhìn validation.

# 9. HIỆN TRẠNG ĐƯỢC XÁC NHẬN VÀ HẠNG MỤC CHƯA HOÀN THÀNH

| Hạng mục | Trạng thái | Evidence/giới hạn |
|:--|:--|:--|
| D0 forecasting, D1/D2, pilot v5 | Đã thu | Historical campaign records |
| D3 B7 | Đã chạy | Một matched pair, restore complete |
| Edge-aware GAT–GRU 10+3 | Frozen | D0 training/ablation, D1 final fit |
| 3-feature two-head DL | Đã train | Nhánh thay thế; chưa vượt persistence |
| Grey-box v11.9 | Lịch sử 14/17 gates | Không chuyển chứng nhận sang simulator v6 |
| RequestQueueSimulator | Implemented | Mechanistic transitions, fidelity một phần |
| Observation adapter v01 | Engineering path đã chạy | Scientific parity chưa đạt |
| Reactive PPO 65D | 512 timesteps PASS | Research-only |
| Predictive PPO 105D | 512 timesteps PASS | Research-only, unbounded engineering variant |
| Full scientific PPO training | Chưa hoàn thành | Chưa đóng băng validated environment |
| Fair policy evaluation | Chưa hoàn thành | Không so historical returns khác dynamics |
| Native HPA benchmark | Chưa thực hiện | Protocol prepared, cần policies và approval |

## 9.1. Kiểm toán final research handoff ngày 25/11

File `THESIS_FINAL_RESEARCH_HANDOFF.zip`, SHA256 `93b6f79319829aa2e90af36759b7416c02d61961c7e1af8d87815877f9b1e4cb`. Manifest 121 records; đối chiếu trực tiếp 121/121 relative paths, byte sizes và SHA khớp. Handoff integrity không đồng nghĩa scientific correctness. Các reports tự nêu `pytest` chưa có trong host; 5/5 behavioral fixtures và 9/9 pure tests thuộc các giai đoạn cụ thể, không phải tất cả numerical validation đã thực hiện.

**Phát hiện 1 — source mismatch.** File `02_DIGITAL_TWIN/simulator_source/request_queue_simulator.py` trong ZIP có SHA `66c1777a2d415205c71be774d53509dbcaedeec27108f65b398c8211f9abdc73`, khác runtime v6 `db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c`. Khác hash chứng minh khác bytes, chưa chứng minh dynamics sai; cần semantic diff và canonical source selection. Notebook packaged SHA `6494f9a183f9f99fd1592ce1932886341c2a8e2359c8de0b03b6834612ee338e`. Không đồng nhất notebook source, environment source và queue simulator runtime SHA.

**Phát hiện 2 — scientific gate false-PASS.** Chạy độc lập `04_VALIDATION/scientific_gate/scientific_gate.py` với fixture có `raw_source_hashed=True`, `train_fit_only=True`, declared domain và tám required metrics `NaN`, không có raw files/source hashes thật. Hàm trả `status=PASS`, `scientific_go=True`, `reasons=[]`. Code kiểm tra numeric type nhưng không reject NaN, không verify raw evidence; không phải gate đã được chứng nhận. Cần finite/range checks, source SHA/file existence, recomputed metrics, paired run identity, sample counts và support domain. Test giả không phải bằng chứng empirical. Không quy kết gate riêng của notebook có cùng lỗi nếu chưa kiểm tra.

**Phát hiện 3 — packaging và runtime instructions.** Các tài liệu lịch sử có v4/v5; engineering smoke dùng v6 TRAIN-only + frozen checkpoint. Không tạo thêm input trùng lặp. Notebook hiện có PREFLIGHT, engineering smoke, TRAIN/RESUME/EVALUATE; source readiness không phải completed training.

**Phát hiện 4 — validation chưa được thực hiện đủ.** Handoff có source và historical evidence; chưa có paired real/sim forecast outputs, channel occlusion results, matched D3 simulator replay mới và validated action-conditioned memory/network/edge observations. Không coi việc tổng hợp ZIP là hoàn thành nhiệm vụ nghiên cứu. Latest K3s preflight chỉ `OFFLINE_READ_ONLY`, `live_cluster_contacted=false`. Không có live mutation hoặc sealed TEST được báo cáo ở phiên đó.

## 9.2. Evidence gaps và cách xử lý

| Gap | Việc cần làm | Cần đo mới ngay? |
|:--|:--|:--|
| Source mismatch | Chọn canonical v6, diff, regression tests | Không |
| NaN/attestation false-PASS | Evidence-backed validator | Không |
| Readiness discrepancy | Reconcile events/time origin/interval | Không đối với lỗi convention |
| Forecast distortion | Aligned replay, frozen inference, occlusion | Ưu tiên D1 hiện có |
| QoS/action response | D1/D2/D3 replay, uncertainty | Đánh giá gap trước |
| Redis/dynamic spans | Source/collector audit, missingness strategy | Có thể cần read-only instrumentation |
| Memory/network | Fit simple mapping TRAIN, assess output impact | Có thể cần bổ sung nếu không identifiable |
| DOWN−1/joint actions | Support matrix/restrict domain hoặc matched evidence | Tùy phạm vi khoa học |
| PPO efficacy | Fair training/evaluation | Kaggle trước |
| Native HPA comparison | Matched policy test trên K3s | Có, nếu tuyên bố real superiority |

# 10. HƯỚNG ĐI NGAY BÂY GIỜ — KHÓA PHẠM VI ĐẾN KHI HOÀN THÀNH

**Bước 1 — Sửa offline, không thu mới ngay.** Đồng bộ canonical source, sửa scientific gate và regression tests, reconcile readiness conventions, kiểm tra request/capacity invariants. Dùng D1 TRAIN để hiệu chỉnh, D1 VALID làm development validation; D3 giữ vai trò test bên ngoài nếu chưa dùng để fit. Không mở TEST. Gói handoff mới chỉ có ý nghĩa khi tạo được numerical outputs hoặc sửa defect, không thêm một vòng GD báo cáo chung chung.

**Bước 2 — Quantitative validation tập trung.** Sinh causal paired real/sim histories; frozen GAT–GRU inference, native-unit forecast gaps so với reference forecasting error; grouped occlusion; D3 matched replay và readiness/QoS response. Báo metrics theo independent run, xác định nguyên nhân residuals. Khóa supported domain (service, replica range, action, workload, capacity), ngưỡng đánh giá từ TRAIN và mục đích điều khiển trước confirmatory evaluation. Không tự đặt một threshold universal rồi nới sau khi thấy kết quả.

**Bước 3 — Quyết định evidence.** GO_LIMITED_DOMAIN nếu evidence đủ trong phạm vi khai báo; PARTIAL_SUPPORT nếu chỉ phù hợp miền hẹp; NO_GO nếu response sai/không xác định. Nếu không đạt, sửa candidate theo nguồn thật hoặc giới hạn claims, không bịa evidence. Nếu thiếu dữ liệu vật lý quan trọng, chuẩn bị một campaign đo cuối dành cho Digital Twin: read-only commissioning trước (sampling, Redis, resource metrics, clock, capacity), fixed protocol, matched HOLD/UP/DOWN/joint chỉ trong scope cần chứng minh, randomized/counterbalanced order khi khả thi, reset/rollback, raw logs/hash, calibration và prospective holdout tách biệt. Không mặc định productcatalog +1/HOLD giải quyết Redis hoặc mọi joint actions. Không đảm bảo một campaign chắc chắn PASS; hạn chế số lần đo bằng predeclared stopping rules.

**Bước 4 — Train PPO trên Kaggle.** Một notebook chính, dùng lại existing D1 TRAIN v6 dataset và frozen GAT–GRU V3 model. Reuse input SHA, không upload duplicate 57MB bundle. Nếu environment đạt supported-domain validation, train Reactive/Predictive từ scratch với cùng dynamics, reward, action domain, workload partitions, compute/training budget và nhiều seeds. Checkpoint/resume an toàn, mask-aware evaluation, diagnostics (returns, entropy, KL, explained variance, action frequencies, projection/rejection, throughput/QoS/resource/churn). Nếu chỉ có engineering support, có thể làm labeled simulation study theo assumptions nhưng không gọi là scientific sim-to-real certification.

**Bước 5 — Matched evaluation và K3s benchmark.** So sánh HOLD, reactive heuristic, HPA-like simulator, Reactive PPO 65D, Predictive PPO 105D và persistence/forecast-ablated comparator nếu đủ nguồn lực. Đo client p95/errors/SLO, request completion, pod-seconds, CPU-request seconds, churn; báo uncertainty theo runs. Nếu muốn tuyên bố native HPA superiority phải chạy native HPA và frozen policies trên K3s, riêng controller mỗi episode, matched workload và safety/rollback. Nếu không cần đo calibration mới, có thể gom independent RQ2 checks và final policy benchmark vào một chiến dịch sau training. Nếu calibration mới bắt buộc trước training, không thể gọi cùng run là final policy test trước khi policy tồn tại. Mọi load/scale/HPA/tracing mutation cần operator approval.

**Bước 6 — Hoàn tất luận văn.** Freeze phương pháp, phân tích kết quả có thật, report positive/negative findings và limitations; chỉ mở sealed D1 TEST theo protocol cuối đã phê duyệt. Không khẳng định thắng HPA từ simulator-only results. Không coi engineering smoke là trained deployable policy.

## 10.1. Phạm vi không làm

Không thu lại D0/D1/D2, không retrain frozen GAT–GRU hoặc đổi sang 89D, không mở Optuna mới, không xây simulator khác, không lặp smoke trừ regression cần thiết, không thay reward để ép agent, không hardcode max replicas cho mọi cluster. Không thu thêm metric chỉ vì coverage thấp nếu chưa xác định decision impact. Không tạo báo cáo/source bundles lặp lại thay cho quantitative experiments.

## 10.2. Các câu hỏi hội đồng có thể đặt

1. **GAT–GRU có vượt mọi baseline?** Không; D0 có lợi ích so persistence, LSTM tốt hơn một RPS metric; static 3-feature thua persistence ở các horizon PPO dùng. Hai targets khác population, không so trực tiếp.
2. **Vì sao từng dùng 89D rồi quay về 105D?** 89D giảm measurement gap nhưng mất dynamic edge contribution; 105D giữ original forecasting work. Bridge scientific compatibility vẫn cần kiểm định.
3. **PPO có trực tiếp nhận graph không?** Không, nhận 40 forecast dimensions do graph-temporal predictor tạo, cùng 65 operational dimensions.
4. **D3 cải thiện gì?** Phát hiện simulator Ready sớm 44,189s, ghi exact API/Pod-condition evidence và matched QoS; không chứng minh lifecycle candidate đã generalize hay mọi scale-up hữu ích.
5. **14/17 gates và 512 steps có đủ chứng minh?** Không; gates thuộc v11.9, smoke là software/learning integration, không phải independent scientific validation.
6. **Vì sao không cần toàn bộ telemetry hoàn hảo?** Validity phụ thuộc intended use, nhưng cần bảo toàn feature semantics, đánh giá forecast distortion và action-response, không bịa measurement.
7. **PPO có thắng HPA chưa?** Chưa; cần fair policy results và native K3s benchmark nếu tuyên bố ngoài simulator.
8. **Nếu không đủ action support?** Giới hạn domain, giữ 105D contract nếu phù hợp, không tự chứng nhận 59.049 combinations. Mask 30 bits không tự bảo đảm joint budget.
9. **SLO/cost là số thật không?** Simulator SLO surrogate và allocation cost không tự động là actual Kubernetes SLO/hóa đơn; cần report client outcomes và physical cost riêng.
10. **Nếu kết quả negative?** Vẫn báo cáo RQ1, RQ2 và RQ3 trong phạm vi đã kiểm định; không sửa ngưỡng hoặc reward để ép superiority.

# 11. TÀI LIỆU VÀ BẰNG CHỨNG NỘI BỘ ĐÃ DÙNG

1. `README_DL_TO_RL_HANDOFF.md` và `GATGRU_FEATURE_TRAINING_REPORT_2026-10-22.md` (nội dung được cung cấp trong các paste source 22/11): v05 selected features, D0, training pipeline, baseline outcomes.
2. `d0_twin_audit_notes.md` (hồ sơ source 19/11): frozen D0 split, D0 VALID comparisons, D1 Twin gates, D2/P2 coverage caveats.
3. `THESIS_CONTEXT_COMPACT_2026-11-23.md`: tổng hợp source/hotfix history, V6–V11, observational consistency, under-supported fidelity.
4. `campaign_order.json`/`package_d1_train_valid.py` và Kaggle execution log (23/11): D1 TRAIN/VALID identities, 11/8, sealed TEST policy.
5. `results (14).zip` → `d1_two_head_results/metrics.json`, `two_head_gatgru_best.pt`, `checkpoint.sha256`: kết quả DL two-head đã chạy thật. SHA đối chiếu từ bytes trong báo cáo 23/11.
6. `train_ppo_predictive_89d_kaggle_final.ipynb`, `v10_ppo_environment_source.py`, `v10_ppo_runtime_bundle.py` từ các paste source 23/11: state/action/reward/rollout và hiện trạng Kaggle PPO source.
7. Các nghiên cứu so sánh có trong hồ sơ đề tài: Liang et al. (FGCS 2026, STGNN + Q-learning); Park et al. (GRAF 2024); Xie et al. (PBScaler 2024); Bai et al. (DRPC 2024); Zhong et al. (LSTM + RL 2019). Chúng là cơ sở tham khảo phương pháp, **không** là bằng chứng trực tiếp cho hiệu quả GAT–GRU 3-feature + PPO hiện tại.

8. `B7_11001_EVIDENCE_20261124.tar.gz`, `D3_ACTION_RESPONSE_ANALYSIS.json`, `D3_AUDIT_REPORT.json`: D3 intervention/HOLD, clock, lifecycle và client outcome evidence. Bảng p95 được đối chiếu từ analysis JSON trong handoff, không tái tính toàn bộ raw request logs trong lượt này.
9. `GD073_IMPLEMENTATION_HANDOFF.zip`, `GD074_TO_PPO_HANDOFF.zip`, `D1_ACTION_RECONCILIATION.json`, `D1_READINESS_VALID_EVALUATION.json`, `D1_READINESS_TRAIN_FIT_VALID_AUDIT.json`, `FEATURE_COVERAGE_MATRIX_VI.md`: TRAIN/VALID coverage, action support, interval-censored readiness. D1 TRAIN v6 archive SHA `2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b`.
10. `GD075_REVISED_V01_BRIDGE_TO_PPO_HANDOFF.zip`, `GD075_V01_BRIDGE_VALIDATION_VI.md`, `FINAL_REPORT_VI.md`, `K3S_READ_ONLY_PREFLIGHT_VI.md`: frozen v01 recovery, source verifier, joint admission và scientific NO_GO.
11. `results (16).zip` → reactive engineering summary; `results(4).zip` → run manifest, engineering probe, episode returns, checkpoint: actual Kaggle 65D/105D smoke.
12. `THESIS_FINAL_RESEARCH_HANDOFF.zip` → `MANIFEST.json`, `01_GATGRU/checkpoint_metadata/final_fit_report.json`, `02_DIGITAL_TWIN/simulator_source/request_queue_simulator.py`, `04_VALIDATION/scientific_gate/scientific_gate.py`, `05_PPO/main_notebook/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`, `07_RESEARCH_RESULTS/RQ1/gatgru_selected_test_metrics_summary.json`. Kiểm tra byte/hash và gate negative fixture thực hiện trực tiếp trong lượt cập nhật.
13. Tài liệu phương pháp đã được tham khảo trong các trao đổi trước: [Gymnasium Env API](https://gymnasium.farama.org/api/env/), [MaskablePPO](https://sb3-contrib.readthedocs.io/en/master/modules/ppo_mask.html), [Kubernetes HPA](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/), [gym-hpa source](https://github.com/jpedro1992/gym-hpa/blob/2befe2586d3bfeba95976fc1e787e710ed90ea2d/gym_hpa/envs/online_boutique.py), [Sinan (ASPLOS 2021)](https://arxiv.org/abs/2105.13424), [FIRM (OSDI 2020)](https://www.usenix.org/conference/osdi20/presentation/qiu), [Sargent, Verification and Validation of Simulation Models](https://doi.org/10.1057/jos.2012.20), [OpenTelemetry database spans](https://opentelemetry.io/docs/specs/semconv/db/database-spans/). Các nguồn này là căn cứ thiết kế/validation, không chứng minh simulator riêng của đề tài đã đạt fidelity. gym-hpa có simulation CSV sampling và real K8s path; không sao chép transition lịch sử như causal dynamics.

---

**KẾT LUẬN CHỐT (25/11/2026):** Đã hoàn thành hạ tầng, các chiến dịch D0–D3, forecasting gốc và tích hợp kỹ thuật 65D/105D MaskablePPO. Kiến trúc chính là frozen Edge-aware GAT–GRU v01 10+3 → PPO 105D; nhánh 89D chỉ là thực nghiệm lịch sử. Đường găng hiện tại là **đồng bộ source + sửa scientific gate + định lượng observation/action-response fidelity trên dữ liệu đã có → đóng băng supported environment → fair PPO training trên Kaggle → matched evaluation → native HPA nếu đủ bằng chứng và thời gian**. Chưa đủ scientific GO cho full-domain PPO, chưa chứng minh superiority. Chỉ tiến hành phép đo bổ sung khi không thể khôi phục thông tin từ evidence hiện có; mục tiêu là hoàn thành một nghiên cứu có thể tái lập và kết luận trung thực, không phải đạt mọi gate bằng mọi giá.
