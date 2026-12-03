# KLTN MASTER R7 — 2026-11-27
## CURRENT STATE — overrides all historical instructions/status below
Stage 4/10 Predictive PPO Single-Seed Development. E18/E19 operational stability FAIL, E20 completed, E21 offline evidence completed with incomplete runner; E22 planned. Scientific GO NO-GO. Counter 0/5 upon actual delivery. All PPO training fresh from random initialization; no old PPO checkpoint input/load/resume/warm-start, including diagnostic-only reuse. In-run diagnostics from live freshly trained models allowed; frozen GAT–GRU allowed. Avoid unnecessary Kaggle runs; consolidate meaningful verified fixes. Codex prompt English, reports Vietnamese, one ZIP with evidence and source. No sealed D1 TEST, live cluster work requires separate explicit authorization.
## E19–E22 delta and evidence status
| Experiment | Parent | Changed variable | Evidence and decision |
|---|---|---|---|
| E19 inference-only | E18 | old model load | SUPERSEDED; input path error; no rerun under new rule |
| E19 fresh | E18 | diagnostic instrumentation | historical audited: seed2028 245760 steps, known return -2.007410, robustness -1.327518, mean range .432286, max case range 1.463182, min agreement .89375; FAIL. Same seed reproduction not independent. Stochastic mean range .109149; first divergence 20 branches, 12 reproduce previous return within .01; not proof physical causality. |
| E20 | E19 | exact queue-delay quadrature, fixed/refit comparison | historical audited: 288 matched cases, mean abs return delta .005222 fixed, 0/144 ranking reversals; KEEP exact fixed, REJECT QoS refit, no standalone retrain. |
| E21 | E20 | physical capacity identification, no PPO | VERIFIED archive integrity and source/registry reconciliation; no new physical patch; campaign 32 arms planned, no live runner. |
| E22 | E21 | measurement runner + trace qualification | PLANNED, no training, no live mutation. |
E19 E20 claims above from prior audits, not fully recomputed this turn. E21 evidence below directly inspected. E18/19 same seed, no scientific multi-seed promotion. Keep 225D, Discrete(21), native workload bank, balanced resets, sensitivity ensemble pending physical identification. No reward shaping or gate changes. All R6 historical text preserved verbatim below; conflicting historical instructions are superseded by current state.

# E22 input reconciliation — 2026-11-27
Stage 4/10, chưa train lại. E21 archive CRC PASS, 61/61 manifest SHA256 PASS; 8/8 trace event hashes khớp manifest. 32 arms chỉ là planned, live runner NOT_IMPLEMENTED.
## Exact capacity registry
E21 C07 tái dựng từ E16, không phải registry E19. So sánh trực tiếp 99 rows theo service/scenario (refit -> refit_all): original khớp trong sai số 1e-12; cả 8 scenario còn lại có hệ số khác. E21 reconstructed refit trùng original, nhưng E19 refit_all khác original. Không diễn giải duplicate weighting của E21 thành runtime E19. Nguồn E19 capacity_ensemble_contract.json + reduced_calibration.json; effective limit = min(capacity, pod_cpu_limit), khớp source notebook. Bảng exact E19 chỉ là công thức simulator, không phải measured capacity. LOO37bac E19 frontend 52.979164 và currency 48.109702, interaction 43.240241; E21 reconstruction khác. Tất cả 9 scenario E19 vẫn có interaction dương. Không đổi trọng số/loại scenario.
## Protocol gaps
- E21 analyze_factorial.py silently overwrites duplicate arm keys. Thử synthetic duplicate (2,2) throughput=100: interaction từ 1 thành 87 mà không báo lỗi. Cần fail closed duplicate, missing, invalid, nonfinite, authorization/quality and hash mismatch, explicit retry custody.
- Planned traces 0.5/1.0 có designed mean HTTP RPS NHPP 21/42, Pareto 10.1422/20.2845. Đây không phải actual offered operation rate hay modeled client-equivalent capacity. Không chứng minh bracket saturation. E19 native synthetic multipliers khác (NHPP .75, Pareto 2.464942). Không tự tăng tải; stage load qualification trong safe envelope và predeclare stop/expand criteria.
- 32 x 900s = 8h chưa warm-up/recovery ngoài arm. Ưu tiên staged paired blocks; không giảm evidence bằng cherry picking. Không dùng hai load levels là hai independent seeds.
- Open session arrivals != open HTTP requests; causal session progression, dropped scheduled arrivals, client lag and end-of-window censoring must be measured separately. References: Schroeder et al. NSDI 2006 https://www.usenix.org/legacy/event/nsdi06/tech/schroeder.html ; Qiu et al. FIRM OSDI 2020 https://www.usenix.org/conference/osdi20/presentation/qiu .
## Next task E22
Implement an executable offline-tested factorial campaign adapter, trace qualification, ingestion/analysis, simulator matched prediction comparison, explicit fail-closed authorization and rollback; prepare commands, no live execution without authorization. No more broad audit or PPO. E20 exact integration keep, no QoS refit. No old PPO checkpoint loading even for inference. Only fresh PPO for future training. Frozen GAT-GRU allowed. D1 TEST sealed. 

## E21 original executive decision (historical source, exact registry mismatch reconciled above)
# Quyết định E21

1. Capacity hiện tại: **NO_GO cho tuyên bố physical fidelity**; giữ baseline giả thuyết, không thay hệ số theo return.
2. Ensemble hiện tại: **NO_GO cho diễn giải phân bố capacity thực**. Có thể giữ chín nhãn như sensitivity; original/refit gần trùng, không phải chín mẫu độc lập. Không đổi sampling hoặc bỏ LOO37bac trong nhiệm vụ này.
3. Correction: **GO giữ E20 theo quyết định nghiên cứu được cung cấp; NO_GO promote correction vật lý mới hoặc QoS refit**. Chưa có exact E20 source để cung cấp bản tích hợp Kaggle đã xác minh; không thay bằng prototype E11.
4. Đo vật lý bổ sung: **GO về nhu cầu khoa học và thiết kế; NO_GO thực thi hiện tại**. Chưa có authorization, live capacity proof hoặc factorial orchestration được kiểm thử.
5. Fresh Predictive PPO: **NO_GO** trước khi giải quyết nhận dạng capacity/complementarity. Không cần thêm PPO để giải quyết blocker này.

Blocker nhỏ nhất là thiếu matched factorial starts/completions/resource response ở đủ mức tải để phân biệt dưới tải với plateau. Cần adapter campaign trên collectors hiện có, kiểm thử mock và phê duyệt riêng trước thu thập. Exact registry/source E19/E20 và Master R6 còn thiếu tại checkout; bằng chứng supervisor được chấp nhận với nhãn external, không yêu cầu checkpoint PPO.

## E21 original measurement protocol (planned, not executed)
# E21-P03 — Thiết kế nhận dạng vật lý, chưa thực thi

Mục tiêu là nhận dạng throughput plateau, tương tác F×C và bottleneck migration; không đánh giá reward PPO. Bốn cấu hình (1,1), (2,1), (1,2), (2,2) là HOLD ổn định sau khởi tạo. Các service khác giữ cùng replica vector đã chụp và khóa; vẫn giữ phạm vi điều khiển đủ 10 service. Redis giữ một replica. Không áp dụng budget 18 của simulator cho cluster thật khi chưa có capacity proof CPU/memory/placement.

`prepare_campaign.py` đã tạo 32 arm: 2 family × 2 seed × 2 load level × 4 cấu hình. Đây là mức khởi đầu có replication và load contrast, không phải chứng minh đủ power. Tám arm đơn thuần chỉ một trace/family và một mức tải không phân biệt plateau với underload, cũng không ước lượng biến thiên run. Hai seed hiện vẫn ít cho CI. Hai load multiplier 0.5/1.0 là mức đăng ký dự kiến, chưa có chứng minh an toàn hay đủ gây saturation. Chỉ mở rộng mức tải khi cả safety envelope và authorized manifest cho phép; không tăng tải tự động để tìm plateau.

Mỗi block dùng đúng arrival trace hash, seed, workload composition và duration 900s; thứ tự bốn cấu hình được random bằng seed 20261127. Các block cùng seed ở hai load level không độc lập. Chạy warm/stable tối thiểu 300s rồi phân tích [300,900); nếu readiness không ổn định đủ 60s hoặc còn pending/terminating thì arm không hợp lệ, không tự dời cửa sổ sau khi xem kết quả. CPU phải tách app/sidecar; ghi offered sessions, client HTTP starts/completions/error/timeout/censored, CPU/throttle, endpoint mix, request/limit, desired/ready/available/physical, Pod UID, node placement và observation clock bounds. Jaeger là mẫu spans, không thay thế start/completion counters.

Tiêu chí khóa trước đo: hash trace khớp 4/4 arm, initial state ngoài F/C giống nhau, không HPA/controller cạnh tranh, không còn process tải arm trước, không lost receipt, clock uncertainty ≤100ms; nếu vi phạm thì block không dùng cho causal contrast. Safety đề xuất: dừng khi HTTP errors >5% trên cửa sổ 30s có ≥100 request hoặc p95>5000ms hai cửa sổ liên tiếp; dừng ngay khi node NotReady, OOM/restart mới, telemetry stale>10s, workload heartbeat mất, hoặc physical occupancy vượt proof. Đây là ngưỡng đăng ký đề xuất, không lấy từ kết quả và chưa được quyền chạy.

Phân tích paired theo block: main effects F|C=1, F|C=2, C|F=1, C|F=2 và interaction y22−y21−y12+y11 cho completion throughput, p95, errors. Báo client starts/completions riêng: bằng nhau ở steady không chứng minh headroom. Gọi saturation candidate chỉ nếu tăng offered ≥20% nhưng completion tăng ≤5%, cùng backlog/inflight hoặc latency tăng và đủ demand; xác nhận qua seed lặp, không dựa CPU limit ngoại suy. Sai khác >10% của normalized per-replica throughput là tín hiệu chống giả thuyết tuyến tính, không tự động sửa simulator. Không bootstrap request như independent run; với 2 seed báo từng block/range, chưa công bố CI population. Thêm seed nếu interaction đổi dấu hoặc effect gần ngưỡng 10%; không bỏ Pareto khó.

Factorial static không nhận dạng startup/drain. Chỉ sau khi static chỉ ra bottleneck/interactions mới thêm matched temporal block: HOLD, F-UP, C-UP, F→C với 30s spacing, C→F với 30s spacing, cùng (1,1) ban đầu. Joint timing chỉ cần nếu câu hỏi là scheduling contention, không phải mở action space PPO. DOWN dùng baseline (2,2), đối chứng HOLD và từng DOWN; thu ACK/Ready/delete/termination/inflight riêng. Chưa phát sinh các arm bổ sung trong manifest để tránh tuyên bố quyền thực thi.

Rollback cần chụp baseline Deployment UID, resourceVersion, replicas và controller state trước arm. Khi abort: ngừng đúng process-group workload theo run receipt, xác nhận không còn phát tải, restore từng Deployment về baseline với precondition UID/resourceVersion, chờ physical/ready ổn định, ghi journal và kết quả. Nếu trạng thái process hoặc mutation không chắc chắn: đánh dấu STOP_UNCERTAIN/RESTORE_UNCERTAIN, khóa campaign, không tiếp tục arm sau. Không dùng lệnh kill/scale rộng. Snapshot có stale resourceVersion phải được reconcile, không ghi đè cấu hình ngoài campaign.

## Lệnh offline đã kiểm tra

```text
python prepare_campaign.py
python analyze_factorial.py --self-test
python analyze_factorial.py --input measured_block_summary.csv --out factorial_effects.json
```

`source/` chứa adapter và arrival generator đúng repo. Không có network/live call trong hai script. `E21-P02_dry_run.json` ghi 32 arm, 8 block, tổng 28.800s (8h) chưa kể initialization/recovery. Dry run tạo trace kế hoạch, không tạo traffic.

## Tương thích collector và blocker chính xác

Collector `research/d3/d3_prospective_collection.py` chỉ nhận P0/P1 pair INTERVENTION/MATCHED_HOLD cùng initial vector và live placement-service frontend/recommendationservice. `continuous_intervention.py` v5 chỉ đăng ký frontend four-arm MMPP. Không đưa factorial CSV mới vào một trong hai rồi gọi --execute: schema và semantics không tương thích. Tái sử dụng d3_locust_adapter, raw client logger và telemetry collector, nhưng cần adapter orchestration factorial có admission/rollback trên từng cấu hình; chưa triển khai và chưa test live runner.

Vì vậy campaign đã có executable registration/analysis/dry-run nhưng **chưa có executor live đã kiểm chứng**. Blocker nhỏ nhất cho triển khai là bổ sung adapter factorial vào orchestration hiện có, mock-test failure/restore, xác minh capacity proof/readiness và được người dùng cho phép. Không đưa lệnh live giả có vẻ chạy được. Lệnh preflight của collector hiện hữu chỉ được chạy sau authorization và xác minh đúng context/namespace; không chạy trong E21 này.

## Artifact registry — current hashes
- `results (29).zip` SHA256 `0f31c70265caad014d567f6b22b1a17ad2541079a490d033bf58b89e9a69fb64`
- `results (30).zip` SHA256 `24e79b24cd6d58c0c24fe2fd9db64b98460b4e991e9d71e99ecd41b9539ea484`
- `E21_PHYSICAL_IDENTIFICATION_EVIDENCE.zip` SHA256 `68aa76c3a8e271e426169c478f8a4130a5d4aa1077e81af81ed8ca251f22d64d`
- `E19_FRESH_INSTRUMENTED_SINGLE_SEED.ipynb` SHA256 `c303d26aee052813b79339fd6ab157416a21b72857cb565d003d371d339d6cf9`
- `E20_QUEUE_QUADRATURE_AUDIT.ipynb` SHA256 `41fb9aff9b766f3e9b6b8392c785760479e96d51ab6bdf42081581c0dd5596c5`
- `KLTN_MASTER_R6.md` SHA256 `f1960051fb4ec1ee5d5763fb388188e32150e13c9353a4d748f2b1e888975703`

---
# FULL R6 HISTORICAL RECORD (preserved)

# KLTN MASTER R6 — Consolidated research record
**2026-11-27 | Current stage 4/10 | E18 audited; E19 diagnostic prepared | update counter 0/5 after delivery**

## CURRENT STATE — overrides historical status statements below
- E18 completed, stability FAIL, `REVIEW_REQUIRED`; balanced reset verified, conditionally retain as sampling design, not a performance improvement claim.
- No next PPO training, no baselines, no multi-seed promotion, no sealed TEST, no cluster deployment until stage-4 decision.
- Frozen GAT-GRU v01, 225D predictive, Discrete(21), candidate Reduced V4.2 + capacity ensemble + native workloads. Physical fidelity remains limited.
- E19 is inference-only, with original five late checkpoints. First-action cross-swaps, fixed probe distribution change and stochastic diagnostics. No warm start or learned policy change. Preserve original gate.
- This file preserves R5 verbatim as historical base, then the entire supplied R6 handoff and research protocol. Historical status statements (including R5's next E17 action and R6's pending E18 audit) are superseded by this current-state section and the audit below. Historical claims are not independently reverified here.

## E18 direct audit (VERIFIED / DERIVED)
- Both submitted archives `(1)` and `(2)` have identical SHA256 `119d8b5ab27be075e3368317dc91d9bbb375a3e64efc5a753c3b231f7b566d21`; outer ZIP CRC passes. Five retained checkpoint hashes match checkpoint_inventory.csv. No evidence of independent replication.
- 4096 completed episodes, 245760 transitions. Actual inventory coarse reset sequence exactly equals balanced_reset_plan.csv. 2376 unique slots, 1720 twice and 656 once; families MMPP 1016, NHPP 1022, ON/OFF 1030, Pareto 1028; recorded 2041, minimum 2055. 120 rollout buffers, none missing family; largest share 0.53125. Coverage does not establish equal critical-state exposure.
- Five last means: -2.1720508632, -2.1241037984, -2.4292315065, -1.9969450176, -2.0074102183. Mean range 0.43228649 > tolerance 0.10620519; maximum case range 1.463182 > 0.25. Fixed probe adjacent agreements 0.9020833, 0.9895833, 0.89375, 0.925; non-HOLD union agreements 0.6115702, 0.9390244, 0.5853659, 0.7096774. Gate FAIL. 5/8 individual cases exceed 0.25 (MMPP recorded, NHPP recorded, ON/OFF recorded, both Pareto). Source: development_action_probabilities.csv, fixed_development_probe.npz.
- Known return -2.0074102, mean backlog 35.07537, terminal 5.23118, cost 2828.0625, reversals 8.0. Synthetic 64 episodes return -1.1760504, mean backlog 14.2771, terminal 15.5920, cost 2854.5586, reversals 8.515625. Robustness 144 episodes return -1.3275183, worst scenario mean -3.6704404, mean backlog 20.0256, terminal 2.87949, cost 2832.9375, reversals 8.173611. Source: comparison_episodes.csv, synthetic_development_episodes.csv, robustness_episodes.csv.
- Historical E13 robustness return -1.245539, worst -2.771398, mean backlog 16.8485, terminal 1.5884, cost 2842.41, reversals 8.5: E18 improves resource and reversals slightly but degrades QoS and robustness. Historical E13 not re-audited. No locked comparison.
- Queue conservation: max absolute residual between adjacent decisions 4.55e-13 (known), 6.82e-13 (synthetic). NHPP initial backlog 761.320716 in both modes confirmed directly by development_action_probabilities.csv; explains completions exceeding control-period arrivals. No evidence of accounting bug here. This is NOT physical validation.
- 32 adjacent closed-loop comparisons, 20 with first-action divergence. Pareto recorded 229376->237568: decision 6 HOLD->UP frontend, return delta +1.463182, QoS +2.056393, resource -0.559211, churn -0.034; then 237568->245760 same decision UP->HOLD, delta -1.098212. ON/OFF recorded 221184->229376 decision 3 DOWN recommendation->HOLD, delta -1.119711, resource -1.121711. MMPP recorded same transition/action, delta -0.947368 entirely resource. Association, not isolated action effect. Source: closed_loop_divergence.csv.
- Core source cell13 SHA256 matches E18 manifest `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`. No evidence of numerical instability sufficient to justify replacing PPO. Fidelity deficits are inherited and remain open, not newly diagnosed bugs.

## E19 pre-execution protocol (PLANNED)
Hypothesis: instability is partly amplified by discrete argmax boundaries and continuation dynamics, with two mechanisms (resource retention in underload; QoS amplification in burst). A first-action cross-swap from the same prefix isolates action effect conditional on unchanged continuation; both directions tested. Fixed-probe TV measures distribution shift independently of trajectory changes. Paired stochastic repeats distinguish distribution-level drift from deterministic argmax sensitivity, without substituting stochastic performance for the existing gate. Discounted finite-episode return is diagnostic only, not a full continuing-task value.
- 40 deterministic replays with exact action and numerical reward/backlog parity checks; 40 swap branches expected (20 divergent pairs x2); 320 stochastic episodes (5 checkpoints x8 cases x8 fixed repeat seeds), all known development cases, no inference on sealed data. Zero training steps. Same dynamics, calibration, inputs, policy weights, action space, reward and masks. No expert labels or action shaping.
- Gate: if reproduction fails, debug identity/runtime before interpreting. If first-action swaps explain most large deltas consistently, diagnose simulator sensitivity and action-value differences before selecting any intervention. If swaps explain little and distribution shifts substantially, investigate optimization/continuation and reset critical-state coverage. If stochastic means stable while deterministic unstable, document argmax sensitivity; do not silently change deployment/evaluation semantics. If neither, return INCONCLUSIVE and prioritize concrete source/physical evidence, not generic new features. No automatic train.
- E15-D1/D2 historical rejected feature expansions, E16-P0 no actionable physical correction; do not rerun those audits generically. E19 tests the actual E18 checkpoint divergences, not generic HOLD continuation or observation classifiers.
- SB3 2.9.2 documentation: https://stable-baselines3.readthedocs.io/en/v2.9.2/guide/rl_tips.html (distinguishes stochastic training and deterministic evaluation). Literature rationale, not evidence of E19 outcome.
- Notebook statically parsed and validated, no `.learn()` calls; integrated runtime not executed because D1 TRAIN package and frozen GAT-GRU binary are not mounted here. Kaggle CPU with those inputs and exact E18 ZIP needed.
- Notebook `E19_CLOSED_LOOP_DIAGNOSTIC.ipynb`, SHA256 `ab1a2cb18b210a09946a8b6bcbdc5056d725b9539720b8bc85158b3d65cde937`. E18 input notebook SHA256 `02d4e551e152cb360ad509ed858ec2cc54fa52eadca15277cf6ca8cd2a7aebd2`.
- R5 original SHA256 `00e8291f20c79f530af91d614a02cc720b91047a67e491c594ff03bd14453d49`; supplied R6 handoff SHA256 `324f6ce879f7f25c3e587f3adc56d32ff88647812de2bcd4ce527c6c6dfda908`.


---

# Historical R5 (verbatim)

# KLTN MASTER R5 — Predictive Microservices Autoscaling
**27/11/2026 (UTC+7), sau E16-B2; mốc 5/5 từ R4.**

## TRẠNG THÁI HIỆN HÀNH — ĐỌC TRƯỚC
- Đề tài: GAT–GRU dự báo sampled CPU/RPS, PPO điều khiển replica 10 services Online Boutique trên K3s/OpenStack, Redis cố định. RQ3: đóng góp forecast so với persistence và reactive cùng lịch sử; RQ4: native HPA thật chưa benchmark.
- Frozen GAT–GRU, D1 TRAIN-only, Reduced V4.2, 225D P/Persistence, 185D Reactive, Discrete(21), 30s decision, 90s cooldown, 180s warmup + 60 steps, budget18 incl Redis, reward .8/.2/.02; native training132 realizations, nine CPU coefficient scenarios; không chỉnh DL/env/reward/mask. E09 client flow, E15 action history không promote. E16-P0 NO_ACTIONABLE_CORRECTION.
- Workflow user: single-seed development → single-seed baseline → multi-seed scientific evaluation → cluster shadow, hiệu chỉnh và pilot có safety gate. Sau nhiều vòng không đạt plateau, đã thực hiện fixed-budget comparison research-only, không phải chứng nhận hội tụ. Tất cả 9 models báo cáo plateau FAIL, 8 xác minh trực tiếp hiện tại; E13 seed2028 kế thừa R3. Không chọn best checkpoint, không loại seed2027.
- E16-B1/B2: 6 fresh baseline models đã train; P E13/E14 3 seeds đã train theo lịch sử. 9/9 training completed, **8/9 latest binaries hiện có**; blocker E13 original ZIP seed2028 chưa nhận. Synthetic mean P/Persist/R=-1.193667/-1.259262/-1.795668, P penalty thấp hơn 5.21%/33.53%; ensemble robustness=-1.467625/-1.362030/-2.441918, P penalty cao hơn Persist 7.75%, thấp hơn R39.90%. Không claim vượt Persistence nhất quán, không significance từ 3 seeds và reused dev. Seed2026/27 training resets exact matched, seed2028 chỉ baseline pair verified; E13 cần đối chiếu.
- **Next: E17 locked synthetic evaluation inference-only**, no PPO training. `E17_LOCKED_SYNTHETIC_EVALUATION.ipynb` + `E16_EVAL_8_MODELS.zip` + E13 original ZIP đổi tên E13.zip, cùng hai input Kaggle cũ. Cần E13 artifact trước, fail closed nếu mismatch. 40 traces seed920001..920010/family, 2 modes ×9 scenarios ×9 policies=6480 PPO episodes; HOLD và MIN_LEGAL_DOWN 1440 refs, tổng7920/475200 decisions. Nominal primary; equal-weight ensemble secondary, not independent unseen dynamics. Lock counts/hashes before inference; verify known replay. No real SLO or HPA claim. Không dùng E17 để tuning hoặc đổi checkpoint.
- Hai nhánh: A nếu paired nominal benefit credible vs both and sensitivity tradeoffs acceptable, chuẩn bị report và read-only shadow parity (không active); B nếu weak/negative/mixed, báo cáo đúng kết quả, phân biệt forecast vs persistence; chỉ nghiên cứu tiếp với evidence độc lập và protocol mới. Cluster NO-GO active, sealed D1 TEST chưa mở. Cập nhật Master mỗi 5 lượt, R5 reset 0/5. Phần 17 bên dưới supersedes R4/R3 decisions cũ.

---
# HỒ SƠ R4 VÀ R3 — bảo toàn lịch sử

# KLTN MASTER R4 — Predictive Microservices Autoscaling
**26/11/2026, sau E15-D0 và thiết kế E15-D1-R1; mốc 5/5 sau R3.**

## TRẠNG THÁI HIỆN HÀNH — ưu tiên cao nhất

- R4 giữ nguyên toàn bộ hồ sơ R3 phía dưới để truy vết, và thêm phần 16 về E14, E15-D0, E15-D1-R1. Những quyết định cũ về chuyển thẳng sang fixed-budget multi-seed/baseline hoặc train 417D không còn hiện hành. Không xóa negative results.
- Đề tài: GAT–GRU dự báo CPU/RPS sampled, PPO điều khiển 10 services Online Boutique (Redis cố định), K3s/OpenStack. RQ: đóng góp của forecast cho điều khiển QoS/resource/churn; cuối cùng kiểm chứng native HPA trên cluster. Không đồng nhất simulated QoS proxy với real SLO.
- Giữ frozen GAT–GRU v01 (18×11×10 node, 18×15×3 edge, 6×11×2 output; +30/+60s), SHA256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`. D1 TRAIN-only. Sealed TEST chưa mở trong các runs được báo cáo.
- Environment Reduced V4.2: single fluid queue, Discrete(21), một service ±1/30s, cooldown90s, 180s warmup, 60 decisions, physical budget18 gồm Redis; pending/ready/physical và cooldown đã có trong obs; reward .8/.2/.02, không reversal/blocked penalty riêng. 225D = 65 operational +40 forecast +120 CPU/RPS history. Giữ 132 native arrival realizations và 9 coefficient scenarios của E13/E14 cho diagnostic; không nhận định distribution capacity thực tế.
- E13/E14: 0/3 operational plateau, giữ FAIL. E15-D0: 432 episodes/25920 decisions, 32/32 replay, static 13 pods trên Pareto nominal mean return -2.447465 tốt hơn E14 2026 (-2.720174) và 2027 (-3.446293); thắng 9/16,10/16, không phải optimal hoặc deployable policy. Prefix-HOLD 2026 giảm reversals nhưng mean return xấu đi ở cả bốn cut. Không ép HOLD/UP/DOWN hoặc hard-code service/target.
- Flow mới do user chỉ định: phát triển predictive PPO với **một seed cố định 2028** → khi quality đủ tốt, matched single-seed P/Persistence/Reactive comparison → khóa thiết kế rồi multi-seed và held-out evaluation cho luận văn → cluster shadow, hiệu chỉnh, active pilot có safety gate. Không chạy nhiều seed trong development, không cherry-pick. Không thay đổi gate plateau cũ hồi tố. Nếu single-seed không đạt, báo rõ, không tự chuyển phase.
- Task duy nhất hiện tại: **E15_D1_R1_SHORT_HISTORY_AUDIT.ipynb** CPU, 2 inputs cũ, không PPO training, output `E15_D1_R1_RESULTS.zip`. Thay thế E15-D1 417D-only chưa chạy. So sánh 225/236/245/247/267/417 và privileged276 diagnostic. Chỉ train E16 fresh seed2028 khi diagnostic có căn cứ. Hai nhánh kết quả tại §16.5. Chưa giao Codex thu thêm metrics, chưa thay đổi DL/dynamics/reward/action. Không active deployment.
- Mỗi notebook phải có giả thuyết gắn với lịch sử, bằng chứng, phạm vi, biến cố định, tiêu chí trước chạy, hai hướng tiếp theo; ưu tiên diagnostic rẻ thay vì train. Sau mỗi lượt trả lời có task cụ thể; xuất full .md mỗi 5 lượt nghiên cứu. R4 reset bộ đếm về 0/5.

---

# HỒ SƠ R3 — lịch sử bảo toàn nguyên văn

# HỒ SƠ NGHIÊN CỨU GỐC — PREDICTIVE MICROSERVICES AUTOSCALING

**Cập nhật R3:** 26/11/2026 (UTC+7), sau E13. Đây là bản hồ sơ tự chứa về trạng thái nghiên cứu, kết quả và quyết định; không phải chứng nhận production hoặc bản luận văn đã nghiệm thu.

## TRẠNG THÁI ƯU TIÊN HIỆN TẠI — đọc trước mọi phần lịch sử

- Đề tài: GAT–GRU dự báo sampled RPS/CPU, PPO điều khiển replica của 10 service Online Boutique; redis-cart cố định. K3s/OpenStack; NHPP, MMPP, ON/OFF, Pareto.
- Frozen GAT–GRU v01: input 18×11×10 và 18×15×3; output 6×11×2; PPO dùng +30/+60 giây; SHA256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`. Không retrain.
- Giữ Reduced V4.2 single fluid queue, pending/ready/terminating, physical cost/budget 18 gồm Redis, Discrete(21) HOLD/UP/DOWN cho một service mỗi decision 30s, cooldown 90s, episode 60 decisions với warmup 180s. Không joint 3^10; người dùng xác nhận hệ thống nhỏ, Codex chỉ có repo offline, không yêu cầu hạ tầng. Không thu thêm metrics ở bước hiện tại.
- Observation ứng viên 225D = 65 operational + 40 forecast + 120 CPU/RPS causal history. E09 227D không promote. Giữ native workload diversity (128 synthetic fit + bốn original arrival realizations).
- E13 (seed 2028): train 245760 bước trên chín CPU coefficient scenarios theo episode, cùng reward, dynamics, policy size và optimizer. Mean robustness return -1.245539 so với E08 -1.334279, worst configuration -2.771398 so với -3.272046; Pareto reversals 26.8611 so với 37.1111, exact period-six 0/36 so với 13/36. Nominal operational plateau FAIL: mean range .295740 > .121664; max-case 1.958923 > .25. Không tuyên bố hội tụ, không tuyên bố policy đã optimal.
- Quyết định: chấm dứt exploratory design/tuning. E14 chỉ xác nhận lại đúng E13 bằng fresh seeds 2026 và 2027, cùng 245760 steps/seed, lấy latest, không cherry-pick, không baseline trong notebook này. Nếu không đạt plateau thì giữ nguyên gate, báo rõ không hội tụ; xem xét thiết kế đánh giá fixed-budget research-only với đầy đủ seed thay vì tiếp tục tuning để ép PASS. Không active deployment.
- E11/E12 chứng minh độ nhạy của simulation với coefficients, không nhận dạng empirical saturation hoặc phân phối xác suất capacity thực tế. Chín parameter scenarios được dùng trong training E13; panel E12 đã xem, không phải final blind test. Sealed TEST chưa mở. Native HPA thật chưa benchmark.
- Phần 15 dưới đây chứa số liệu tự chứa E11–E14, **thay thế chỉ đạo cũ ở các phần 1, 9, 10, 13, 14.7 về joint action, bước tiếp theo và training status**. Các phần cũ được giữ để truy vết lịch sử, không phải chỉ thị hiện hành.
- Nhịp cập nhật: user yêu cầu mỗi 5 lần trao đổi nghiên cứu; R2 đã chốt E07–E10, R3 bắt kịp toàn bộ E11–E13 và kế hoạch E14. Bắt đầu lại bộ đếm từ 0 sau lần cập nhật này. Chỉ gửi prompt Codex khi cần evidence repo; không train local. Người dùng cần action cụ thể và phản hồi nhanh.

---

# PHẦN LỊCH SỬ R2 — giữ nguyên nội dung tại thời điểm sau E10


**Ngày chốt:** 26/11/2026 (UTC+7) — sau Entropy Annealing, trước khi có output Causal History 225D.  
**Mục đích:** sổ tay nghiên cứu sống, nhật ký quyết định, hồ sơ dữ liệu và negative results; phục vụ lập luận trong những phiên tiếp theo, không phải bản thảo luận văn đã nghiệm thu.  
**Phụ lục đồng hành:** `KLTN_RESEARCH_EVIDENCE_ARCHIVE_2026-11-26.md`. Phụ lục giữ các báo cáo lịch sử, source excerpts, các bảng learning curves, manifests và danh mục SHA256 để không mất chi tiết; không coi nội dung cũ là chỉ đạo hiện hành.

## 0. Quy ước đọc và giới hạn rà soát

- **[A]** Có artifact nguồn trong runtime hiện tại, đã đọc hoặc trích xuất trực tiếp (đường dẫn archive/member ghi ở từng phần; các phép tính bổ sung có trong phụ lục).
- **[H]** Hồ sơ lịch sử/báo cáo đã lưu hoặc nội dung hội thoại truy hồi được; không mặc định đã tái chạy raw experiment. Tên tệp có thể trùng giữa các phiên, phải nhận dạng bằng schema, đường dẫn thành viên và SHA256.
- **[G]** Giả thuyết/diễn giải nghiên cứu; không phải kết quả vật lý được đo.
- **[P]** Kế hoạch hoặc code đã chuẩn bị, chưa có output thực thi tương ứng.
- **[X]** Giới hạn, mâu thuẫn hoặc kết quả không đạt; giữ lại để tránh lặp lỗi.

Đã tra cứu lịch sử nhiều cuộc chat liên quan và mở lại báo cáo 12/11 (v1–v10 và v11.3), 13/11, 23/11, 25/11 (hai bản và bản sau Persistence); các handoff M7/GD066–075, THESIS_FINAL_RESEARCH_HANDOFF, V42 và các ZIP kết quả PPO hiện có; notebook DL và notebook 225D. Không có quyền duyệt từng tin nhắn nguyên văn của mọi cuộc chat cũ hay filesystem repository trên máy người dùng. Vì vậy không cam kết đã khôi phục 100% nội dung từng tin nhắn hoặc từng patch đã mất. Phụ lục lưu nguyên văn các báo cáo lịch sử truy xuất được (bản DOCX là text đã trích, có thể mất bố cục/hình), không xóa nhận định cũ khi nó mâu thuẫn với hiện tại. Báo cáo này không mở sealed D1 TEST, không chạy neural/PPO training, không thay đổi cluster, không tự sinh dữ liệu thiếu. Các báo cáo lịch sử có thể nhắc TEST D0 đã dùng; đó không phải TEST D1. Tài liệu tham khảo ngoài được lưu như nguồn định hướng lịch sử, chưa phải literature review mới.

## Mục lục sử dụng

1. Trạng thái hiện hành và quyết định đã chốt.
2. Câu hỏi nghiên cứu, kiến trúc, hạ tầng.
3. Metrics và toàn bộ campaign D0–D3/P0–P3.
4. Deep Learning, các ablations, transfer, checkpoint.
5. Lịch sử Digital Twin và Environment v1–v11.10, GD066–075, Reduced.
6. Đặc tả chính xác Reduced V4.2, observation/action/reward/fidelity.
7. PPO lịch sử và các phép so sánh 32k, synthetic.
8. Nhật ký tối ưu PPO đến Entropy Annealing.
9. Notebook 225D và điều kiện nghiệm thu tiếp theo.
10. Baselines, generalization và Kubernetes.
11. Sổ lỗi, negative results, mâu thuẫn và cách tránh lặp.
12. Bảng kiểm toán trực tiếp artifacts, learning curves, hashes.
13. Chốt bàn giao.

## 1. TRẠNG THÁI HIỆN HÀNH — đọc phần này trước mọi báo cáo cũ

| Hạng mục | Quyết định hiện hành |
|---|---|
| Mục tiêu | Đánh giá đóng góp dự báo GAT–GRU đối với autoscaling multi-microservice bằng PPO, cuối cùng kiểm chứng trên K3s với HPA |
| Hệ thật | Online Boutique, OpenStack/K3s, 11 service nodes, 10 stateless deployments điều khiển được, redis-cart cố định một replica |
| DL | Frozen edge-aware GAT–GRU 10 node + 3 edge features, `final_gatgru_finetuned.pt` |
| Environment | Reduced V4.2 Mixed Initial; GO có điều kiện cho simulation research, không phải validated causal Digital Twin |
| Observation đã có kết quả | Predictive 105D, reactive 65D, persistence 105D |
| Candidate hiện tại | Predictive 225D = 105D + 120D causal CPU/RPS history; chưa có kết quả huấn luyện |
| Action hiện tại | Discrete(21), HOLD hoặc ±1 một trong 10 services mỗi 30s; không giới hạn xuống hai service |
| Joint action | 3^10 = 59049 tổ hợp trước constraints; đã khảo sát counterfactual, chưa promote; nếu đổi phải xét toàn bộ 10 services |
| Training | MaskablePPO, fresh từ timestep 0 trên Kaggle CPU, no PPO checkpoint input, no baseline trong giai đoạn development |
| Best established protocol | Large Rollout 2048 + LR Annealing; seed 2026 đạt plateau 245760, seed 2027/2028 không đạt |
| Entropy Annealing | Không promote (seed 2028 max case range xấu hơn) |
| Next experiment | `GATGRU10X3_PPO_V42_CAUSAL_HISTORY_SINGLE_SEED.ipynb`, seed 2028, 245760 steps, entropy cố định .005 |
| Baselines | Đã có preliminary 32768-step comparison và 40 synthetic traces; chưa có final comparison theo protocol mới |
| Live deployment | NO-GO active; shadow adapter đã chuẩn bị một phần, live parity chưa đạt |

**Trình tự bắt buộc do tác giả xác định:** đủ thông tin và chất lượng Environment → huấn luyện Predictive PPO ổn định, xác nhận nhiều seed và quality → mới train/chạy baseline công bằng → chỉ sau khi đánh giá ổn mới triển khai cluster. Không tự chuyển sang baseline khi chỉ một seed đạt plateau. Không làm reward/mask nhằm ép một hành vi để biểu đồ đẹp. Không retrain DL theo mỗi lần RL thất bại. Không thu lại toàn bộ metrics khi chưa chứng minh evidence gap cụ thể.

**Các kết luận không được nâng cấp quá mức:** operational plateau ≠ convergence tối ưu, software PASS ≠ fidelity, support ≠ causal identification, simulated return ≠ real SLO, forecast accuracy ≠ forecast đóng góp vào control, action capability 10 services ≠ bottleneck localization 10 services.

## 2. Câu hỏi nghiên cứu, giả thuyết và hệ thống

RQ1: dự báo CPU/RPS bằng graph-temporal model có giá trị gì so với persistence/LSTM/GRU? RQ2: dynamics và observation của môi trường có đủ support cho policy optimization trong miền nghiên cứu không? RQ3: predictive PPO có cải thiện QoS/cost/churn so với matched reactive và persistence PPO không? RQ4 (bước triển khai): trên hệ thống thật có vượt native HPA hay không? Các báo cáo trước gom RQ3/RQ4 thành policy validity; đây là cách tách để quản lý evidence, không phải thay đổi mục tiêu. GAT–GRU là predictor, không trực tiếp tính replica; PPO là controller; simulator là công cụ huấn luyện. HPA dùng metrics observed; delay startup làm thông tin tương lai có khả năng hữu ích nhưng cần kiểm chứng. Không coi GAT attention là bằng chứng bottleneck causal.

```mermaid
flowchart TD
 L[Locust: NHPP, MMPP, ON/OFF, Pareto] --> K[Online Boutique trên K3s]
 K --> T[Prometheus / Jaeger / K8s API / Client logs]
 T --> D0[D0 forecasting]
 T --> D1[D1/D2/Pilot/D3: dynamics evidence]
 D0 --> F[Edge-aware GAT-GRU frozen, D1 adaptation]
 D1 --> S[Reduced V4.2 candidate: dynamics + sensors]
 S --> H[Causal 18-bin history]
 H --> F
 H --> O[Operational 65D + candidate history 120D]
 F --> O
 O --> P[MaskablePPO]
 P --> S
 P -. only after validation .-> C[Live controller + safety]
 C -.-> K
```

### 2.1. Hạ tầng và đường dẫn lịch sử

- OpenStack Terraform, môi trường `environments/dev`, modules compute/networking/keypair/floating_ip; provider `~>3.0`, từng lỗi cache validate 3.4.0, đã xử lý. Keypair ed25519 `kltn-autoscaling`. Boot Ubuntu 22.04 volume, `delete_on_termination=true`. Lịch sử node-app gp.large-4c/120GB, loadgen gp.small-1c/30GB, observability gp.small-1c/50GB; không coi sizing cũ là kiểm chứng current capacity. Private network `k8s-cluster-net`, 10.42.0.0/24 theo thiết kế. Public_Net không cho tạo port trực tiếp (403); dùng `openstack_networking_floatingip_v2` + `openstack_networking_floatingip_associate_v2`, không dùng compute association không được hỗ trợ. Router interface nối private network; có thử AKS/ingress trước khi chốt OpenStack. [H]
- 3 cluster nodes: `node-app` control-plane (taint/label), `node-app-worker-1`, `node-app-worker-2`; hai VM riêng `node-loadgen` (Locust), `node-observability` (Prometheus :9090, Grafana :3000, Jaeger UI :16686/collector :9411). ServiceLB HTTP/80; cAdvisor :10250, Istio/Envoy trace. Không vẽ observability/loadgen nằm trong 3-node cluster.
- Repo trên máy tác giả `/mnt/d/School/HK7/thesis-gnn-rl-autoscaling/terraform-openstack`; trên node-app `~/thesis-controller`; `load-testing/run-profiling.py`, `arrival_models.py`, `scenarios/{nhpp,mmpp,onoff,pareto}.py`. VPN để vào subnet VM; SSH timeout từng chặn live preflight. Không lấy kubeconfig mặc định của một dự án AKS khác làm cluster thesis. Không ghi private key, token, state hay credentials vào handoff.
- `tmux twin-smoke-v2`, SSH ControlMaster/ControlPersist=60, `remote_clock_error_bound(ssh,samples=5)`; đã kiểm tra grep và `py_compile` lịch sử. Đây là reliability của runner, không phải chất lượng mô hình.

### 2.2. Application và graph

Canonical service order (11 nodes): frontend, adservice, cartservice, checkoutservice, currencyservice, emailservice, paymentservice, productcatalogservice, recommendationservice, redis-cart, shippingservice. Redis index 9, không điều khiển. Thứ tự 10 controlled là canonical bỏ Redis; không suy diễn từ thứ tự alphabet/ảnh minh họa. 15 directed edges theo graph metadata thật (phụ lục chép JSON gốc). Service-level graph của predictor khác request-stage workflow, không đồng nhất edge count với mọi RPC phát sinh. Legacy 5 services (frontend/cart/currency/productcatalog/recommendation) là phạm vi cũ, không phải scope hiện hành.

## 3. Sổ dữ liệu thực nghiệm — metrics, split và provenance

### 3.1. Measurement contract

Prometheus/cAdvisor CPU usage cores từ trailing 40s, memory working set, network counter rates; K8s API desired/available và lifecycle; Jaeger sampled server/edge spans, p50/p95; Locust arrival plan, client HTTP start/end, error; manifest workload, seed, origin, configuration, scale event receipts. Các đại lượng khác population: arrival events ≠ HTTP operations ≠ sampled spans ≠ internal RPC ≠ simulator client-equivalent work. `rps_in` của predictor là sampled rate, không phải true offered demand. `available` ≠ desired ≠ Ready ≠ physical. Mean các bin p95 không bằng p95 gộp toàn episode. Sampled server p95 không bằng client p95. In-flight HTTP outstanding không phải fluid backlog. CPU requests/limits không phải actual CPU usage. Không dùng static dependency graph suy dynamic trace attribution. Không nhân tỷ lệ sampling tùy ý. Missing ≠ observed zero; zero fill Redis chỉ là convention legacy, không chứng minh Redis không có traffic.

Clock: arrival timestamp elapsed từ `meta.start`; node timestamps epoch, representative run node samples sớm hơn origin 7s; align đúng origin, continuous 10s ticks, right-aligned complete bins, trailing windows; lịch sử preprocessing warmup drop 6 bins, PPO warmup 18 bins khác mục đích. Không shift timestamp chỉ vì lag correlation cải thiện. Tách action anchor, API request, ACK, Ready condition, first sampled Available. Censoring/clock error cần ghi rõ. Không coi snapshot midpoint exact timestamp. Thu thập cross-VM clock bound và receipts. Không dùng same-bin completion hoặc oracle Ready làm evidence autonomous forecast nếu thực tế đã inject ground truth.

### 3.2. Workload models

NHPP: non-homogeneous Poisson (intensity theo thời gian). MMPP: Markov-modulated Poisson (state intensities, transitions). ON/OFF: nguồn active/idle, aggregate arrivals; `on_sources_mean` từng là biến đổi của designed RPS/1.875 trong D1, không phải independent feature. Pareto: heavy-tailed workload, bursts. Dùng generator và configuration exact trong repo, seed/version/order khi serialize; không tự gán workload dạng hình sin/Pareto tail mới nếu không kiểm tra protocol. Arrival realization của same workload seed có thể trùng giữa executions; run-level split chưa bảo đảm independent trace. D1 TRAIN historical seed 7600, mỗi family có một multiplier (confounding). Synthetic workload bank là mới trong generator domain, không phải real-cluster measurement.

### 3.3. Campaign registry

| ID | Số execution | Phạm vi / mục đích | Status |
|---|---:|---|---|
| D0 | 32 = 8 mỗi family | HPA-on, 1800s/run, 10s bins; forecasting | đã thu |
| D1 collection_v6_2 | 30 = 11 TRAIN + 8 VALID + 8 TEST + 3 CONTROL | HPA-off, intervention schedules | đã thu; TEST sealed |
| D2 | 6 MMPP | frontend/currencyservice; AAA/ABA/BAB | diagnostic, đã thu |
| Continuous pilot v5 | 4 arms | HOLD1/UP/HOLD2/DOWN | đã thu |
| P2 v3 | không có paired runs hoàn tất trong audit 18/11 | counterbalanced frontend | chuẩn bị, không đếm |
| D3 B7_11001 | 2 | recommendationservice 1→2 vs matched HOLD | hoàn thành structural |
| Frontend preregistered | 0/8 executed | 2 NHPP seeds, UP/HOLD1, DOWN/HOLD2 | dry run, SSH blocker |
| Smoke | 12 trong inventory lịch sử | engineering/action/lifecycle | không cộng vào independent causal trials |

D0 split `splits.json`, seed 42: TRAIN 24, VALID 4, TEST 4, 6/1/1 per family; history=18 horizon=6 ghi 3661/609/611 windows. Dataset đầu tiên từng dùng 1000 timestamps, 10 nodes ×6, edge tensor 10×10×3 và 995 windows (T=5); replicas target chuẩn hóa mean 2.9838/std 1.4087, loss ~1.76 sau 5 epochs. Đây là giai đoạn tiền D0/final contract [H], không gộp số window hoặc so sánh loss với D0 Huber model. D0 TEST đã xem trong lịch sử, provenance checkpoint seed4 cần kiểm toán overlap theo run IDs, không tái gọi blind holdout. D0 HPA-on không phải randomized action dataset.

D1 chính thức lấy `safe_envelope_v6_2`/`campaign_order.json`, không dùng README cũ 36/39 runs, 20/8/8. TRAIN family counts NHPP3/MMPP2/ONOFF3/Pareto3. TRAIN 1→2→3→1: 22 UP+1, 11 reset DOWN−2, 0 isolated DOWN−1, 0 explicit standalone HOLD interventions, 0 joint scheduled commands; GD073 ghi 297 HOLD service-components, không mâu thuẫn vì là population component-level. VALID/TEST có joint schedules. 178 historical D1 scaling commands (33 TRAIN/136 VALID/9 CONTROL), 198 reconstructed transitions khi gộp diagnostics/smoke; 106 planned events ở profiling plan không phải realized actions; không cộng nhầm. P1 tick records 2320 khác fixed-step 2310 rows và raw tensor 211 bins/run do boundary, không chọn một số làm canonical cho mọi extractor. [H]

### 3.4. P0/P1/P2/P3 — lỗi đo và xử lý

| Mốc | Bằng chứng, nguyên nhân, quyết định |
|---|---|
| P0 | Audit `profiling-plan(1).json` v6.2, D0 HPA-on vs D1/D2 HPA-off, `calibration(1).py` import `inspectx` thay vì `inspect`; sửa bản sao tạm 56/56 tests PASS, không sửa frozen historical source. |
| P1 | `build_action_evidence_offline.py`, `p1_action_evidence.zip`: 11/11 TRAIN, 33 scaling records, 2320 ticks, 12 D2 events; no VALID/TEST read. 33/33 đạt sampled READY target nhưng interval-censored. Designed/actual started RPS: MMPP 15.27/15.50, NHPP 34.24/34.27, ON/OFF 34.07/34.24, Pareto 50.00/49.95. Không có mismatch trung bình lớn giải thích ONOFF. |
| P2A | Pandas Spearman thiếu SciPy → rank rồi Pearson; log WSL 11 TRAIN, 2320 ticks; lag correlations ON/OFF RPS vs p95 0/10/20/30/60s = .294/.115/−.010/.028/.038; không có căn cứ thêm lag tùy ý. |
| P2B.2 | ON/OFF HGB/ExtraTrees và action-aware features không ổn định; 3 LOORO baseline→candidate MAE 256.2→406.8, 201.3→196.7, 241.5→236.4 ms; loại, giữ MDN fallback. |
| P2B.1 | v11.9.1 structural fix: initial Ready theo raw TRAIN, Redis loại khỏi 17 app-pod budget, unit 5/5 và TRAIN 11/11, timing warnings 0; chưa có end-to-end Kaggle mới. |
| P3A | 60 cells scenario×5 service×delta: 11 D1 exact, 4 D2-only, 45 thiếu; đề xuất Discrete(11), chưa có log WSL xác nhận. Các audit 22/80 khác denominator. Không xem là 45 actions bất hợp pháp trên K8s. |

P1 outputs: `action_event_panel.csv`, `rps_measurement_contract.csv`, `action_support_matrix.csv`, `tick_panel_train.csv`, `pilot_action_evidence.csv`, `data_integrity_report.json`. D2 12 marks: 4 UP+1, 4 DOWN−1, 4 HOLD/no-op; 8 thực sự đổi replicas. `traffic_draining_verified=False` cả 12, không suy drain từ Ready giảm.

### 3.5. Continuous pilot v5

4/4 arms, 2368 sessions, 13712 client operations, 743 inventory observations. Scale-up Ready ~19.11s, DOWN 6/95 errors trong 10s thực, một request ~67.259s. [H] Đây là warning quan trọng cho drain/error, không suy mọi scale-down gây lỗi. Runner v5 sửa metadata `repeat`, 37 regression + 12 health/driver tests theo báo cáo; registration SHA bắt đầu `de91174b`. Fixed order, chưa randomized counterbalanced; không chạy lặp MMPP×0.5 chỉ để tìm gate. P2 planned campaign không tính completed. Cần action matching thay vì fit từ mọi telemetry tự nhiên.

### 3.6. D3 B7_11001 (24/11)

[A/H] `attempt_20261124T034209Z_1271373.zip`, `B7_11001_EVIDENCE_20261124.tar.gz`, audit và pair summary trong THESIS_FINAL_RESEARCH_HANDOFF. Two completed runs `D3-B7_11001-INTERVENTION-0119f58b0435`, `D3-B7_11001-MATCHED_HOLD-993f769e2117`, Pareto seed11001, 600s/arm, 1800 registered arrival events/arm, 11964 client rows mỗi arm, telemetry 238/243, anchor 240s, lateness .000452/.001658s <2s. UP recommendationservice 1→2 rồi restore 2→1, HOLD no scale calls. START/FINAL receipts, baseline restored, structural complete. Attempt trước lateness 2.163s ngoài tolerance không tính. Runner fixes: checkout URL double slash gây POST→GET redirect; nested SSH stdin/ControlPersist; exact resource request semantics init/native sidecar/overhead; taint control-plane; evidence paths; tách action scheduler khỏi telemetry blocking. Đây là lỗi collection, không phải predictor.

| Lifecycle | t giây |
|---|---:|
| Scheduled anchor | 240.000 |
| API request | 243.434 |
| API ACK | 243.758 |
| Pod Ready | 309.189 |
| First sampled Available | 312.953 |

Anchor→Ready 69.189s; ACK→Ready 65.431s. gRPC readiness probe initialDelaySeconds=60, periodSeconds=5, minReadySeconds=0; existing Pod start→Ready ~61s. Old v6 diagnostic predicted t265, sớm 44.189s. Startup floor60 candidate, không lấy anchor69.189 gán mọi services. Cần tách queue/bind/image/container/probe/reconciliation. D1 sampled intervals không comparable với exact ACK.

| Client cohort request-start | UP p95 ms | HOLD p95 ms | UP−HOLD | Completed UP/HOLD |
|---|---:|---:|---:|---|
| [0,240) | 232.419 | 228.243 | +4.176 | 4711/4711 |
| [240,300) | 234.888 | 237.113 | −2.226 | 1134/1135 |
| [300,600) | 253.413 | 251.401 | +2.013 | 6034/6033 |

Completed uncensored cohorts; không có lỗi/censoring trong bảng, không đồng nghĩa full logs; window sau 300 vẫn có đoạn trước Ready. Một pair không định lượng between-run uncertainty; không chứng minh UP vô ích trong mọi trạng thái. Giữ D3 ngoài calibration, nếu fit lại phải đổi status holdout. Đọc riêng `D3_ACTION_RESPONSE_ANALYSIS.json` và raw receipts trong archive, không dùng kết quả v6 thay cho V4.2.

### 3.7. Frontend targeted campaign đã chuẩn bị, không chạy

2 NHPP seeds 426001/426002, multiplier .75 từ D1 TRAIN `1dd565e9b789d6b6cb22`, 8 arms UP1→2/HOLD1/DOWN2→1/HOLD2; 600s, anchor240 tolerance2s, counterbalanced. Fixed windows [120,240),[240,300),[300,600), event-aligned supplemental. Pre-period noise max absolute pair diff qua 4×30s; cần effect vượt noise, consistent same error across both seeds + decision impact mới sửa. Predicted steady effects seed426001 throughput0 latency0 CPU±.043808; seed426002 throughput±.529348725 client-equivalent/s CPU±.04847 latency∓1.79208ms. Transition UP CPU .0318678 trước Ready do physical allocation model. Hiệu ứng rất nhỏ nên có nguy cơ inconclusive. Safety: error>0.30/p95>10s với100 req, scheduling p99>1s/20 samples, loadgen free<256MiB, dropped>0, sampler gap>5s; preflight và rollback chưa xác nhận. SSH timeout, wrong default AKS context; 8 dry-run hashes matched, không mutation. Đưa ra khỏi critical path; nếu later evidence cần thì xin approval riêng. [H/A: THESIS_FINAL_ENV_EVIDENCE_HANDOFF/frontend_preregistered]

### 3.8. Data custody

D1 TRAIN-only v5/v6 archive cùng 188 raw data files trong lần đối chiếu trước (233/235 members identical, khác manifest và unused simulator module), không suy 2 phiên bản package byte-identical. v6 ZIP SHA `2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b`, manifest SHA `bfb951f3ecd210becee38bac615ee4c35cf77c1645e08cd89ba7a7992955489a`. V4.2 uses 7 fit+4 dev runs, tất cả 4 dev arrival hashes có trong fit; final DL đã fit toàn bộ 11 TRAIN. 8 D1 VALID từng dùng adaptive development, không blind final. D1 TEST không mở trong các lần development được báo cáo. Split version mới nếu promote diagnostics; không gộp hồi tố vào TRAIN rồi gọi old validation independent.

## 4. DEEP LEARNING — lịch sử, implementation và bằng chứng

### 4.1. Từ dự báo replicas đến CPU/RPS

Giai đoạn self-healing/replica regression trước đây khác bài toán autoscaling cuối. Direct replica labels chứa policy decisions cũ, không phải optimum dưới QoS/cost mới. Chuyển DL dự báo metrics, RL quyết định. Node-only RNN/GRU/LSTM/persistence, graph GAT, edge-aware GAT, time series GRU. `preprocess_gatgru.ipynb`, `feature_selection_gatgru.ipynb`, `analyze_feature_contract_v01.ipynb`, `train_gatgru.ipynb` và ablation notebooks là artifacts canonical theo content, không theo suffix `(1)/(2)`.

| Giai đoạn | Thay đổi | Lý do / giới hạn |
|---|---|---|
| Preprocess | run-level splits, causal windows, scaler fit TRAIN, target CPU/RPS | không split ngẫu nhiên overlapping windows |
| V01 node ablation | group, leave-one-out từ 13 features; 5-seed confirm | chọn 10 features, không đồng nhất correlation và causality |
| V02 graph ablation | node-only GRU, static/real/shuffled graph controls | graph contribution cần controls, shuffled từng ngang/vượt real |
| V03 edge ablation | 2^3=8 subsets, no-edge/all-edge anchors, candidate confirmation | không mặc định thêm edge tăng accuracy |
| V04 edge controls | real/zero/TRAIN mean/edge-ID shuffle/causal lag60 | test dynamic edge information |
| V05 selected | Optuna 24 trials, 5 seeds final; selected feature contract | không đồng nhất notebook v05 với contract v01 |
| D0→D1 transfer | D0 HPA-on khác D1 interventions, domain shift | +30 RPS MAE GAT~2.197 vs persistence~1.149 ở transfer audit [H] |
| D1 fine-tune | D0 scaler frozen, Huber training on D1 TRAIN | final checkpoint v01, không mở TEST |
| Two-head 3-feature | static graph, exogenous demand+CPU | nhánh mới, không phải drop channels của frozen 10+3 |
| GD072–074 v02 | observer-oriented feature contract, masks | chưa promote/retrain chính thức do parity thiếu |
| GD075 revised | khôi phục v01 bridge, 105D | giữ checkpoint chính; scientific gate NO-GO, engineering smoke sau đó PASS |

Horizon dài/smoothing/lag diagnostics từng được khảo sát; không đủ bằng chứng promote. Chi tiết notebook markdown, hyperparameter khai báo, historical metrics đầy đủ ở phụ lục. Không khẳng định đã chạy tất cả ablation candidates nếu chỉ thấy code.

### 4.2. Frozen contract

Node `[B,18,11,10]`: `rps_in`, `rps_in_delta`, `rps_per_replica`, `latency_p50_ms`, `latency_p95_ms`, `cpu_cores`, `mem_mib`, `net_rx_kBps`, `net_tx_kBps`, `replicas`. Edge `[B,18,15,3]`: `call_rate`, `call_ratio`, `edge_latency_p95_ms`. 18×10s causal history; output `[B,6,11,2]` RPS/CPU at +10/20/30/40/50/60s. PPO +30/+60, 10 scalable service ×2×2=40 features, per-service CPU30/RPS30/CPU60/RPS60 theo contract. Input includes action-dependent CPU/replicas/latency, nên không precompute một forecast cố định chỉ theo arrival trace cho mọi policy. Có thể batch inference trên actual states, không bắt buộc GPU. Attention node-source/destination + edge attributes, message aggregation, per-node temporal GRU, two-target output; xác định exact forward theo `forecast_torch.py`, không dựa tên layer. Công thức tổng quát: `e_ij=fθ(h_i,h_j,z_ij)`, `α_ij=softmax_j(e_ij)`, `h'_i=σ(sum_j α_ij W h_j)`, `s_t=GRU(h'_t,s_{t-1})`. Không diễn giải attention weights như causal effect. PPO không nhận attention/graph embeddings trực tiếp.

Frozen `final_gatgru_finetuned.pt`, SHA256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`. D0 legacy frozen seed4 `gatgru_selected_model_seed_4.pt` SHA prefix `b2265b2a` khác artifact. D1 model fit 2002 windows/14 epochs, Huber scaled targets delta1, initial LR 5.35e-5, weight decay 1.88547e-6, batch32, gradient clip1, dev max15/patience4, final seed2026; five inner fold epochs [15,14,13,15,14] median14, D0 scalers frozen, train loss .027303→.014484. Đây là train loss, không held-out accuracy. Source `final_fit_report.json`, `run_config.json` trong handoff; full metadata appendix. Do not change frozen DL while diagnosing PPO.

### 4.3. Forecast evidence, không cherry-pick

D0 historical VALID matched18: Persistence RPS1.3166 CPU .02227; LSTM .9955/.01391; GAT–GRU 1.0101/.01368. Five-seed `variant_summary.csv` có LSTM24 RPS .97867 CPU .013872 primary .11223; LSTM18 .99611/.013917/.11356; GAT24 1.00413/.013667/.11372; GAT18 1.00932/.013671/.11394. Selected D0 TEST CPU MAE .012718±.000153, RMSE .036282±.000621; RPS MAE .987760±.012423, RMSE 2.974199±.029794. Các population/selection khác nhau; không trộn. GAT không thắng mọi LSTM metric. D1 transfer khác D0. Two-head targets khác sampled RPS, không so raw MAE ngang. Model 89D=65+2*(1+11)=24 extra, 3 node features input18×11×3 và global demand +11 CPU heads. Nhánh trained 23/11 có evidence, không promote vì thay semantic target/graph và không đủ căn cứ thay original. Feature contract v02 tensors có missing bins, parity scientific gate fail; notebook retrain chuẩn bị không được xem là model đã huấn luyện. [H/A]

## 5. ENVIRONMENT — toàn bộ các thế hệ và bài học không được quên

### 5.1. Grey-box v1–v11.10

| Version | Thay đổi / lỗi / kết quả |
|---|---|
| tiền v1 | Notebook paths/runtime/single-seed, bỏ padding 228D → 106D (40 current+20 future+45 graph+1 reward-filter), fail-closed gate; self-healing action set khác autoscaling |
| v1 | GraphLoadModel, ReplicaLifecycle, InfrastructureDynamics, SurrogateObservationModel; queue/capacity/latency MDN, chưa đủ startup evidence |
| v2 | continuous 10s ticks/clock/empty ticks, ~12/15 gates; measurement fix không tự chữa dynamics |
| v3 | Lite package thiếu `capacity_events.jsonl`; recover TRAIN parser; startup medians frontend18.614(8), cart29.334(2), currency15.088(8), productcatalog9.429(2), recommendation73.135(2) s; 13/15; small n |
| v4 | `mu_rps_per_replica` lấy latency onset làm hard cap gây backlog giả; tách empirical q99 throughput support, train fanout/mass balance; không gọi q99 saturation |
| v5 | Align `rho`/overflow features TRAIN vs twin; oracle replay; feature parity PASS chưa sửa p95 |
| v6 (Grey-box) | finite-sample Oracle p95 theo sampled span count; population MAE301.45→248.78ms, coverage90 ~52%; khác RequestQueue v6 sau này |
| v7 | TRAIN-inner MDN, direct Window-P95 surrogate; không tune VAL; conditional SLO fail |
| v8 | Đồng nhất RPS semantics, continuous EMA, OOF diagnostics; ON/OFF215ms và conditional rollout skill từng PASS, SLO vẫn fail |
| v9 | TRAIN-only residual calibration, frontend acceptance, pressure feature/action fingerprint; không randomized intervention |
| v10 | Scenario routing, identity READY vector, action sensitivity vs causal evidence, 14/17; ON/OFF248.26>median241.78 |
| v11–11.3 | grouped diagnostics, design confounding, strict masks, reachability/LOF; 5 services MultiDiscrete([3]*5), 243 combos, 17 app pods excluding Redis; seed42 target300k, chưa train ở mốc đó |
| v11.7–11.8 | oracle conditional vs autonomous, bỏ privileged queue features → 101D; không chứng minh sufficient Markov |
| v11.9 | HGB/ExtraTrees ON/OFF TRAIN-inner rejected; 14/17; xem gate reconciliation dưới |
| v11.9.1 | P2B initial READY from TRAIN, Redis excluded; 5/5 offline structural tests, chưa E2E run |
| v11.10 | historical corrective branch; không có đầy đủ raw outputs từng patch; không tự gán gate score |

[H] Historical v10 scenario MAE (baseline/v3/v4/v7/v8/v9/v10): MMPP 352.42/237.54/125.37/79.26/61.86/79.26/63; NHPP 369.65/364.67/289.49/257.11/197.64/257.11/257.11; ONOFF 241.78/376.39/278.60/248.26/215/248.26/248.26; Pareto 485.16/382.92/369.77/339.88/364.06/339.88/330.70. v10 SLO-rate errors .0726/.2731/.3786/.0595. v11.9 historical 63/198.19/248.26/330.70, SLO .0726/.1604/.3786/.0595. ONOFF run `30e6810df142dd5efc2a` MAE323.58 vs254.37, observed SLO .4714 predicted1, bias+250.16ms; run `036158ee7a06d7842c86` MAE172.94 vs229.18, bias−21.67ms. A single offset can help one and harm other. No gate shopping on VAL. Conditional oracle READY injection ≠ autonomous.

**Gate discrepancy:** v10/13-Nov report names failures conditional_rollout_skill, conditional_rollout_slo_calibration, randomized_intervention_evidence. Later historical 14/17 note names startup_support false plus two conditional failures; gate schema/denominator changed, user pasted 15 named gates including startup false; do not claim same failure list across runs. Need exact `digital_twin_gates.csv` for each old version; `results(8).zip` today is Reduced V4, not historical `results (8).zip/digital_twin_rl/`. Preserve both in appendix. Old 14/17 not evidence 82% physical fidelity. Conditional vs autonomous vs intervention distinct.

### 5.2. Data-driven branches after v11

| Branch | Inventory/decision |
|---|---|
| restricted control-oriented | 5 services, 22/80 supported strata, missing DOWN and joint; scope insufficient for full10 |
| phase ARX/Ridge | 99 variable-length transitions; history vs action regression; duration mismatch |
| fixed-step v1 | 11runs/2310 rows/770 windows/33 commands; history-only sometimes better, not action model |
| expanded v2 | 19runs/4620rows/1540windows/169 commands/65 action groups; base+residual; VALID used development |
| Grey-box transition v1 | 748 windows, HOLD726 UP22 DOWN0; action imbalance |
| Grey-box transition v2 | comparable367/748, UP4/22, action gain~.26ms, error coverage0%; `greybox_calibration_v2_results.zip` historical; reject |
| Profile v1/v2 | lookup/interpolation, 2092 bins/1344 histories/743 pilot inventory/61 tests; factual inference, counterfactual blocked |
| CPU-oriented | reduce physical modeling objective to supported CPU/resource; no causal latency guarantee |
| Reference replay | reproduce fixed measured histories, diagnostic; no counterfactual since actions do not change observations |
| Graph-structured resource-aware | return 10 services, graph/work/lifecycle; structural simulator predecessor |
| Request-stage | 1s tick, fan-out/join, per-service queue, request waiting/active/completed/cancelled; CPU-work per ready Pod; high cost ~3 FPS, mismatch with sampled Jaeger |
| Calibration v3 / Transition Audit v1 | CPU/capacity/timers/reconciliation, 19/19 software tests historical; actual fidelity insufficient |
| V7/V10 CPU overlays | reduce stepping overhead; don't infer FPS from code change only |
| RequestQueueSimulator v6 | frozen SHA `db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c`; reference source, not Reduced V4.2 physical core |

Preserve negative branches; don't rebuild ARX, profile, heavy queue simulator merely because PPO return unstable. A resource accounting model that refuses unsupported QoS is scientifically preferable to invented causal response but cannot optimize QoS without support. Keep train-only parameter fit, action support and trusted region. Scheduler can queue/bind, not fully serial; modeled calibrated queue is assumption. `R_real` from client only applies frontend at best; internal unobserved. Fail-closed unknown quantities.

### 5.3. M7/GD066–075: observation/physical bridge

M7.2/M7.3 audited graph identity, temporal lag, readiness, source-guided stages; lag not a permission to shift time; ratios not sampling probability. M73 B2 root cause, B3 timing, B4 full2100 replay, B5 TRAIN action inventory, B6 readiness. Historical hybrid D1 VALID 192 rows/v6 factual replay error1813–3816ms, agent 42pass5fail; not V4.2 evidence. `M73_FULL2100_EVIDENCE.zip`, `M73_B4_RESULTS.zip`, `M73_B6_RESULTS.zip`, B2/B3/B5 JSON.

| ID | Actual work and limitation |
|---|---|
| GD066 | feature lineage v1, 5/5 fixture PASS; 0 simulated attributed edge/mem/net, NO_GO parity |
| GD067 | V4 archive manifest stale vs canonical source, source sync, no fabricated Jaeger equivalence |
| GD068 | candidate observer with reset/causal hooks, 5/5 observer tests; unsupported channels |
| GD069 | v5 TRAIN package, 234 hash checks; cpu/available partial, 13ch not certified |
| GD071 | REACTIVE_ENGINEERING_SMOKE 65D, 512 transitions, mask30, finite reward/weight changed/reload; scientific 105D remains fail |
| GD072 | new 10+3 observable/modeled contract v02, Python static/AST checks; numpy runtime unavailable, real parity blocked |
| GD073 | v6 11 TRAIN/234 files, 25531 node rows, 26335 edge rows; valid1; fix Redis index9, exact controllable order; v02 candidate |
| GD074 | right-aligned raw JSONL tensors+masks, 33 TRAIN/17 VALID corroboration, candidate delays; raw tensors not complete; no exact causal ACK |
| GD075 revised | restore frozen v01 10+3, 105D; action admission semantics 0/1/2→−1/0/+1, pure tests; old retrain prompt not executed |
| final implementation | consolidated notebook, 9 non-neural tests PASS per output, read-only offline preflight, scientific NO_GO |
| Kaggle minimal-input | embed helper code with hash, use same two inputs, 512 predictive engineering smoke actual |

D1 raw audit TRAIN 25531/25531 node-grid and 26335/34815 edges=75.64%; one VALID run `2d98c92cf406e07a4533` 2321/2321, 2916/3165=92.13%; Redis server rows and cart→redis edges zero (missing support, not physical zero). Different service-grid coverage 89.44% in GD069 valid audit; denominators differ. GD074 readiness median service/direction with pooled fallback support<2, VALID n17 MAE14.5294s, UP15.1111, DOWN13.875; prior audits 3.5294 and 9.4118 not reconciled. Don't take min. `D1_READINESS_VALID_EVALUATION.json` actual current audit. Tensor manifests report complete bins0 for runs, numeric arrays/masks/provenance, no NPZ. Full feature parity cannot be claimed. V02 retrain readiness blocked by input coverage; 10+3 frozen main retained. Appendix retains original handoff reports/statuses and manifests, with date context.

**Physical transition vs observation:** `s'=T(s,a,w,ξ)`; `o'=O(s',measurement_process)`. Factual replay with real completion/Ready injection isolates sensor fit, not T validation. True response: matched Δreal(action−HOLD) vs Δsim for Ready, throughput, p95, errors, resource. Different populations, need exact timing. Missing edge IDs/mem/net cannot invent. No claim all joint actions identified from single-service TRAIN.

### 5.4. Reduced V1–V4.2 — exact decision lineage

| Version | Change | Result/decision |
|---|---|---|
| Reduced V1 | aggregate fluid queue replacing request stages | speed improvement, candidate physics |
| FAST V2 | fix terminal/truncation reward accounting | 8192 steps ~111.8FPS, critic low and pressure high |
| FAST V3 | signed/log normalization, hidden backlog, reward divisor100 | 32768 ~120FPS, best −15.650; hidden backlog not deployable |
| V3 Fresh | restart from scratch, 65536 | best −22.037 vs initial −44.866; not better than earlier V3; no old checkpoint |
| V4 | observable-only 105D, no hidden backlog, startup fit, QoS replay recalibration, offered exposure+mean backlog objective | 32768 initial −6.1294 best trained −8.4761; trained worse |
| V4.1 | V4 reward divisor100→1 only | best −8.0463; no trained improvement; numerical scale not root cause |
| capacity diagnostic | family-specific CPU and endpoint-conditioned candidate | family CPU MAE lower but backlog worse REJECT; endpoint conditional candidate not used dynamics |
| V4.2 fixed trace | remove train counts augmentation .8–1.2 | 32768 best −2.7250 latest −2.7496; improved learnability |
| V4.2 paired | 3-seed old comparison | mostly min-replica; no UP in early evaluation; P −2.7634 R −2.7364, MIN −2.654; not final |
| V4.2 Mixed Initial | sample recorded/minimum 50/50, no initial-mode feature, preserve RNG around eval/save | learns both scale directions; 105D base current |

Reward divisor versions different, logs may record unscaled eval return even when training reward scaled. Do not compare returns across incompatible versions without checking raw reward definitions. Fixed trace reduction narrows training domain, doesn't validate simulator real saturation. Mixed Initial is designed state distribution, not empirical cluster population. Environment cell source SHA `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`; mixed reset SHA `a5f651ae090f344540fb49d22f832b30ea5216df05c643ffe88ae09963fd8932` reported manifests; check exact hash definitions.

## 6. Reduced V4.2 — exact current environment contract (source checked)

Source [A]: `GATGRU10X3_PPO_V42_CAUSAL_HISTORY_SINGLE_SEED.ipynb` cell 13 `ReducedCore`, `ReducedPPOEnv`, `build_raw_observation`, `policy_observation`, `build_action_mask`; cell 15 `MixedInitialPPOEnv` and `CausalHistoryPPOEnv`. `results (16)(1).zip` calibration/representation/manifest. See appendix for exact JSON and source excerpts. 225D only wraps observation; base dynamics byte-identical cell 13.

### 6.1. Dynamics, calibration, time and constraints

- DT=10s bins, control=30s, warmup=180s then 60 decisions (1800s control, total 1980s); continuing task time-limit truncation `terminated=False`, `truncated=steps>=60`; bootstrap handling must be respected by PPO. No extra terminal penalty in V4.2.
- Family-specific causal lag mapping `rate=max(0,lag_matrix(arrivals)[bin]@LAG[family])`; nonnegative fitted coefficients; 12 lag slots, planned operation counts approximate demand. Does not simulate response-dependent HTTP sessions. Arrival augmentation off. Training bank 7 runs, 4 dev, uniform family choice then trace/initial mode; exact code defines RNG. Same trace across policies depends on actual reset schedule, not just same seed; preserve RNG around evaluation/save and match inventory.
- `LIMIT`, `IDLE`, `WORK`, `REQUEST`, START/DRAIN per canonical service; rates in client-equivalent ops/s. Capacity = `min_i max((LIMIT_i-IDLE_i)*ready_i,0)/WORK_i` (zero work guarded to inf). Work and idle from nonnegative regressions of CPU on ready and served/rate. No measured saturation claim. CPU usage `min(IDLE*ready+WORK*served, LIMIT*ready)`. Cost `REQUEST@physical * dt`. Physical/desired/ready invariant `ready<=desired<=physical`; total physical<=18 including Redis (unlike legacy 17 app pods excluding Redis). **`SIM_MAX_PER_SERVICE=None` in current notebook**; optional max supported, no default hard 3 cap in V4.2. Min1 and physical budget control; do not describe as per-service max3. Same-service pending/cooldown blocks actions.
- UP increases desired/physical immediately, adds timed transition, ready increases when START due. DOWN reduces desired/ready immediately, physical decrements after DRAIN. `finish_due` processes event boundaries within 10s bin; do not claim delay always rounded to full bin. No Pod IDs, actual K8s scheduler, retries, HTTP error model. DRAIN=5s for all services candidate, not proven by pilot. START supported medians where available, fallback25s; exact table in appendix. `REQUEST` CPU values mostly .15, email .1, Redis .07; CPU limit/capacity array [0.5,.4,.5,.4,.5,.8,.4,.5,1,.1,.4] from calibration; not physical capacity benchmark. `BASE_OPS=1134`, deadline1623.1597898351897 derived TRAIN p95 percentile; queue gain .021294750233775486 after TRAIN replay refit; p95 TRAIN replay MAE before613.8207923378583, after251.71724996080212. Not independent validation.

For dt between lifecycle boundaries: A=rate×dt, C=min(Q+A, μ×dt), Q'=max(0,Q+A−C), conservation total_arrived−total_done−Q≈0. Backlog area integral exact for piecewise-linear fluid queue (triangle if drains early), mean over interval. `wait_ms=1000*Q/max(throughput,1e-6)` at boundary; `latency=qos_features(offered_rate, ready)@QCOEF+QUEUE_GAIN*wait_ms`; time-weighted bin then interval p95 proxy. Initial warmup may accumulate backlog before policy first sees state. Sensor model uses completed work, ready replicas, trailing 40s CPU/rate; fits nonnegative sampled service and edge mapping per family, resource/latency regressions; modeled telemetry, not actual Jaeger infrastructure. QoS refit avoids assuming unit queue term over observational latency but no proof causal decomposition or no overlap. `Conditional sensor validation` may feed same-bin observed completed/available; `replay_recorded` uses recorded command targets (including −2), diagnostic only, no commands passed to PPO. Autonomous replay different estimand.

### 6.2. Action representation and observation

`Discrete(21)`: 0 HOLD, odd 1+2j DOWN, even 2+2j UP, j order controlled service list. Only physical feasibility, not workload-driven mask. Stable = desired==ready==physical and cooldown <=1e-9. DOWN requires desired>1; UP requires physical.sum()<POD_BUDGET and optional max. Invalid in `step()` becomes HOLD and records invalid; MaskablePPO should never sample it. No hard-coded preferred service, no backlog/forecast restriction. Redis fixed1. Joint alternatives: MultiDiscrete([3]*10) 30 logits, full 59049 combinations (before constraints); flat Discrete(59049) 7,617,321 output parameters with hidden128 vs 2709, 2048×59049 float32 masks ~461MiB. Independent categorical component masks do not enforce joint physical budget; need proper constrained distribution/admission, atomic semantics and lifecycle, reward number applied/10, rejected/projection accounting, same inference contract; no assuming simultaneous DOWN frees physical budget. Original 5-service MultiDiscrete243, later 10-service MultiDiscrete with 30-bit masks, current 21-action restriction explicitly different. Do not train 2-service action space.

65D base indices 0–59 per controlled service `[CPU_cores_latest_trailing40/(request×physical), mean sampled RPS last3bins, desired, ready, physical, remaining cooldown fraction]`; 60–64 `[frontend mean RPS last3, latest frontend sampled span p95 if span_present else0, last3−previous3 RPS, redis CPU util, span presence]`. Slot62 signed trend. 65–104 per controlled service `[CPU30,RPS30,CPU60,RPS60]` via frozen predictor h indices(2,5), target indices(1,0), nonnegative clamp. No actual backlog/capacity ID/future workload plan/hidden reward state. Normalization `sign(raw)*log1p(abs(raw)/scale)`, fixed FIT q95 scales RPS≥1 CPU≥.01, replica scale3 (scale, not max), frontend latency q95≥1, other unit scales. No upper clipping except forecast nonnegative. Not native HPA CPU metric. `VecNormalize` not mandatory; check distributions first and save exact stats if ever change. Full 105D history of DL not directly in PPO; current states may be aliased. 225D candidate adds six 30s block means (3 bins) ×10×2: CPU already trailing40s and sampled RPS, normalize `log1p(mean/scale)`, order oldest block→controlled service→CPU/RPS, uses same 18-bin causal history; no new telemetry channels, no true offered demand, no hidden backlog. `history_observation_contract.json` and exported helper; live deployment not validated. `CausalHistoryPPOEnv` asserts first105 exactly parent, base vs wrapper parity with same actions all 8 cases; preflight runs on Kaggle, no local full training.

### 6.3. Reward, exact code and interpretation

```python
# x is the interval aggregate; BASE_OPS=1134
slo=(x['qos_loss']+x['mean_backlog'])/BASE_OPS
cost=max(0.,(x['cost']/CONTROL_SECONDS-REQUEST.sum())/REQUEST.sum())
churn=float(applied!=0)/10.
reward=-(SLO_WEIGHT*slo+COST_WEIGHT*cost+CHURN_WEIGHT*churn)
return ..., float(reward/REWARD_SCALE), False, truncated, info
```

`qos_loss=sum_bin(rate*10*max(0,p95_proxy_ms/DEADLINE_MS−1))`; `mean_backlog=sum backlog_area/seconds`; weight .8/.2/.02; reward divisor1.0. A scale op costs .002, resource term incremental over min CPU request occupancy. Churn not reversal-specific. Resource min cost0 means zero incremental cost, not zero actual cost. No HTTP error rate in objective (None/NaN), no real SLO validation. Penalty backlog and delay can overlap; do not change until concrete objective defect or measurable trade-off, not force no reversals. Prior request-stage reward used new breaches, failed/cancelled weight3, overdue still-live and terminal unfinished; **do not copy v6 reward into V4.2**. Compare raw objective across runs only if same dynamics/reward/initial/evaluation scope.

### 6.4. Fidelity evidence and unresolved limitations

| Family | Conditional p95 MAE ms vs train median | Autonomous p95 proxy MAE ms | CPU MAE cores | RPS MAE | Available-proxy MAE |
|---|---|---:|---:|---:|---:|
| MMPP | 118.135 vs291.675 | 118.831599 | .013904 | .307275 | .002661 |
| NHPP | 925.080 vs1066.969 | 872.588826 | .029079 | .607746 | .002661 |
| ON/OFF | 273.787 vs262.667 | 270.651357 | .017855 | .441888 | .001774 |
| Pareto | 411.977 vs655.651 | 406.826313 | .033925 | .971363 | .002217 |

CPU gap/reference ratio +30 1.474757, +60 1.262987; RPS .697966/.729571. Gap=MAE(f(sim),f(real)), reference=MAE(f(real),real future) in aligned windows; ratios <1 not a universal acceptance certificate, nor direct cluster forecast accuracy. NHPP large p95 error, ONOFF conditional worse than median. 4 dev arrival trace hashes all overlap fit; not independent. `THESIS_FINAL_ENV_EVIDENCE_HANDOFF.zip` 26 parameter registry entries, 145 action-support strata, 820 client windows, 18040 service rows, 518 stratified groups [H]. `V42_ENV_CONTROL_VALIDATION.zip` earlier 504 episodes/30240 decisions 9 scenarios×7 policies×8 cases; 0 invalid/reward mismatch per agent. Capacity diagnostics: real observed throughput exceeds modeled cap 61/2175 currency windows, 57/2171 frontend; candidate cap not saturation. NHPP sim backlog max1157 vs in-flight244 not same estimand; Pareto max254; MMPP/ONOFF0. No causal proof for all services. D3 only one matched recommendation UP/HOLD. Sensitivity: nominal P −1.928 R−3.167 Persist−2.276; currency capacity variant −1.168/−1.892/−1.476; frontend×1.194 −1.667/−3.162/−1.376 (rank reversal); startup low/high, queue gain q05/q50/q95 also tested. P wins R9/9 and Persist8/9 in that single-seed reused-dev sensitivity, not independent experiments. Read raw scenario table appendix for exact definitions. Structural conservation/action sensitivity GO ≠ physical identification. Frontend stress is hypothesis not measured capacity.

### 6.5. Bottleneck localization and simultaneous action debate

Calibrated client-equivalent cap one replica: currency51.2976, frontend51.7924, productcatalog127.7696, cart171.0846, redis210.811, recommendation210.9041, checkout447.9233, shipping703.3261, ad1235.0911, payment1685.459, email2069.0149. Frontend/currency within ~0.96%. With all one replica, UP frontend only still51.30; UP currency only51.79; UP both102.60 after Ready. Action complementarity. Forecast +30/+60 might allow sequential anticipation, not guaranteed. With candidate START currency12.064/front16.353, sequential issuing second 30s later delays both-ready relative to joint by ~30s (given order; no contention model). In 1440 latest 105D decisions across 2026/27/28, modeled bottleneck currency1341(93.13%) frontend99(6.87%), no others. 73 UP all those two. 48/68 checked UPs match modeled bottleneck previous interval, remaining 20 frontend UP while currency bottleneck; **not detection accuracy** because capacity shifts, predictive preparation and same modeled data. Need action-conditioned benefit, true bottleneck and coverage on cluster. GAT outputs forecast not explicit bottleneck. Simulator cannot certify agent recognizes bottlenecks across all10.

Historical inference-only 264 pair tests (4 states NHPP/Pareto×initial modes, feasible two commands, 120s continuation; raw test table if available `/tmp/v42_pairs.csv`, not a policy benchmark): NHPP minimum seq−1.5375 vs joint−.7481, mean backlog401.82→180.17 (−55.2%); NHPP recorded seq−.9476 joint−.9673; Pareto minimum seq−.2194 joint−.1932; Pareto recorded seq−.4778 joint−.4975. Evidence supports a local joint advantage, not cause of Pareto instability. Keep Discrete21 for isolating observation experiment. If later change, design full action constraints, compare matched action-space methods, account simultaneous physical behavior; don't claim top venue requires joint action. FIRM/Sinan/Autothrottle/GRAF/Gym-HPA and action branching are prior work of varied resource/control scope; claims about AWARE/CoScal/HGraphScale/HANSEL exact action types not yet verified, do not repeat as facts. 3^10 not mandatory actor output size.

## 7. PPO — historical experiments before Reduced convergence

Historical self-healing env 17D with idle/restart/scale_up/rollback/cordon not current horizontal controller. Early notebooks: padding228→106→101, restricted5 services, no official PPO in v10/11.9 reports, target300k not completed at that point. Later historical reports record Initial Reactive120320, Predictive105D108288, V3 24576 (HOLD collapse), V6 24576 (0 invalid but overprovision); these refer to older dynamics/contract (see prior 23/25-Nov report, not all raw ZIPs mounted). No claim current V4.2 learned those weights. Legacy `SIM_REPLAY_LIMITED` cannot be interpreted as live closed-loop. Reactive engineering smoke `results (16).zip` (without `(1)`) 512 transitions, no predictive result; `results(2).zip`/`results(3).zip` preflight; `results(4).zip` predictive smoke512. `results (16)(1).zip` later entropy result distinct. Do not compare by filenames only. See automatically extracted archive run registry in §12 and appendix.

### 7.1. PPO algorithm and hyperparameters

MaskablePPO from sb3-contrib (SB3/contrib2.9.2, Python3.13.18, Torch2.11.0+cpu, numpy2.1.3 in recent manifests); `MlpPolicy`, separate pi/vf [128,128], Tanh default, gamma .99, gae_lambda .95, clip_range .2, vf_coef .5 default, max_grad_norm .5, target_kl .03, ent_coef .005; one env, rollout512 then2048, batch64, epochs5. Total buffer=n_steps×n_envs; no rule that GPU required; small MLP CPU and graph inference ~100–130FPS in Reduced. Batch size divides buffer. `learn` chunks8192, reset_num_timesteps=False only within same fresh run, absolute LR schedule via completed global steps (not per-chunk progress). Fresh constructor and assert `num_timesteps==0`; save/reload own checkpoint inference for integrity only. No PPO checkpoint old input. Deterministic argmax evaluation vs stochastic sampling training. PPO clipped surrogate `E[min(ρA,clip(ρ,1−ε,1+ε)A)]` with value loss and entropy bonus. Critic explained variance high not convergence; KL low not optimality; clip fraction range not hard criterion, zero not always bug; entropy decrease can be collapse. Training returns need not monotonic. Do not blindly set reward −1..1 or add VecNormalize, change entropy/clip/gamma without evidence.

### 7.2. V4.2 fixed trace/Mixed Initial preliminary comparison

V4.2 fixed trace old initial−6.1294 best−2.725 latest−2.7496. Paired earlier three seeds P−2.7634 R−2.7364 and min−2.654, little/no UP. Mixed initial 50/50 preserves same objectives, encourages broad reset distribution. Single seed2026 at32768: P−1.92811645, R−3.16748863 (best R−2.6440656 at24576), P latency802.747 vsR864.105, cost2912.156 vs2882.438, mean backlog24.836 vs56.187; P89UP/103DOWN in 480 decisions, all120 Pareto scale; R0UP/14DOWN. Inference-only persistence substitution −1.900 vs P−1.928 not causal comparison. Independent Persistence PPO fresh105D same schedule seed2026 `results (10)(1).zip`: return−2.276064 latency849.116 cost2845.031 backlog39.562 actions116; 547episode matched schedules [H]. P penalty reduction15.3% vs Persist,39.1% vs R, latency proxy5.5% vs Persist cost+2.4%; P wins only NHPP vs Persist (2/8 cases). Old single-seed cannot certify superiority. `V42_SHADOW_HANDOFF.zip` generated from these 3 weights for inference-only, exact shared funcs/representation/calibration, torch backend aggregate fixture 24 total episodes/1440 decisions, parity residual<9e-15; official SB3 unavailable at that check, not live. No old checkpoint in fresh train. Handoff `V42_FINAL_READINESS_HANDOFF.zip`: 21/21 hashes, 11 tests per report, shadow BLOCKED 0 valid decisions, no active pilot; later scope review corrected historical v6 mixup.

### 7.3. First matched 3-seed fixed-budget study (32768/model)

`results(20261125-155113).zip`: 9 fresh PPO models (P105D/Persist105D/R65D × seeds2026,27,28), 294912 steps, same per-seed inventory, 9 latest hashes, 12480 eval decisions 0 invalid, reward residual ~1.1e-16 (historical audit), elapsed27m24s. Known nominal P −2.429312 std.4436; Persist −2.389884 std.1637; R −2.800386 std.3179; min−2.612736. Stress P−2.130630 Persist−2.042154 R−2.786964 min−2.606807. P vs Persist perseed +.3479,−.2724,−.1938; mean−.0394 (P penalty1.65% higher). P vs R penalty reduction13.3%. Known nominal metrics R/Persist/P: latency865.21/847.17/841.91; terminal backlog100.94/83.46/73.60; mean backlog56.04/39.54/44.26; cost2798.50/2872.13/2827.83; ops2.08/18.50/12.71; reversals0/15.13/9.83. Family P/Persist/R MMPP−.114/−.181/−.070; NHPP−5.547/−5.465/−6.562; ONOFF−.218/−.666/−.485; Pareto−3.838/−3.248/−4.085. No final policy selection by best score. Prior assertion `ACCEPT_SINGLE_ACTION_SIMULATION_SCOPE=False` blocked initial run, patched only config/markdown, environment unchanged, fixed notebook SHA86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec (historical). Later evaluator discovered stale notebook hash8842... vs locked fixed; patch exact source and actual calibration override, no quiet substitution. MMPP JSON ordering issue can change RNG; preserve field order, verify hashes/counts.

### 7.4. Independent synthetic evaluation — completed earlier, no longer final held-out for further tuning

`THESIS_FINAL_EXPERIMENTS_HANDOFF.zip`: 40 new arrivals, 10 per family seeds910001..910010, 2 initial modes, nominal + frontend capacity stress×1.194, 9 PPO models +4 heuristics, 1440+640=2080 episodes, 124800 decisions; historical verification35/35 hashes and matched 9 checkpoints/calibration, reward residual1.4e-16, episode sums3.55e-15, masks valid. Agent SB3 official runtime smoke per log; not independently rerun here. Actual trace population synthetic, not D1 sealed TEST/real cluster. Raw trace hashes unique, all generated before fixed-budget output observed. **After results viewed these are development-only for subsequent tuning.**

| Policy | Nominal mean return | Frontend stress |
|---|---:|---:|
| Predictive PPO | -2.0421929255 | -1.734445564 |
| Persistence PPO | -2.0854937941 | -1.618600656 |
| Reactive PPO | -2.4531054805 | -2.412136186 |
| MIN_REPLICAS | -2.266984 | -2.254561 |
| HOLD | -4.2687465 | -3.779818 |
| REACTIVE_CPU | -6.49538 | -6.490924 |
| PREDICTIVE_CPU | -6.67643 | -6.671721 |

P penalty reduction16.75% vs R,2.08% vs Persist,9.92% vs min nominal; stress ranking reverses. P−Persist nominal perseed +.285058,+.044638,−.199793; stress−.297579,+.168739,−.218694; nominal family MMPP+.081528 NHPP+.219310 ONOFF+.417676 Pareto−.545311; stress MMPP+.081528 NHPP−.886233 ONOFF+.417632 Pareto−.076306. 77 wins/55 ties/108 losses of240 paired nominal episodes. Nominal family mean P/Persist/R/MIN: MMPP −.1492/−.2307/−.4874/−.1142; NHPP−4.224/−4.4433/−5.1222/−5.1228; ONOFF−.1810/−.5987/−.0702/−.0702; Pareto−3.6146/−3.0693/−4.1326/−3.7608. Nominal R/Persist/P latency864.65/848.84/841.90; mean backlog48.69/32.16/36.38; terminal48.15/28.36/35.39; cost2798.73/2874.01/2826.17; ops2.14/18.54/12.56; reversals.06/15.27/9.77. Paired hierarchical bootstrap 10000 resamples by seed globally and trace within family, mean both initial modes (prior analysis): P−Persist nominal+.043301 [−.207474,.288127], stress−.115845 [−.311759,.171705]; P−R nominal+.410913 [−.170627,1.281707], stress+.677691 [−.246337,1.691437]. All include0, three seeds insufficient certainty. Not proof predictive superiority; negative results valuable. Native HPA not executed. Heuristics not HPA-equivalent; weak min/HOLD cannot alone support contribution.

## 8. Optimization and convergence chronology (latest)

User rejected premature move to baselines; test Predictive training independently. Gates predeclared: every8192 steps eval 4 dev traces×2 initial modes=8 cases; fixed 480 observations/masks from 32768 checkpoint; last5 eval snapshots, mean range <=max(.1,.05*abs(median(mean return))); max individual case range<=.25; minimum adjacent deterministic action agreement>=.90. Min65536; LR floor schedule requires completed five floor intervals (earliest stop237568); best dev diagnostic, primary latest at plateau or cap; fixed-budget variants do not early stop. Gate engineering only, not proof optimal/global convergence. Per-family and non-HOLD union agreement diagnostic, not new gates. Beware all-HOLD pass; quality & generalization separate. Do not weaken gates retrospectively or stop only when seed wins. For actual seed schedule/source read manifests. All convergence runs same dynamics cell hash, mixed reset, calibration and data manifest; new 225D same base dynamics.

| Experiment (archive) | Change | Result and decision |
|---|---|---|
| `results (11)(1).zip` | fixed LR .0003; seed2026, rollout512,262144 | return initial−4.35,8k−7.5577,32k−1.928, best−1.542017@196608, final−1.611374; range .622917/max4.181917/agreement.972917 FAIL; NHPP min late −2.04→−6.22; ~36m59s |
| `results (12)(1).zip` | absolute LR anneal; seed2026,512,262144 | best−1.5548@114688, latest−1.7011, range.0699/max.4574/agreement.9833; 7/8 cases pass, Pareto min fails; ~38m55s; stability improved despite slightly worse return |
| `results (13).zip` | duplicate submitted accidentally | all57 member bytes match annealing, not new experiment |
| `results (14)(1).zip` | rollout2048, same batch64/epochs5/LR | seed2026, plateau at245760, best−1.463593@163840 final−1.489141, mean range.023115/max.224395/agreement.995833; ~37m44s; one-seed success only |
| `results (15)(1).zip` | fresh seeds2027,2028 same245760 budget; no prior weights, no baselines | both FAIL: −1.4114/−1.7757 final, ranges.3388/.3912, max2.1633/1.6612, agreement98.75/99.17%; ~69m28s total |
| `results (16)(1).zip` | seed2028 ent .005→0 late | best−1.515481@163840 final−1.843451; mean.288505/max2.268924/agree.99375 FAIL, ~39m54s; do not promote |
| Causal History notebook | 225D candidate, ent restored .005, seed2028 | not yet executed/results absent |

### 8.1. Fixed LR vs LR anneal

Fixed LR late explained variance .9910, KL .01317, clip fraction .02930, entropy loss−.08919, no obvious numerical failure. Policy return large swings concentrated NHPP. Anneal absolute schedule .0003 until65536 then linear→.00003 at196608, floor through cap; actual implemented chunk-boundary constant not continuously every transition. Reduces max scenario range89.1%, mean range88.8%; not higher latest return. 7/8 final ranges MMPP min/rec .0665/.0665, NHPP .168222/.16595, ONOFF0/0, Pareto .457425/.145068. Claude feedback: correct CPU parity/QoS weakness, two modeled bottlenecks, small churn, 8 dev episodes not independent, no baseline in that experiment; incorrect if generalized to entire research that no multi-seed or baselines had ever been done; anneal did improve stability but not score. Do not remove CPU forecast or narrow2 services without evidence; RPS-only 85D or analytical CPU are new contract ablations, not promoted. HOLD inference from initial zero actions only if confirmed same state/action trace. No arbitrary 131k convergence cap. Pareto74 ops/65 reversals,56 exactly90s; overall penalty13.6089, QoS9.459832/resource3.921053/churn.228 (~1.68%). Penalty small not automatic proof wrong reward. Need measured cost and objective tradeoff.

### 8.2. Large Rollout rationale, observed outcome

From old inventory: 137/512 buffers lacked family, 101/512 one family >50%, mean largest share43.31%; regroup same episode schedule into2048 gives zero/zero, mean33.90%. Controlled change n_steps512→2048, one env, batch64/epochs5 fixed, reduces rollout update count and changes policy sampling (not isolate diversity causal). New seed2026 actual120 buffers all four families, mean largest33.67%. End vs anneal: latency831.81 vs841.53; mean backlog12.871 vs26.8485, terminal0 vs18.3112, cost2929.97 vs2847.75(+2.89%), ops6 vs14.25, reversals2.625 vs10.75, reversal@90s1.125 vs8.625. Pareto two eps 6 vs74 ops, 0 vs65 reversals, no reward change. NHPP16 reversals remained. Late return checkpoints212992/221184/229376/237568/245760 −1.489141/−1.466026/−1.466026/−1.489141/−1.489141. All8 terminal0. Better policy quality in reused scenarios, not generalization.

### 8.3. Fresh seed confirmation and critical state audit

After one-seed pass user requested no baseline yet. Earlier `PREDICTIVE_QUALITY_GATE.ipynb` 1.4MB embedded seed2026 checkpoint Base64 for inference-only plus old ledgers/traces; not used as warm start but unnecessary and ambiguous. User rejected packaging; `FRESH_SEED_CONFIRMATION` ~108KB, no old PPO/results, just frozen DL and reference calibration. Same budget245760 to avoid retrain2026. 491520 steps new, 10/10 retained hashes, 960 eval decisions, 0 invalid/reward residual~1.1e-16. 240 rollouts complete all families, mean largest33.86/33.95%. End seed27 KL.000894 EV.9727 clip.0044 entropy−.2166; seed28 KL.003243 EV.9786 clip.0395 entropy−.1824. No evidence for further buffer or LR reduction as primary remedy. Seed27 NHPP recorded range2.1633, Pareto rec.5075; seed28 NHPP rec.6131, Pareto min1.6612/rec1.1472. Seed28 Pareto minimum 60 HOLD, backlog93.47 return−4.0603; seed27 Pareto 48 ops40 reversals. Latest best seed score cannot establish plateau. Overall 1/3 plateau for same protocol.

Prior torch inference check (not full official SB3 rerun) reproduced 960/960 decisions, 100% probe argmax, reward. At same Pareto min decision2 checkpoint212992 seed28 UP currency49.83% HOLD39.31%, score−2.3991548; checkpoint221184 UP27.26 HOLD57.25, score−4.0603189. Substituting exactly one legal UP into worse checkpoint and then original PPO trajectory yields−2.3991548. NHPP rec seed27−5.7397→−3.5764, seed28−4.8931→−4.2566 with one substitute in simulator. Not expert labels or real counterfactual evidence. Fixed global probe agreement hides rare critical states. 12 stochastic samples/checkpoint Pareto: means−2.3128→−2.4970 (drop.1843) while deterministic drops1.6612; small sample, does not prove cause. Argmax discontinuity and closed-loop dynamics; entropy schedule tested, no claim convergence of stochastic policy. Do not switch deployment to stochastic merely to improve metric.

### 8.4. Entropy annealing failure and 225D motivation

Entropy coefficient fixed.005 until131072, linearly decays to0 at196608, floor through245760; all else same. 5 retained checkpoints verified historically. Final .288505 vs .3912 mean range but max2.268924 vs1.6612; latest worse3.8%. p95 proxy839.27 vs846.26, backlog28.33 vs27.41, terminal4.61 vs2.92, cost2854.5 vs2845.03, ops5.5 vs5.75, reversals2.5 vs2.75. NHPP ranges .0592/.0197 pass; Pareto min2.2689/rec1.0926 fail. Entropy bonus removal insufficient; not proof entropy is harmful generally. `development_action_probabilities.csv` 15.360 rows (32 evaluation passes × 480 decisions, gồm initial, 30 snapshots và latest; mỗi row 21 probabilities, không phải 15.360 individual actions), mask-valid probability and argmax checked historically. Decision2 Pareto probabilities vary and later states/masks differ, do not call all identical. 480 decisions offered>completed MMPP0/120 NHPP12/120 ONOFF0/120 Pareto36/120; does not itself prove observation aliasing, exact identical histories different backlog not found in prior check. Sensor throughput clipping during saturation can hide demand; current RPS summaries/forecast not sufficient by construction for full latent state. 180s history already computed by frozen GAT-GRU; forecasts compress history for supervised targets, may discard control-relevant context. Test 225D, not arbitrary new hidden variables. Recurrent RL/POMDP research and history advice (historical references) support hypothesis, not guarantee. If 225D fails, investigate available offered demand measurement, pending lifecycle observability, joint action constraint and transition model, not repeated tuning.

## 9. Current notebook runbook (fresh PPO only)

`GATGRU10X3_PPO_V42_CAUSAL_HISTORY_SINGLE_SEED.ipynb` (16 cells), actual source available. `DATA_ROOT='/kaggle/input/thesis-kienle/d1_train_only_v6_replay'`, `MODEL_FILE='/kaggle/input/models/kudo123a/gatgru/tensorflow2/default/3/final_gatgru_finetuned.pt'`. Paths may be version-specific, check Kaggle mounted input; no extra PPO checkpoint or synthetic evaluation bank. `OUTPUT_ROOT='/kaggle/working/GATGRU_PPO_V42_HISTORY_CONTEXT'`, archive `GATGRU_PPO_V42_HISTORY_CONTEXT_RESULTS.zip`. CPU, Save & Run All. Frozen predictor only loaded; `SEEDS=[2028]` (base config `SEED=2026` used in calibration/helper context; inspect actual loop seed, do not confuse). 245760 steps, rollout2048, batch64, epochs5, LR schedule65,536→196,608, entropy fixed.005. `RUN_BASELINES=False`, final evaluation off, augmentation false, budget inferred18, max per service None, 225D. Complete history, source parity, normalization unit check and same-action parent/wrapper parity before training. Save only newest 5 checkpoints, latest, probe, diagnostics, rollout inventory, probabilities, episode ledger, manifests and exported observation functions. Historical compile and synthetic helper tests PASS; Kaggle full wrapper parity and training not yet done. Approx40–50min from prior runtime, no guarantees. If error, read full traceback and exact notebook cell, patch minimum; do not re-run other experiments.

After output: verify schema, source/environment/frozen model/data hashes, steps and seed, fresh/no baseline/no final bank, no old checkpoints loaded; validate parity output and shape225/21, reward recompute, all finite/masks valid, confirm buffer composition, last5 convergence metrics, per-family cases, QoS/backlog/completion/cost/churn, probabilities and critical states, training curves. Compare against same seed2028 105D Large Rollout under same eval. If improves quality and plateau, confirm seeds2026/27 fresh same protocol; don't compare 225D candidate against differently trained baselines. If fails, do targeted evidence-led diagnosis; no unlimited seeds/hyperparameter roulette. An honestly reported failure remains useful. If data cannot establish improvement, discuss bounded research scope with user rather than silently bypassing user gate. Do not redefine gates after viewing outputs. Keep new evidence outside training unless protocol registered.

## 10. Baseline, generalization and deployment roadmap

Preliminary baselines already exist, **final not yet run**. Final matched Predictive/Persistence/Reactive must share histories (if225D chosen P225/Persist225/R185), dynamics, reset, seeds, schedule and budget, reward/action masks, checkpoint selection and evaluation workload. Persistence repeats latest observed CPU/RPS at both horizons, not ground truth. Reactive omits predictive channels only. Also HOLD/MIN_REPLICAS/REACTIVE_CPU/PREDICTIVE_CPU, labels heuristic not native HPA. Consider static oracle only as explicit simulator upper/reference, not deployment controller. Use ≥3 seeds each and paired uncertainty by independent traces and seeds; report all outcomes including failures. Final locked 40 new seeds920001..920010 per family, 2 initial modes×2 scenarios, 9 policies→1440 eps,4 heuristics→640, 2080 eps/124800 decisions; notebook `FINAL_MATCHED_MULTISEED` prepared for105D 262144 fixed budget before user paused, **do not run now**. Previous dev bank910001 already used; don't repurpose as blind final. Raw event timestamp reproducibility differences six traces across runtime, input counts 40/40 matched in prior quality-gate audit; preserve both hashes and generator/version, exact simulator inputs, not silently change lock. MMPP serialization order mattered. Keep final bank sealed from policy selection. No claim scientific GO from simulation-only superiority, especially uncertain and stress rank reversal.

Live shadow: `V42_FINAL_READINESS_HANDOFF` 21/21 hashes 11tests prior, live blocked no valid decisions, wrong/missing kubectl, inaccessible endpoints, SB3/Pillow deps; preflight readonly. Need exact observation population, CPU trailing40s, 18 complete right-aligned bins (plus prior history for trailing windows), sampled Jaeger not unsampled Istio, available vs ready/desired/physical semantics, service/edge order/scales, timestamps/staleness. Cooldown collector bug event_scale_time.get(svc) all11 including Redis; K8s events not authoritative. Use causal replica observation ≥90s conservative initial, controller action journal, exclude Redis, no fabricated zero; official `MaskablePPO.load/predict` with masks match independent backend. For 225D history extra exact helper. Log obs/forecasts/masks/action, executed=false, target ≥20 valid decisions under approved read-only protocol. Separate actual K8s node schedulability from sim budget; no mutation/load/HPA disable without user approval. Avoid competing HPA and PPO on same Deployment. Real pilot safety abort and rollback baseline, use matched workload seed/initial replicas/duration/config/clock and distinct HPA vs PPO runs; record p95/p99/error/throughput/pod-seconds/CPU/memory/churn/rejected/startup. D3 one pair not native HPA benchmark. No new campaign planned unless specific information gap blocks next decision.

## 11. Decision log and anti-repeat checklist

| Failure / trap | What to preserve and check next time |
|---|---|
| Filename collisions | Identify by schema+member path+SHA. `results (13)` duplicate old; `results (16)` reactive smoke vs `(16)(1)` entropy; historical `(8)` Twin vs `results(8)` V4. |
| Clock/tick errors | meta.start, elapsed vs epoch, trailing40 CPU, complete10s bins, no lag-based arbitrary shifts; ready vs available semantics |
| D0/D1 population shift | D0 HPA-on, D1 intervention off, train fine-tune; never infer causal action model from old forecast metric |
| Insufficient action support | 22+1,11−2 not ±1 joint; count component HOLD separately; no causality from pooled pre/post commands |
| Diagnostic leakage | Preserve D1 TRAIN/VALID/TEST, VALID adaptive; D0 TEST used; don't merge diagnostics retroactively; fit scales TRAIN only |
| Artificial queue | onset/q99≠saturation; check conservation and observed capacity support, not just fit p95 |
| Conditional/oracle replay | inject real Ready/completion only for sensor diagnostic; not autonomous prediction |
| Tail latency metric | mean bin p95, sampled span p95, actual client episode p95 different, SLO threshold surrogate not SLA |
| Redis zero/missing | static graph and zero imputation not measurement, no invented mem/net/edge data |
| Unsupported model change | 89D/two-head vs105D v01, v02 prepared not promoted, weight/shape incompatibility |
| Reward changes for nice scores | record exact raw reward/version, no hiding backlog with penalty or strong reversal rules; evaluate tradeoffs |
| Hidden privileged state | 228D padding,101D after queue removal, V3 backlog, V4 observable; deployment exact causal contract |
| MultiDiscrete masks | independent masks cannot enforce joint budget; physical drain persists; explicit applied action log; no projection silently |
| V4.2 nominal cap | 18 includes Redis, empirical fit max, not physical node safety; max per service None, not old3 |
| Slow training | first request-stage ~3FPS; reduced ~100–130; don't assume GPU mandatory, benchmark vectorization; preserve action-dependent forecast |
| Initial state collapse | Fixed trace agent mostly down/hold; mixed initial50/50 designed, no expert action label |
| LR chunk schedule | absolute completed timesteps, validate optimizer LR; floor window requirement; no per-learn progress reset bug |
| Insufficient rollout diversity | 512→2048 supported one seed; all buffers now contain all4, don't blindly increase |
| High action agreement trap | rare critical states decide trajectory; inspect per-case returns/probability margins and counterfactuals; no guarantee from EV/KL/entropy |
| Entropy anneal | failed seed2028; don't repeat as fix without new hypothesis |
| Old checkpoint packaging | Quality Gate embedded checkpoint inference-only unnecessary; user wants fresh train without old PPO/old outputs; preserve results externally |
| Premature baseline | User requires convergence/quality first; preliminary results not final; no baseline in current notebook |
| Test bank reuse | old synthetic 40 traces now dev, locked new40 separate; don't claim independent after looking; verify bin counts/hash with generator |
| Cluster preflight | use correct context, no live mutation without approval; readonly failure != no cluster; don't fabricate endpoints/metrics |
| Readiness correction | do not select lowest MAE from conflicting audits; compare exact timing populations and interval censoring |
| Scientific wording | 'candidate reduced control-oriented simulator', research_only=true, scientific_go=false, deployable=false; no wins HPA claimed |

### 11.1. Conflicts explicitly retained, not silently resolved

1. 14/17 historical gates: v10 & Nov13 list conditional skill/SLO/randomized intervention; other v11.9 notes include startup false. Exact CSV schema needed for each run. Archive both statements; not equivalent. Old v10 0/300k PPO was correct then, superseded by later training.
2. D1 total legacy README 36/39 or20/8/8 vs actual30 split11/8/8/3; canonical actual manifest. 106 planned vs178 commands vs198 reconstructed transitions vs33 TRAIN events vs297 HOLD components are different denominators. 2320 P1 vs2310 fixed-step vs211 bins raw each run not interchangeable.
3. Startup times v3 medians / GD074 interval midpoint / V4.2 START / D3 exact Ready differ. Legacy readiness MAEs 3.5294/9.4118/14.5294 cannot combine. D3 recommendation delay not used as every service startup. No evidence drain safety from Ready alone.
4. v11.9 legacy 5 services vs current10; 17 app pods excluding Redis vs current18 inclRedis; old `max3` vs current optional None. Observation dims228/106/101/65/89/105/225 each have different source; never use old weights in new shape.
5. GAT model nomenclature standard vs edge-aware: code uses edge input/attention; inspect exact source forward before thesis equations. D0 seed4 vs D1 checkpoint hash distinct; D0/D1/3-feature targets and score populations different. Ablation notebook defined ≠ executed every experiment.
6. V4.2 reports use seven fit/four dev runs; all four dev trace hashes in fit and predictor trained full11. Do not describe as fully held-out. Some earlier assistant wording 'independent development' incorrect. Raw dataset coverage support not causal model.
7. `scientific_go=false` in current outputs is intentional; operational plateau seed2026 does not supersede it. User insists training quality gate. `TARGET_REACHED` simply budget completed vs `CAP_REACHED_NOT_STABLE` stability_status. Distinguish manifest overall `*_COMPLETE` and per-run status.
8. History 225D is candidate not trained. Current official established105D remains; don't compare forecast contribution using old105D baseline to new225D without matched history.
9. Causal History partial observability hypothesis plausible but exact aliasing not established. Entropy and argmax tests on same reused cases, no proof causes; joint counterfactual 264 tests narrow and not real. Avoid causal overclaim even if latest metrics good.
10. The user requests full recollection; inaccessible original chat messages, raw datasets, patch-level outputs and credentials are not recreated. Appendix is archival text + inventory, not copy of every raw file; keep original ZIPs and repo separately.

## 12. Artifact audit and quantitative tables (generated from available sources)

Các bảng dưới đây được trích từ manifest/CSV và cấu hình notebook hiện tại. Các báo cáo cũ được bảo toàn trong phụ lục. Audit này kiểm tra nội dung và hash, không chạy lại thí nghiệm hoặc chứng nhận đo lường vật lý. Không huấn luyện neural model, không trích raw sealed TEST.
### 12.1. Registry of mounted PPO archives (schema/manifest; not name-based)

| Archive | schema | policy | seed | steps | status | best dev | latest dev (manifest) | session s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| results (10)(1).zip | v42_mixed_initial_persistence_ablation | PERSISTENCE_PPO | 2026 | 32768 | TARGET_REACHED | -2.276064 | -2.276064 | 206.43049 |
| results (11)(1).zip | v42_predictive_convergence_development | PREDICTIVE_PPO | 2026 | 262144 | CAP_REACHED_NOT_STABLE | -1.5420175 | — | 2218.5868 |
| results (12)(1).zip | v42_predictive_lr_anneal_development | PREDICTIVE_PPO | 2026 | 262144 | CAP_REACHED_NOT_STABLE | -1.5548306 | — | 2334.7488 |
| results (13).zip | v42_predictive_lr_anneal_development | PREDICTIVE_PPO | 2026 | 262144 | CAP_REACHED_NOT_STABLE | -1.5548306 | — | 2334.7488 |
| results (14)(1).zip | v42_predictive_large_rollout_development | PREDICTIVE_PPO | 2026 | 245760 | OPERATIONAL_PLATEAU | -1.463593 | — | 2263.7414 |
| results (15)(1).zip | v42_predictive_fresh_seed_confirmation_v1 | PREDICTIVE_PPO | 2027 | 245760 | CAP_REACHED_NOT_STABLE | -1.4114473 | — | 4168.2137 |
| results (15)(1).zip | v42_predictive_fresh_seed_confirmation_v1 | PREDICTIVE_PPO | 2028 | 245760 | CAP_REACHED_NOT_STABLE | -1.5053226 | — | 4168.2137 |
| results (16)(1).zip | v42_predictive_entropy_anneal_v1 | PREDICTIVE_PPO | 2028 | 245760 | CAP_REACHED_NOT_STABLE | -1.5154808 | — | 2394.2716 |
| results (16).zip | primary_predictive_gatgru10x3_ppo105d_v1 | — | — | — | REACTIVE_ENGINEERING_SMOKE_COMPLETED | — | — | — |
| results (9)(1).zip | v42_mixed_initial_single_seed | PREDICTIVE_PPO | 2026 | 32768 | TARGET_REACHED | -1.9281165 | -1.9281165 | 542.95054 |
| results (9)(1).zip | v42_mixed_initial_single_seed | REACTIVE_PPO | 2026 | 32768 | TARGET_REACHED | -2.6440656 | -3.1674886 | 542.95054 |
| results(10).zip | v42_fixed_trace_diagnostic | — | 2026 | 32768 | TARGET_REACHED | -2.7249971 | -2.7495975 | 413.68691 |
| results(2).zip | primary_predictive_gatgru10x3_ppo105d_v1 | — | — | — | PREFLIGHT | — | — | — |
| results(20261125-111137).zip | v42_paired_comparison | PREDICTIVE_PPO | 2026 | 32768 | TARGET_REACHED | -2.4740919 | -2.6398181 | 1522.7015 |
| results(20261125-111137).zip | v42_paired_comparison | REACTIVE_PPO | 2026 | 32768 | TARGET_REACHED | -2.6176245 | -2.6716154 | 1522.7015 |
| results(20261125-111137).zip | v42_paired_comparison | PREDICTIVE_PPO | 2027 | 32768 | TARGET_REACHED | -2.7026869 | -2.8354779 | 1522.7015 |
| results(20261125-111137).zip | v42_paired_comparison | REACTIVE_PPO | 2027 | 32768 | TARGET_REACHED | -2.8552148 | -2.9045413 | 1522.7015 |
| results(20261125-111137).zip | v42_paired_comparison | PREDICTIVE_PPO | 2028 | 32768 | TARGET_REACHED | -2.7224237 | -2.8150153 | 1522.7015 |
| results(20261125-111137).zip | v42_paired_comparison | REACTIVE_PPO | 2028 | 32768 | TARGET_REACHED | -2.6085213 | -2.6328978 | 1522.7015 |
| results(20261125-155113).zip | v42_final_limited_simulation | PREDICTIVE_PPO | 2026 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | PERSISTENCE_PPO | 2026 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | REACTIVE_PPO | 2026 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | PREDICTIVE_PPO | 2027 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | PERSISTENCE_PPO | 2027 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | REACTIVE_PPO | 2027 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | PREDICTIVE_PPO | 2028 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | PERSISTENCE_PPO | 2028 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(20261125-155113).zip | v42_final_limited_simulation | REACTIVE_PPO | 2028 | 32768 | TARGET_REACHED | — | — | 1644.2117 |
| results(3).zip | primary_predictive_gatgru10x3_ppo105d_v1 | — | — | — | PREFLIGHT | — | — | — |
| results(4).zip | primary_predictive_gatgru10x3_ppo105d_v1 | — | — | — | TARGET_REACHED | — | — | — |
| results(5).zip | reduced_fast_v2_simulation_study | — | [2026] | — | TARGET_REACHED | — | — | — |
| results(6).zip | reduced_fast_v3_simulation_study | — | [2026] | — | TARGET_REACHED | — | — | — |
| results(7).zip | v3_fresh_predictive_simulation | — | 2026 | 65536 | TARGET_REACHED | -22.036929 | — | 446.66993 |
| results(8).zip | v4_observable_predictive_simulation | — | 2026 | 32768 | TARGET_REACHED | -8.4761233 | — | 393.32309 |
| results(9).zip | v41_reward_scale_diagnostic | — | 2026 | 32768 | TARGET_REACHED | -8.0463264 | — | 333.92052 |


### 12.2. Recomputed convergence and checkpoint integrity

| Archive | seed | steps | mean return | best return | best step | mean range | max case range | min action agreement | plateau | FPS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| results (11)(1).zip | 2026 | 262144 | -1.6113736 | -1.5420175 | 196608 | 0.62291693 | 4.181917 | 0.97291667 | False | 130.55373 |
| results (12)(1).zip | 2026 | 262144 | -1.7011106 | -1.5548306 | 114688 | 0.069923895 | 0.45742528 | 0.98333333 | False | 124.35803 |
| results (13).zip | 2026 | 262144 | -1.7011106 | -1.5548306 | 114688 | 0.069923895 | 0.45742528 | 0.98333333 | False | 124.35803 |
| results (14)(1).zip | 2026 | 245760 | -1.4891407 | -1.463593 | 163840 | 0.023115132 | 0.22439474 | 0.99583333 | True | 118.77385 |
| results (15)(1).zip | 2027 | 245760 | -1.4114473 | -1.4114473 | 245760 | 0.33878785 | 2.1633007 | 0.9875 | False | 128.34573 |
| results (15)(1).zip | 2028 | 245760 | -1.7756608 | -1.5053226 | 196608 | 0.39124199 | 1.6611641 | 0.99166667 | False | 128.15483 |
| results (16)(1).zip | 2028 | 245760 | -1.8434514 | -1.5154808 | 163840 | 0.28850496 | 2.2689243 | 0.99375 | False | 116.23048 |


| Archive | inventory rows | present+hash OK | hash fail | unexpected missing | explicitly pruned |
| --- | --- | --- | --- | --- | --- |
| results (11)(1).zip | 32 | 32 | 0 | 0 | 0 |
| results (12)(1).zip | 32 | 32 | 0 | 0 | 0 |
| results (13).zip | 32 | 32 | 0 | 0 | 0 |
| results (14)(1).zip | 30 | 30 | 0 | 0 | 0 |
| results (15)(1).zip | 60 | 10 | 0 | 0 | 50 |
| results (16)(1).zip | 30 | 5 | 0 | 0 | 25 |


Checkpoint được chủ động xóa theo retention không phải lỗi mất dữ liệu. `latest.zip` và bản copy checkpoint không phải các model độc lập.

| Archive | decisions | invalid | reward max abs residual (V4.2 formula) | applied mask mismatch |
| --- | --- | --- | --- | --- |
| results (11)(1).zip | 480 | 0 | 1.110223e-16 | 0 |
| results (12)(1).zip | 480 | 0 | 1.110223e-16 | 0 |
| results (13).zip | 480 | 0 | 1.110223e-16 | 0 |
| results (14)(1).zip | 480 | 0 | 8.3266727e-17 | 0 |
| results (15)(1).zip | 960 | 0 | 1.110223e-16 | 0 |
| results (16)(1).zip | 480 | 0 | 1.110223e-16 | 0 |
| results(20261125-155113).zip | 12480 | 0 | 1.110223e-16 | 0 |


Tính lại reward từ các cột ledger không phải kiểm định độc lập reward vật lý.

| Archive | seed | buffers | missing-family buffers | >50% one family | mean max share |
| --- | --- | --- | --- | --- | --- |
| results (14)(1).zip | 2026 | 120 | 0 | 0 | 0.33673503 |
| results (15)(1).zip | 2027 | 120 | 0 | 0 | 0.33863932 |
| results (15)(1).zip | 2028 | 120 | 0 | 0 | 0.33950195 |
| results (16)(1).zip | 2028 | 120 | 0 | 0 | 0.33950195 |


### 12.3. Latest comparison episode aggregate (direct CSV)

| Archive | policy | seed | episodes | return | mean bin p95 | mean backlog | terminal backlog | CPU-request core-s | ops | reversals | invalid mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| results (11)(1).zip | PREDICTIVE_PPO | 2026 | 8 | -1.6113736 | 838.09427 | 24.355132 | 19.716294 | 2855.0625 | 15.75 | 12.375 | 0 |
| results (12)(1).zip | PREDICTIVE_PPO | 2026 | 8 | -1.7011106 | 841.5259 | 26.848544 | 18.311216 | 2847.75 | 14.25 | 10.75 | 0 |
| results (13).zip | PREDICTIVE_PPO | 2026 | 8 | -1.7011106 | 841.5259 | 26.848544 | 18.311216 | 2847.75 | 14.25 | 10.75 | 0 |
| results (14)(1).zip | PREDICTIVE_PPO | 2026 | 8 | -1.4891407 | 831.81133 | 12.870983 | 0 | 2929.9687 | 6 | 2.625 | 0 |
| results (15)(1).zip | PREDICTIVE_PPO | 2027 | 8 | -1.4114473 | 833.0303 | 13.523084 | 4.612613 | 2902.5937 | 10.75 | 7.25 | 0 |
| results (15)(1).zip | PREDICTIVE_PPO | 2028 | 8 | -1.7756608 | 846.25747 | 27.41373 | 2.9248707 | 2845.0312 | 5.75 | 2.75 | 0 |
| results (16)(1).zip | PREDICTIVE_PPO | 2028 | 8 | -1.8434514 | 839.26656 | 28.32616 | 4.612613 | 2854.5 | 5.5 | 2.5 | 0 |


### 12.4. Last-five checkpoint range per scenario (direct CSV)

| Archive | seed | family | mode | last return | last5 range |
| --- | --- | --- | --- | --- | --- |
| results (11)(1).zip | 2026 | mmpp | minimum | -0.133 | 0.133 |
| results (11)(1).zip | 2026 | mmpp | recorded | -0.27257895 | 1.0211579 |
| results (11)(1).zip | 2026 | nhpp | minimum | -2.0416836 | 4.181917 |
| results (11)(1).zip | 2026 | nhpp | recorded | -4.8669652 | 1.0674185 |
| results (11)(1).zip | 2026 | onoff | minimum | 0 | 0 |
| results (11)(1).zip | 2026 | onoff | recorded | -0.22381579 | 0.41447368 |
| results (11)(1).zip | 2026 | pareto | minimum | -2.3862108 | 0.15854909 |
| results (11)(1).zip | 2026 | pareto | recorded | -2.9667341 | 0.092583447 |
| results (12)(1).zip | 2026 | mmpp | minimum | -0.0665 | 0.0665 |
| results (12)(1).zip | 2026 | mmpp | recorded | -0.20607895 | 0.0665 |
| results (12)(1).zip | 2026 | nhpp | minimum | -2.1541368 | 0.16822156 |
| results (12)(1).zip | 2026 | nhpp | recorded | -5.0035249 | 0.16595027 |
| results (12)(1).zip | 2026 | onoff | minimum | 0 | 0 |
| results (12)(1).zip | 2026 | onoff | recorded | -0.22381579 | 0 |
| results (12)(1).zip | 2026 | pareto | minimum | -2.8006713 | 0.45742528 |
| results (12)(1).zip | 2026 | pareto | recorded | -3.1541569 | 0.14506751 |
| results (13).zip | 2026 | mmpp | minimum | -0.0665 | 0.0665 |
| results (13).zip | 2026 | mmpp | recorded | -0.20607895 | 0.0665 |
| results (13).zip | 2026 | nhpp | minimum | -2.1541368 | 0.16822156 |
| results (13).zip | 2026 | nhpp | recorded | -5.0035249 | 0.16595027 |
| results (13).zip | 2026 | onoff | minimum | 0 | 0 |
| results (13).zip | 2026 | onoff | recorded | -0.22381579 | 0 |
| results (13).zip | 2026 | pareto | minimum | -2.8006713 | 0.45742528 |
| results (13).zip | 2026 | pareto | recorded | -3.1541569 | 0.14506751 |
| results (14)(1).zip | 2026 | mmpp | minimum | -0.133 | 8.3266727e-17 |
| results (14)(1).zip | 2026 | mmpp | recorded | -0.27257895 | 1.110223e-16 |
| results (14)(1).zip | 2026 | nhpp | minimum | -2.0579473 | 0.039473684 |
| results (14)(1).zip | 2026 | nhpp | recorded | -4.2837057 | 0.22439474 |
| results (14)(1).zip | 2026 | onoff | minimum | 0 | 0 |
| results (14)(1).zip | 2026 | onoff | recorded | -0.24355263 | 0 |
| results (14)(1).zip | 2026 | pareto | minimum | -2.4108304 | 0 |
| results (14)(1).zip | 2026 | pareto | recorded | -2.511511 | 0 |
| results (15)(1).zip | 2027 | mmpp | minimum | -0.0665 | 0 |
| results (15)(1).zip | 2027 | mmpp | recorded | -0.20607895 | 1.110223e-16 |
| results (15)(1).zip | 2027 | nhpp | minimum | -2.1171578 | 0.072617398 |
| results (15)(1).zip | 2027 | nhpp | recorded | -3.5763877 | 2.1633007 |
| results (15)(1).zip | 2027 | onoff | minimum | 0 | 0 |
| results (15)(1).zip | 2027 | onoff | recorded | -0.22381579 | 0 |
| results (15)(1).zip | 2027 | pareto | minimum | -2.3325744 | 0.19568873 |
| results (15)(1).zip | 2027 | pareto | recorded | -2.7690641 | 0.50752844 |
| results (15)(1).zip | 2028 | mmpp | minimum | -0.133 | 8.3266727e-17 |
| results (15)(1).zip | 2028 | mmpp | recorded | -0.27257895 | 1.6653345e-16 |
| results (15)(1).zip | 2028 | nhpp | minimum | -2.0579473 | 0.2323179 |
| results (15)(1).zip | 2028 | nhpp | recorded | -4.8536701 | 0.61311007 |
| results (15)(1).zip | 2028 | onoff | minimum | 0 | 0 |
| results (15)(1).zip | 2028 | onoff | recorded | -0.24355263 | 0.019736842 |
| results (15)(1).zip | 2028 | pareto | minimum | -4.0603189 | 1.6611641 |
| results (15)(1).zip | 2028 | pareto | recorded | -2.5842183 | 1.1471902 |
| results (16)(1).zip | 2028 | mmpp | minimum | -0.133 | 0.0665 |
| results (16)(1).zip | 2028 | mmpp | recorded | -0.27257895 | 0.0665 |
| results (16)(1).zip | 2028 | nhpp | minimum | -2.0776841 | 0.059210526 |
| results (16)(1).zip | 2028 | nhpp | recorded | -4.873407 | 0.019736842 |
| results (16)(1).zip | 2028 | onoff | minimum | 0 | 0 |
| results (16)(1).zip | 2028 | onoff | recorded | -0.22381579 | 0 |
| results (16)(1).zip | 2028 | pareto | minimum | -3.5626897 | 2.2689243 |
| results (16)(1).zip | 2028 | pareto | recorded | -3.6044357 | 1.0926488 |


### 12.5. Duplicate artifact and source integrity

`results (12)(1).zip` vs `results (13).zip`: 57 vs 57 members; identical names and member SHA256 = **True**.


Current notebook: `GATGRU10X3_PPO_V42_CAUSAL_HISTORY_SINGLE_SEED.ipynb`, bytes 118205, SHA256 `b98ac9d2d81840a2218fcd47b746bfe634973a9ab446e0d7be33b8adce49c885`, cell13 SHA `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`. Static Python AST parse of 9 code cells (magics/shell lines replaced with pass): errors none; no integrated Kaggle runtime executed.

| Notebook | bytes | SHA256 | cell13 SHA256 | same current core |
| --- | --- | --- | --- | --- |
| GATGRU10X3_PPO_V42_CAUSAL_HISTORY_SINGLE_SEED.ipynb | 118205 | b98ac9d2d81840a2218fcd47b746bfe634973a9ab446e0d7be33b8adce49c885 | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_ENTROPY_ANNEAL_SINGLE_SEED.ipynb | 110878 | 5be050994aaa8ddd694a42b4a181e2882b0c20b1b0b766d6eba334a3eb585e6d | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_FINAL_MATCHED_MULTISEED.ipynb | 168302 | bca0995440ff92832b6fddeacd75e5e424cefdb4612de0389cfa5d9b11a6831c | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_FRESH_SEED_CONFIRMATION.ipynb | 108086 | 76c3823efeeab2631fbf31ec53d9c6b43087cd281fb6b3528b338003261f5adf | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_LARGE_ROLLOUT_SINGLE_SEED.ipynb | 108851 | 51192e2c4225abe42270c80804c8785e3357957b886b079b05f9111ec731e90f | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_LR_ANNEAL_SINGLE_SEED.ipynb | 107041 | 9132057cd2941c20edcc3fb95a459120ece13550f4a80988f8bbc7b9bb817abb | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |
| GATGRU10X3_PPO_V42_PREDICTIVE_QUALITY_GATE.ipynb | 1387168 | 457bc8a8d15f7ea1ddd324c369a07a70348f2e1d25b81bd76f96280586f4975e | e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a | True |


Frozen checkpoint bytes checked in `THESIS_FINAL_RESEARCH_HANDOFF.zip::THESIS_FINAL_RESEARCH_HANDOFF/01_GATGRU/checkpoint_metadata/final_gatgru_finetuned.pt`: `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`; matches expected: True.


### 12.6. Candidate per-service parameters — extracted from latest calibration

| service | START s | DRAIN s | CPU capacity candidate | CPU request | idle coef | work coef | 1-ready cap ops/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| frontend | 16.353387 | 5 | 0.5 | 0.15 | 0.043807975 | 0.0088080844 | 51.792422 |
| adservice | 25 | 5 | 0.4 | 0.15 | 0.019047623 | 0.00030844072 | 1235.0911 |
| cartservice | 26.579651 | 5 | 0.5 | 0.15 | 0.0018307679 | 0.0029118305 | 171.08456 |
| checkoutservice | 25 | 5 | 0.4 | 0.15 | 0 | 0.00089300994 | 447.92334 |
| currencyservice | 12.063951 | 5 | 0.5 | 0.15 | 0.056975199 | 0.0086363701 | 51.29757 |
| emailservice | 25 | 5 | 0.8 | 0.1 | 0 | 0.00038665744 | 2069.0149 |
| paymentservice | 25 | 5 | 0.4 | 0.15 | 0 | 0.00023732408 | 1685.459 |
| productcatalogservice | 6.4748503 | 5 | 0.5 | 0.15 | 0.007398071 | 0.0038553929 | 127.76958 |
| recommendationservice | 70.240337 | 5 | 1 | 0.15 | 0 | 0.0047414926 | 210.90405 |
| redis-cart | 25 | 5 | 0.1 | 0.07 | 0.0032612722 | 0.00045888848 | 210.81097 |
| shippingservice | 25 | 5 | 0.4 | 0.15 | 0 | 0.00056872627 | 703.32605 |


### 12.7. Coverage and retrieval limits

238 mounted source files inventoried by SHA256; 20 `results*.zip` examined by manifest; 6 historical reports recovered in full text; 159 unique compact handoff report/metadata/table members preserved in appendix (plus 78 duplicate references, 3 large eligible members referenced). 13 distinct DL notebooks inspected for markdown/config declarations. Hash inventory errors: none. Source archive listing is not a guarantee all raw records have been analyzed. No all-chat raw transcript access; old unavailable patches and raw source binaries not reconstructed.


### 12.8. Kiểm chứng bổ sung độc lập từ bảng synthetic evaluation

Đọc trực tiếp `THESIS_FINAL_EXPERIMENTS_HANDOFF.zip/v42_independent_results/episodes.csv` và `action_ledger.csv`: 2080 episode rows, 124800 decisions, 40 trace IDs, 2080 nhóm episode, 60–60 decisions/episode, invalid actions 0, mask mismatches 0, reward arithmetic residual max 1.41e-16, episode ledger-sum residual max 3.55e-15. Đây là audit số học và coverage, không chạy lại policy.

| Scenario | Policy | Mean return (recomputed) |
| --- | --- | ---: |
| frontend_capacity_stress_1p194 | HOLD | -3.7798184229 |
| frontend_capacity_stress_1p194 | MIN_REPLICAS | -2.2545609052 |
| frontend_capacity_stress_1p194 | PERSISTENCE_PPO | -1.6186006564 |
| frontend_capacity_stress_1p194 | PREDICTIVE_CPU | -6.6717212876 |
| frontend_capacity_stress_1p194 | PREDICTIVE_PPO | -1.7344455640 |
| frontend_capacity_stress_1p194 | REACTIVE_CPU | -6.4909235902 |
| frontend_capacity_stress_1p194 | REACTIVE_PPO | -2.4121361860 |
| nominal | HOLD | -4.2687465268 |
| nominal | MIN_REPLICAS | -2.2669844370 |
| nominal | PERSISTENCE_PPO | -2.0854937941 |
| nominal | PREDICTIVE_CPU | -6.6764270646 |
| nominal | PREDICTIVE_PPO | -2.0421929255 |
| nominal | REACTIVE_CPU | -6.4953826567 |
| nominal | REACTIVE_PPO | -2.4531054805 |

Kiểm tra manifest SHA256 có schema `files` dạng list đọc được:

| Handoff | Số entries | Khớp hash/size | Lỗi |
| --- | ---: | ---: | --- |
| THESIS_FINAL_EXPERIMENTS_HANDOFF.zip | 35 | 35 | 0 |
| THESIS_FINAL_ENV_EVIDENCE_HANDOFF.zip | 159 | 159 | 0 |

## 13. Chốt bàn giao

Giữ báo cáo này làm current master; cập nhật append-only mỗi experiment với date/experiment ID, exact config/source/data hashes, hypothesis, what changed and unchanged, predeclared gates, results including failure, interpretation and next decision. Keep original artifacts external; never overwrite failed runs. Next action is ONLY review/run Causal History 225D on Kaggle and receive its result ZIP. DL frozen, base dynamics unchanged, no baseline and no cluster mutation.

**End of current research state — 26/11/2026.**


---

# 14. Research record — cập nhật kỳ 5/5, ngày 26/11/2026, sau E10

## 14.1. Phạm vi và quy ước

Phần này cập nhật trạng thái nghiên cứu sau phần 13 (mốc trước E07); không xóa các kết quả lịch sử. Từ kỳ này dùng experiment IDs, mô tả cấu hình, population, kết quả và giới hạn ngay trong nội dung; tên artifact cũ chỉ là provenance, không phải điều kiện để hiểu kết luận. Các kết quả được phân loại [A] nếu có đối chiếu trực tiếp trong kỳ hoặc kiểm tra thực nghiệm được ghi nhận, [H] nếu kế thừa từ nhật ký phân tích đã có, [G] giả thuyết, [P] kế hoạch, [X] hạn chế. Không chuyển raw PPO training outputs vào repository. Research coordinator giữ phân tích training; Codex khai thác repo và evidence vật lý. Không claim đã tái chạy mọi phép thử ở kỳ cập nhật này.

## 14.2. Protocol chung của E07–E09

Frozen GAT–GRU 10+3, D1 TRAIN 11 runs, Reduced V4.2 mixed initial, 10s bin, 30s control interval, 180s warmup, 60 decisions, cooldown 90s, 18 physical pods gồm redis-cart, 10 service controllable, Discrete(21), reward QoS/resource/churn weights 0.8/0.2/0.02 (churn per operation = 0.002). PPO fresh seed 2028, 245760 steps, n_steps=2048, n_envs=1, batch=64, epochs=5, gamma=.99, GAE=.95, clip=.2, entropy=.005, target KL=.03, grad norm=.5; LR 3e-4 đến 3e-5, decay 65536–196608 theo absolute chunks, floor sau đó. Latest fixed-budget checkpoint; 5 snapshots, mean range <= max(.1,.05*abs(median mean)), per-case range <=.25, adjacent fixed-probe agreement >=90%; earliest eligibility 237568. Operational plateau không phải optimality hay mathematical convergence. [A] Source ReducedCore E08/E09 SHA256 e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a (đối chiếu code cell); calibration raw SHA dce5a6217a45d266e50491609b24728fdc38922252cb81bdde72c89477045249, khớp reference calibration trong evidence handoff cũ; DL SHA 7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c (expected). E09 manifest xác nhận scientific_go=false, deployable=false, sealed_test_accessed=false, previous_ppo_checkpoint_loaded=false, baseline_execution=false.

## 14.3. E07 — Causal History 225D

[H] Hypothesis: current 105D summaries and forecasts may not retain control-relevant temporal information. Add 120 dimensions: six 30s windows x ten controlled services x CPU/RPS, oldest-to-newest, use same 18 completed node history bins; log1p(mean/TRAIN scale). No hidden backlog, future arrivals, hard-coded bottleneck or changed dynamics/reward. Return best -1.4617, latest -1.58844; mean range .007424, max-case .029697, agreement .995833; plateau PASS. Runtime 40m36s. Eight known cases, 480 decisions.
| Case | Return | Terminal backlog | Ops | Reversals |
|---|---:|---:|---:|---:|
| MMPP minimum | -.1330 | 0 | 4 | 2 |
| MMPP recorded | -.2726 | 0 | 8 | 3 |
| NHPP minimum | -2.1745 | 52.32 | 13 | 11 |
| NHPP recorded | -5.2496 | 52.32 | 16 | 10 |
| ON/OFF minimum | 0 | 0 | 0 | 0 |
| ON/OFF recorded | -.2238 | 0 | 5 | 0 |
| Pareto minimum | -2.3689 | 23.40 | 40 | 38 |
| Pareto recorded | -2.2852 | 0 | 42 | 37 |
Mean latency proxy 842.28ms, mean backlog 22.56, terminal backlog 16, CPU-request core-seconds 2855.16, ops 16/ep, reversals 12.625/ep. Pareto total 82 ops, 75 reversals, 74 at 90s. Pareto minimum exact cycle 10 repeats: UP frontend, UP currency, HOLD, DOWN frontend, DOWN currency, HOLD, each 30s. Counterfactual keep first 36 actions then HOLD: return -2.3689 -> -1.8881, ops40->24, core-seconds3021->2907, mean backlog22.42->23.63, terminal23.40 unchanged, latency1278.38->1287.28ms. Cycle 8 HOLD versus original 180s: return -.133->0, zero backlog both, cost302.1->273.6, ops4->0. [X] Open-loop intervention on known trajectory, not optimized deployable controller. [G] Temporal context supports stability, but converged limit-cycle behavior remains underoptimized; reward already favors avoiding some redundant actions.

## 14.4. E08 — Native Trace Diversity

[H] D1 7 PPO fit executions have only 4 unique arrival realizations (one per family, workload seed 7600); executions within family vary scaling configurations not arrivals. Rollout family diversity was solved, within-family diversity was not. Generate 32 fresh TRAIN realizations/family from native generators at same D1 parameters (MMPP multiplier .5, NHPP .75, ON/OFF 1.25, Pareto 2.464942), seeds 930001..930032; one original +32 per family =132 fit traces; 8 new dev/family, seeds 940001..940008, 32 total, both initial modes =64 episodes. No old arbitrary 80–120% count augmentation. Original generator source hash differs from historical collection; 11/11 event/bin count reconstruction matched, not source identity. All synthetic traces are modeled workload, not physical evidence. E08 reused 225D and all hyperparameters. 4096 episodes; 126 used recorded realizations; all128 generated fit traces used; no synthetic dev in training. 120 rollout buffers all families.
Best -1.5876, latest -2.0420, mean range .1441, max-case .7623, agreement .9771; plateau FAIL. Runtime ~33m. Known-case latency848.02ms, mean backlog31.44, terminal2.92, resource2860.13, ops14.625, reversals11.25. NHPP minimum -4.939337 vs E07 -2.174504. Pareto81 ops,74 reversals,72 at90s.
[X] Post-training crash due base Environment admission only allowing identity membership in TRAIN_BANK + DEV_BANK, not new synthetic bank. All5 retained checkpoints intact. Recovered64 synthetic episodes with direct PyTorch inference and original dynamics; known-case 480/480 action parity. No retrain, official SB3 rerun not done in recovery. Fix admission explicit allowed synthetic dev, reject wrong-family and train-only items, test all paths before train, persist training results before evaluation.
| 64 synthetic dev episodes (paired) | E07 | E08 |
|---|---:|---:|
| Mean return | -1.158450 | -1.143691 |
| Mean backlog |14.2489|11.9689|
| Terminal backlog |4.6409|4.9957|
| Latency proxy ms|829.61|829.01|
| CPU-request core-sec|2849.94|2868.96|
| Ops/episode|15.281|15.344|
| Reversals/episode|12.063|11.219|
| MMPP return|-.103039|-.129533|
| NHPP return|-1.892123|-1.642056|
| ON/OFF return|-.115769|-.115769|
| Pareto return|-2.522868|-2.687408|
E08 wins14, ties28, loses22/64; NHPP improves14/16; Pareto worsens16/16. Diversity partly supported, not a cure. Dev bank now viewed, not final TEST. Candidate Pareto mean offered48.87–50.80 ops/s, p95 53.57–57.43 vs minimum modeled capacity51.30. From conservation, among 944 intervals/family excluding initial decisions, offered > completed counts 0 MMPP,20 NHPP,2 ON/OFF,265 Pareto; gap up to22.71 ops/s. [G] sampled completed RPS can hide offered demand.

## 14.5. E09-R1 — Causal Client Flow 227D

[A/H] Add only 2 causal modeled client flow values, previous 30s start and successful completion rate, log1p(rate/37.8 D1 FIT median start rate); not hidden backlog. Live equivalent counters not validated; no assumption about true HTTP/Jaeger semantics. Fix E08 admission; add diagnostics per 2048 update and 8192 checkpoint (family/initial-case KPIs, actual reward components, action statistics, 21 probabilities, masks, resource/queue diagnostics not observed by policy); synthetic panel every32768 plus final; 64 full synthetic dev episodes. No baseline. No reversal penalty separate from churn. 245760 steps, 4096 episodes,120 PPO updates,23040 action probability records,5 retained checkpoints hash checks,0 invalid/argmax mismatch, reward decomposition residual <=2.22e-16, ~37m26s. Manifest source/calibration matches E08 core; latest checkpoint selected at fixed budget, best development step57344. Best -1.9359 latest -2.0160; mean range .0945, max-case .5754, plateau FAIL. Last24 update mean KL .001195, clip fraction .010913, explained variance .988289, entropy loss -.180880; final .001005/.015039/.989528/-.165752. Only KL>.02 at30720/49152; EV<.85 concentrated early; these diagnostics don't prove optimization optimality.
| Case | Latest return | Range last5 |
|---|---:|---:|
| MMPP min | -.172474 | 0 |
| MMPP rec | -.312053 | 0 |
| NHPP min | -5.29305 | .0346 |
| NHPP rec | -5.472808 | .5754 |
| ON/OFF min | 0 | 0 |
| ON/OFF rec | -.223816 | 0 |
| Pareto min | -2.368854 | .5294 |
| Pareto rec | -2.285182 | .2719 |
NHPP ~66.75% known-case penalty. Synthetic 64 episodes mean return -1.1481, backlog11.1116, terminal10.3522, core-sec2878.08, ops15.906, reversals11.391. Family returns MMPP -.183431, NHPP -1.734915, ON/OFF -.115769, Pareto -2.558423. E09 Pareto improves15/16 vs E08 but NHPP worsens13/16. Pareto reward components average QoS -1.196451, resource -1.280222, churn -.08175 (~3.2% of total). Pareto HOLD31.88%, UP33.23%, DOWN34.90%, reversals37.38/ep. Six of eight Pareto min traces repeat 180s cycle throughout episode; chosen action probabilities ~87.7–96.6%. E09 adds complexity without clear net benefit: **not promoted**. Revert candidate observation to 225D, keep native workload diversity; no final protocol/policy frozen.

## 14.6. E10 — structural diagnostics (no training)

[A/H] Replayed 64 E09 synthetic episodes with frozen source; per-step reward residual4.44e-16, source core hash matches. No new policy, no PPO training or reward/dynamics changes, no TEST. E10-A: 160 nonoverlapping Pareto windows of 180s (16 episodes*10), compare same state/arrivals original six actions vs six HOLDs. HOLD improves73/160; 61 also same final desired/ready/physical and no terminal backlog increase; 23 also no worse mean backlog/latency proxy. [X] cooldown/history can differ; not full-state dominance or causality. E10-B: 468 feasible adjacent actions on distinct services coalesced into earlier same-step dispatch with conservative physical budget, same operations/order, churn per executed operation. Open-loop, knows original action sequence, no real concurrent lifecycle validation.
| Family | Sequential | Coalesced |
|---|---:|---:|
| MMPP | -.1834 | -.1662 |
| NHPP | -1.7349 | -1.7258 |
| ON/OFF | -.1158 | -.0960 |
| Pareto | -2.5584 | -2.3290 |
Pareto 15/16 improve; penalty reduction8.97%, backlog27.95->22.73 (-18.69%). This supports joint-action relevance in candidate simulator, not a proof joint PPO will learn better or real-cluster benefit. Distinguish policy-underoptimization from single-action constraint. Do not force HOLD, increase reversal penalty or restrict to two bottleneck services.

## 14.7. E11 — next structural research gate (planned, not executed)

[P] No new PPO run, no DL retrain, no baseline comparison, no active scaling. Determine all-service capacity/support and simultaneous lifecycle evidence; exact current core from matching source SHA, independent of older RequestQueue v6. Use raw existing D1/D2/pilot/D3 non-sealed evidence, existing audits and prior unexecuted frontend protocol; do not require recent Kaggle outputs in repo. Full unconstrained joint domain 3^10=59049, safety filters and resource coupling; no independent per-service mask assumed sufficient, no post-sampling clipping disguised as valid action. All ten controllable, Redis fixed. Separate simulation mathematical/admission feasibility, measurement fidelity, and real deployment. Explicit decisions GO/CONDITIONAL GO/NO-GO/BLOCKED, missing evidence and smallest additional protocol if necessary. No live mutation or load generation without explicit authorization. E11 agent collects decision-relevant source/evidence, reproducible tables and standalone admission tests, one verified ZIP, reports Vietnamese. If physical evidence still missing, limited-sim joint analysis may be legitimate if explicitly scoped; it is not deployment authorization. 
Current blockers: global-min capacity candidate assumption, incomplete action response evidence (145 strata historical matrix no fully identified causal effect), CPU forecast-domain gap, latency fidelity, near-capacity Pareto, lack of verified live history. D3 recommendationservice matched UP/HOLD not direct frontend/currency or joint evidence. Prior frontend eight-run protocol not executed. 
Current decision: pause PPO training, no more feature/optimizer tuning without new evidence. Only next E11 audit; consider joint representation after decision, and freeze training protocol before matched baselines. User requested every five messages append report, no dependence on external file names for reasoning; retain raw sources separately for audit. No local model training, Kaggle fresh training only when authorized by research decision. 


# 15. Cập nhật R3 — E11 đến E14 (26/11/2026)

## 15.1. E11 — Structural validation và thay đổi phạm vi
[A/H] E11 đầu do Codex thực hiện: 29/29 hashes được kiểm tra ở lượt trước; 11/12 workstreams PARTIAL, 1 BLOCKED. Fixture duyệt 59.049 vectors × 7 states = 413.343, không phải transaction ReducedCore. Panel D1 TRAIN 11 runs, 2.310 rows; model-estimated capacity cho 11 services, không empirical saturation. E11 bổ sung tại supervisor: tái hiện 3.840/3.840 E09 decisions, reward residual 4.44e-16, masks khớp; 35 stable decision states × 59.049 vectors = 2.066.715 kiểm tra; 41.856 individually feasible, 20.086 joint feasible, 21.770 vi phạm physical budget; forward/reverse execution của 20.086 vectors khớp desired/ready/physical/cooldown/transition set, 223 comparisons bước 30s. [X] Không kiểm hết hoán vị, atomic rollback, pending/terminating boundary, placement. Không chứng minh cluster. D1 mean CPU/limit currency 45.36%, frontend 36.63%; max 98.93% và 91.58%; mean throttle 6.98% và 2.91%. CPU/throttle chỉ hỗ trợ candidate bottleneck.
**Quyết định do user chỉ định:** hệ thống nhỏ, không triển khai 3^10, giữ Discrete(21) cho 10 services. Codex không thể truy cập hạ tầng; chỉ offline repository, không SSH/kubectl, không load mới. Các yêu cầu joint và cluster preflight cũ bị thay thế.

## 15.2. E11-O — Offline environment completion
[A/H] Kết quả Codex và kiểm tra supervisor trước: 44/44 hashes, 80 episode, 4.800 decision rows tái lập; reward residual 1.67e-15 theo kiểm tra supervisor. CPU refit 11 services được tái chạy. Original HOLD mean -4.939632, cycle180 -4.661889, cycle tốt hơn ở 4/8 trace/reset. Lịch cố định, không phải learned policy. Prototype sửa quadrature queue wait: mean delta return -.003549, max |delta| .021781, throughput/backlog/replicas không đổi. Không promote; không chứng minh nguyên nhân oscillation.
CPU fit demand frontend .008463, currency .008241 core/(client op/s), R² .8065/.7288; max throttle .5802/.5458, Redis max .8727; không suy dominance độc quyền. Max observed throughput ≠ saturation. D3 matched recommendationservice UP/HOLD: Ready=2 snapshot đầu 312.953232s, snapshot trước 309.780392s; không là exact Pod Ready timestamp. Post-ready p95 DiD +1.918722ms; transition DiD -13.704072ms; n=1 pair, descriptive. D1 33 observed changes, D2 24 before/after windows; workload không cố định, chưa xác định causal effects.
Quyết định giữ Reduced V4.2, single fluid queue, three lifecycle populations, physical cost, original reward/cooldown. Không promote CPU refit như true capacity hoặc quadrature patch. No more broad audits.

## 15.3. E11-S — Capacity sensitivity
[A/H] Chín model coefficient sets: original V4.2, full refit 7 PPO FIT runs, 7 leave-one-run-out refits. Mỗi set giữ nguyên workload/dynamics/reward, 5 fixed schedules × 8 trace/reset cases = 360 episodes, 21.600 decisions. Modeled one-replica capacity (ops/s): frontend original 51.7924, refit 53.5552, LOO range 51.2028–58.2996; currency original 51.2976, refit 53.0809, LOO 48.1097–56.8659. 4/7 LOO frontend bottleneck; 3/7 currency. Pareto mean load 48.87–50.80 ops/s, near capacity. These are sensitivity ranges, not empirical confidence intervals.
| Pareto minimum parameter set | HOLD return | cycle180 return |
|---|---:|---:|
| Original | -4.0603 | -2.3689 |
| Full refit | -.9758 | -1.7687 |
| Lowest capacity LOO | -127.8302 | -4.1497 |
| Highest capacity LOO | -.0784 | -1.3994 |
Lowest capacity HOLD terminal backlog ~3475 client equivalents. Across 9 sets best mean of five schedules: HOLD 6, cycle 2, currency UP then HOLD 1. Not baseline policy or proof real-world gain. CPU coefficient changes alter modeled capacity, CPU observations and latency pressure terms jointly; not an isolated manipulation of scalar capacity. Ranking sensitivity motivates E12, not automatic coefficient replacement.

## 15.4. E12 — Checkpoint-only robustness, no training
[A/H] 3 checkpoints E07/E08/E09 × 9 scenarios × 16 cases = 432 episodes, 25.920 decisions. Panel: four known D1 development traces + first synthetic development seed 940001 per family; two initial modes, 60 decisions each. 1.920 parity decisions, probability max residual 8.34e-7, invalid 0. 720 fixed schedule diagnostics (5×144), retrospective oracle not controller. E07 same action sequence on each corresponding Pareto case across all scenarios; E08 nominal action agreement 84.91%, E09 96.06%. Pareto exact period-six episodes E07 18/36, E08 13/36, E09 16/36. Mean Pareto reversals 37.50/37.1111/37.3056. Best retrospective schedule beats respective PPO 17/36,20/36,17/36 Pareto cases. Current 21 actions sufficient to admit better schedules; no reason to expand to 59049. E12 was development diagnostic, not held-out final evaluation.
## 15.5. E13 — Capacity ensemble training, exact protocol and results
[A] Directly opened current training archive and recomputed tables; latest checkpoint SHA matched, retained hashes 5/5. 225D, Discrete(21), seed2028, frozen source core SHA `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`; source calibration SHA `dce5a6217a45d266e50491609b24728fdc38922252cb81bdde72c89477045249`. No prior PPO checkpoint or results loaded (manifest). SB3/SB3-contrib 2.9.2, torch 2.11 CPU. PPO n_envs1, rollout2048, batch64, epochs5, MLP128×128, gamma .99, GAE .95, clip .2, entropy .005, max_grad_norm .5, target KL .03. Absolute LR3e-4 through65536; linear to3e-5 at196608 then floor. Fixed245760 steps; latest selection; checkpoints every8192; 5 retained. 4096 episodes; all128 synthetic fit traces used; 135 trace IDs including seven recorded fit run IDs with four unique original realizations. Nine coefficient scenarios selected uniformly at reset with separate RNG seed sequence [chosen,130013]; remain fixed in episode. Scenario ID not observed. Frozen original equations, all other parameters unchanged.

### 15.5.1. Parameter ensemble coefficients (idle cores per ready replica; work core-seconds per client-equivalent operation)

Service order: frontend, adservice, cartservice, checkoutservice, currencyservice, emailservice, paymentservice, productcatalogservice, recommendationservice, redis-cart, shippingservice. Nine sets use exact vectors below. Original is nominal; refit_all fits all 7 FIT runs; leave_one_out_<id> omits that run. Physical capacity remains model-derived.

```json
{
  "original": [
    [
      0.04380797532290308,
      0.00880808444735227
    ],
    [
      0.019047623496906807,
      0.00030844072287473343
    ],
    [
      0.001830767865609041,
      0.002911830485383741
    ],
    [
      0.0,
      0.0008930099437889757
    ],
    [
      0.05697519868825019,
      0.008636370052501972
    ],
    [
      0.0,
      0.0003866574445537566
    ],
    [
      0.0,
      0.00023732407983558649
    ],
    [
      0.00739807100088399,
      0.0038553929115636228
    ],
    [
      0.0,
      0.004741492566122022
    ],
    [
      0.0032612721954659515,
      0.0004588884843968749
    ],
    [
      0.0,
      0.0005687262678544732
    ]
  ],
  "refit_all": [
    [
      0.0467657108564677,
      0.0084629435237356
    ],
    [
      0.0184429441950625,
      0.0003145870188718
    ],
    [
      0.0045031569117775,
      0.0027565574139308
    ],
    [
      0.0,
      0.0008760915354203
    ],
    [
      0.0625617694409836,
      0.0082409772185078
    ],
    [
      0.0,
      0.0003803954322495
    ],
    [
      0.0,
      0.0002325938794034
    ],
    [
      0.0106500495082619,
      0.0036338886189267
    ],
    [
      0.0,
      0.0046594877206034
    ],
    [
      0.0043868180968825,
      0.0004311166681046
    ],
    [
      0.0,
      0.0005592350154119
    ]
  ],
  "leave_one_out_0be3821898ff1bf27850": [
    [
      0.0459630155727174,
      0.0085621508096667
    ],
    [
      0.0167969256715348,
      0.0003194800389213
    ],
    [
      0.0050423813639521,
      0.0027737887732076
    ],
    [
      0.0,
      0.0009222325280708
    ],
    [
      0.0596320413468991,
      0.0083020912488599
    ],
    [
      0.0,
      0.0004012919673652
    ],
    [
      0.0,
      0.0002473584566829
    ],
    [
      0.0100268639212569,
      0.0036603352786561
    ],
    [
      0.0,
      0.0047454187380727
    ],
    [
      0.005061864275313,
      0.0004313221064923
    ],
    [
      0.0,
      0.0005828702191994
    ]
  ],
  "leave_one_out_1dd565e9b789d6b6cb22": [
    [
      0.0396477335550397,
      0.0089907612225825
    ],
    [
      0.0213179331041304,
      0.0001846850665844
    ],
    [
      0.0041869354324039,
      0.0028485027474207
    ],
    [
      0.0,
      0.0009888791060636
    ],
    [
      0.0647557814392024,
      0.0080832524452569
    ],
    [
      0.0,
      0.0004201268390498
    ],
    [
      0.0,
      0.000260049162202
    ],
    [
      0.0109119838876738,
      0.0037399574123404
    ],
    [
      0.0,
      0.0048481516923875
    ],
    [
      0.0035350511212816,
      0.0004665984040018
    ],
    [
      0.0,
      0.0006015861917054
    ]
  ],
  "leave_one_out_294e916740b8975d3498": [
    [
      0.0458536833189463,
      0.0085112651460458
    ],
    [
      0.0144346884778716,
      0.0005324116488493
    ],
    [
      0.0059062817383662,
      0.0025390541517767
    ],
    [
      0.0,
      0.0006745526121669
    ],
    [
      0.0608068363338592,
      0.0084142452814381
    ],
    [
      0.0,
      0.0002956770528164
    ],
    [
      0.0,
      0.000169907392728
    ],
    [
      0.0061872273184537,
      0.003748745541959
    ],
    [
      0.0,
      0.0042152581273889
    ],
    [
      0.004887759589851,
      0.000395702428503
    ],
    [
      0.0,
      0.0004722812638955
    ]
  ],
  "leave_one_out_2f99bf4a758a62afec6e": [
    [
      0.0636294934797968,
      0.007484969462986
    ],
    [
      0.0260899101350787,
      0.0001358091364463
    ],
    [
      0.0061152278415343,
      0.0026947997009904
    ],
    [
      0.0,
      0.0009026055923823
    ],
    [
      0.0849591334869584,
      0.007298595066543
    ],
    [
      0.0,
      0.0003876863423671
    ],
    [
      0.0,
      0.0002385369540792
    ],
    [
      0.0160150296894187,
      0.0034319734102434
    ],
    [
      0.0,
      0.0047095214660136
    ],
    [
      0.0036768071280837,
      0.0004482878520018
    ],
    [
      0.0,
      0.0005691209168935
    ]
  ],
  "leave_one_out_36a2426ee8d787dc2ae3": [
    [
      0.0486293925969728,
      0.0082678692812637
    ],
    [
      0.0217052359927663,
      0.0001648588591512
    ],
    [
      0.0041595765022165,
      0.0028469621477164
    ],
    [
      0.0,
      0.000991236265024
    ],
    [
      0.0664495859429734,
      0.0078348359070808
    ],
    [
      0.0,
      0.0004202531192219
    ],
    [
      0.0,
      0.0002605054069239
    ],
    [
      0.0110000974441345,
      0.0037422300752365
    ],
    [
      0.0,
      0.0048754121090079
    ],
    [
      0.0034527578375782,
      0.0004711219021794
    ],
    [
      0.0,
      0.0006045873062911
    ]
  ],
  "leave_one_out_37bac30acf5e38fa82af": [
    [
      0.0460197740647704,
      0.0085690333867142
    ],
    [
      0.0139461099908784,
      0.0005577405308942
    ],
    [
      0.0054506054044818,
      0.0026025925906808
    ],
    [
      0.0,
      0.0006701661418927
    ],
    [
      0.0479013113170649,
      0.0093972456015093
    ],
    [
      0.0,
      0.0003193780208829
    ],
    [
      0.0,
      0.0001923011841783
    ],
    [
      0.0126172271339352,
      0.0033137147609642
    ],
    [
      0.0,
      0.0043755379702514
    ],
    [
      0.0056063109062435,
      0.0003554536401158
    ],
    [
      0.0,
      0.0004733874007461
    ]
  ],
  "leave_one_out_757704ff4222a6ff69c2": [
    [
      0.0430325244196226,
      0.0085765883305989
    ],
    [
      0.016028696726235,
      0.0003217151224559
    ],
    [
      0.0019692711607177,
      0.0028948693462921
    ],
    [
      0.0,
      0.0009306756141886
    ],
    [
      0.0571151091336577,
      0.0083054383576822
    ],
    [
      0.0,
      0.0003997847798773
    ],
    [
      0.0,
      0.0002462857644433
    ],
    [
      0.010370479775573,
      0.0036581779621009
    ],
    [
      0.0,
      0.0047533746860596
    ],
    [
      0.0047053576956598,
      0.0004338355886582
    ],
    [
      0.0,
      0.0005884963141986
    ]
  ]
}
```

Training episode count by scenario: original: 500, leave_one_out_37bac30acf5e38fa82af: 467, refit_all: 457, leave_one_out_0be3821898ff1bf27850: 453, leave_one_out_36a2426ee8d787dc2ae3: 453, leave_one_out_294e916740b8975d3498: 447, leave_one_out_1dd565e9b789d6b6cb22: 444, leave_one_out_757704ff4222a6ff69c2: 441, leave_one_out_2f99bf4a758a62afec6e: 434. All 9 used. 120 PPO updates; 30 snapshots; 30,720 probability rows, max probability sum residual 2.22077e-7, max masked probability 0, argmax disagreement 0, invalid 0, max reward decomposition residual 2.22e-16. 8 known, 64 nominal synthetic, 144 robustness episodes; 144 includes 16 nominal cases reused, not additional independent cases. 2699.201448 seconds elapsed (~45min). 

### 15.5.2. Convergence and final known cases

Plateau FAIL: last-five means -2.433281,-2.448289,-2.445114,-2.273377,-2.152549. Best equals latest (245760). Mean range .295740 > .121664, max case range 1.958923 > .25, agreement .977083 >= .90. Last 24 updates mean KL .001737, clip .014518, explained variance .966623, entropy loss -.248062; last update .001974/.026562/.969621/-.219582. Diagnostics show no clear exploding updates; do not prove optimality. Known mean backlog34.146174, terminal0, latency proxy848.857804, cost2854.3125, ops13, rev9.375. Nominal return worse than E08 (-2.0420), final stability worse, but return improved late. Do not label mathematically converged.

| Family | Initial | Return | Mean backlog | Terminal backlog | Reversals | Last5 range |
|---|---|---:|---:|---:|---:|---:|
| mmpp | recorded | -0.312053 | 0.000000 | 0.000000 | 3 | 0.000000 |
| mmpp | minimum | -0.172474 | 0.000000 | 0.000000 | 2 | 0.000000 |
| nhpp | recorded | -5.457949 | 95.478803 | 0.000000 | 5 | 0.587534 |
| nhpp | minimum | -5.258454 | 95.478803 | 0.000000 | 6 | 0.584844 |
| onoff | recorded | -0.243553 | 0.000000 | 0.000000 | 0 | 0.019737 |
| onoff | minimum | 0.000000 | 0.000000 | 0.000000 | 0 | 0.000000 |
| pareto | recorded | -2.375994 | 28.414514 | 0.000000 | 29 | 1.958923 |
| pareto | minimum | -3.399912 | 53.797275 | 0.000000 | 30 | 0.778558 |

### 15.5.3. Matched E12/E13 robustness comparison

| Policy | Return | Worst configuration return | Backlog | Terminal | Cost core-s | Operations | Reversals |
|---|---:|---:|---:|---:|---:|---:|---:|
| E07 | -1.363009 | -4.292926 | 19.029601 | 4.317410 | 2848.031250 | 14.944444 | 11.673611 |
| E08 | -1.334279 | -3.272046 | 17.101163 | 2.646353 | 2859.583333 | 14.583333 | 11.006944 |
| E09 | -1.376575 | -3.396728 | 17.321049 | 3.167734 | 2866.432292 | 14.951389 | 11.111111 |
| E13 | -1.245539 | -2.771398 | 16.848479 | 1.588442 | 2842.411458 | 11.909722 | 8.500000 |

E13 matched with E08 144/144 by scenario/trace/family/mode, wins46 ties57 losses41, mean delta +.088740. E07 wins42 ties45 losses57, delta +.117470; E09 wins51 ties64 losses29, delta +.131036. Paired cases are correlated; do not infer independent sample size or p-value. E13 vs E08: penalty reduction6.65%, worst configuration penalty reduction15.3%, terminal backlog reduction40%, reversals reduction22.8%. Pareto E13 26.8611 reversals vs E08 37.1111, exact period-six 0/36 vs 13/36, not elimination of all oscillation. NHPP delta +.110533, Pareto +.254458, MMPP -.005097, ON/OFF -.004934. One training seed, no proof of superiority across seeds.

| Scenario | Mean return | Mean backlog | Terminal | Reversals |
|---|---:|---:|---:|---:|
| leave_one_out_0be3821898ff1bf27850 | -0.959284 | 11.173576 | 0.743064 | 7.812500 |
| leave_one_out_1dd565e9b789d6b6cb22 | -1.551371 | 25.525433 | 3.193493 | 5.812500 |
| leave_one_out_294e916740b8975d3498 | -1.254477 | 15.304037 | 1.801356 | 10.937500 |
| leave_one_out_2f99bf4a758a62afec6e | -0.552173 | 1.539865 | 0.000000 | 8.812500 |
| leave_one_out_36a2426ee8d787dc2ae3 | -0.683605 | 5.675696 | 0.000000 | 6.937500 |
| leave_one_out_37bac30acf5e38fa82af | -2.771398 | 48.834456 | 5.328939 | 10.375000 |
| leave_one_out_757704ff4222a6ff69c2 | -0.909190 | 10.114375 | 0.390976 | 7.812500 |
| original | -1.522213 | 22.225792 | 2.838152 | 8.687500 |
| refit_all | -1.006143 | 11.243079 | 0.000000 | 9.312500 |

### 15.5.4. Nominal synthetic development

64 episodes; mean return -1.089888, mean backlog12.365597, terminal5.733988, latency proxy827.284129, cost2853.550781, ops13.21875, rev9.359375. E08 nominal synthetic -1.143691, backlog11.968927, terminal4.995694, cost2868.960937, ops15.34375, rev11.21875. E13 improves aggregate reward/cost/churn, but slightly higher mean/terminal backlog. Pareto nominal synthetic terminal22.93595 and mean backlog31.99629; do not claim no QoS trade-off. 

| Family | Return | Mean backlog | Terminal | Reversals |
|---|---:|---:|---:|---:|
| mmpp | -0.175252 | 0.000000 | 0.000000 | 2.312500 |
| nhpp | -1.610515 | 17.374878 | 0.000000 | 6.375000 |
| onoff | -0.118236 | 0.091218 | 0.000000 | 0.000000 |
| pareto | -2.455550 | 31.996294 | 22.935954 | 28.750000 |


## 15.6. E14 — fixed-protocol confirmation [P]
Stop exploratory changes. Prepare two fresh seeds 2026/2027, same E13 protocol at 245760 each, no reuse seed2028 checkpoint or outputs for training, no baseline run. All nine coefficient sets, native 132 arrival realizations, original calibration and reward, 225D. Per seed 8 known +64 synthetic +144 robustness (16 nominal reused). Retain five checkpoints, full diagnostics, per-seed result scoping and group keys. Total 491520 new training steps if both run. Estimated 2×45min, not guaranteed. Code compiled, notebook schema validated; exact core and sampler/classes preserved; per-seed bookkeeping fixture tested with duplicated E13 rows, no official end-to-end SB3 run locally. Preflight on Kaggle mandatory. Report all three seeds including E13 2028; no selection by best returns. If plateau fails, report failure honestly; no more PPO tuning to pass. Consider fixed-budget simulation evaluation only with clearly disclosed limitations and fair matched baselines; not authorization for deployment. Three seeds are limited; use seed-level reporting and matched cases, no claim 144 independent training replicates.
Literature supporting method: Agarwal et al., *Deep Reinforcement Learning at the Edge of the Statistical Precipice*, NeurIPS 2021, https://proceedings.neurips.cc/paper_files/paper/2021/hash/f514cec81cb148559cf475e7426eed5e-Abstract.html ; Patterson et al., *Empirical Design in Reinforcement Learning*, JMLR 25(318), 2024, https://www.jmlr.org/papers/v25/23-0183.html . These support uncertainty-aware matched evaluation, not a claim that E13 has converged.
[X] Scientific/live GO still false: empirical saturation, causal action-response, real 225D sensor parity, native HPA and real cluster evaluation remain unresolved; p95 proxy not true end-to-end p95. Final locked evaluation bank not opened. No additional audit, cluster access or data collection requested from Codex at this stage.


---

# 16. Research record R4 — E14, E15-D0, E15-D1-R1

## 16.1. E14 evidence và thay đổi workflow

[A/H] Dưới đây là toàn bộ hồ sơ evidence E14 được tạo ngay sau E14. Các đề xuất E15 fixed-budget/multi-seed trong hồ sơ đó là lịch sử, đã bị thay thế bởi yêu cầu user: phát triển một seed, baseline một seed khi quality đủ, rồi mới multi-seed. Không tuyên bố convergence. R3 chứa toàn bộ metrics collection, DL ablations, env versions và PPO iterations trước E14; không dùng v11.9 để diễn giải reward/action hiện tại.

# E14 evidence record and E15 proposed protocol
26/11/2026 | Research-only | Exchange 1/5 after R3

## Evidence custody
Direct inputs: E14.ipynb, results (21).zip, KLTN_MASTER_R3.md. E13 and E08 results are historical R3 values, not rerun or independently rehashed here.

- `E14.ipynb` SHA256: `249ebb7fc71f85b94e429b8e44f00cd28da129a8f447ac500b504cf140f6ad61`
- `results (21).zip` SHA256: `b7910862cff3e57a07585b3d9b9dfe7fd9fbf6e3f24ef353bc1267f885fdef06`
- `KLTN_MASTER_R3.md` SHA256: `a149376dc74f1715cee9775787103c8cf9be7a4e832448e91238c55983c54824`

## E14 verified output
- 491520 fresh training steps; 4096 episodes per seed; 240 total rollout buffers, all contain four workload families; all nine coefficient scenarios used per seed.
- Retained checkpoint hashes 10/10; latest hashes 2/2. Calibration SHA and notebook cell 13 SHA match R3. Frozen model and data manifest hashes reported by Kaggle match R3; original binaries not mounted for independent verification.
- 61440 probability rows; max probability sum residual 2.34e-7, masked probability max 0, argmax mismatch 0, invalid 0, max reward-component residual 2.23e-16. Known and synthetic ledgers: 960+7680 decisions, zero invalid and mask violations, reward residual <=2.52e-16.
- Preflight outputs: history 8/8, official inference 8/8, capacity 72/72, synthetic 64/64, native bin count 11/11. Not a local rerun. Runtime 4923.69s. Manifest reports no baseline, prior PPO input, final evaluation or sealed TEST access.

## Plateau (unchanged thresholds)
| Seed | Latest | Last-five mean range | Tolerance | Max case range | Min probe agreement | Result |
|---|---:|---:|---:|---:|---:|---|
| 2026 | -2.197892 | 0.145623 | 0.108446 | 0.881271 | 0.981250 | FAIL |
| 2027 | -2.478676 | 0.562782 | 0.113264 | 1.875820 | 0.987500 | FAIL |
| 2028 (E13/R3) | -2.152549 | .295740 | .121664 | 1.958923 | .977083 | FAIL |

## Latest output tables

### comparison_episodes.csv
|   seed |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|-------:|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
|   2026 |        -2.197892 |      36.096636 |           2.924871 |              847.740057 |                2850.937500 |          14.125000 |   10.750000 |
|   2027 |        -2.478676 |      50.879662 |           5.849741 |              857.186023 |                2786.250000 |           5.000000 |    1.625000 |

|                  |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:-----------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| (2026, 'mmpp')   |        -0.202789 |       0.000000 |           0.000000 |              387.573138 |                2779.500000 |           6.000000 |    2.500000 |
| (2026, 'nhpp')   |        -5.863732 |     114.868056 |           0.000000 |              857.262789 |                2838.000000 |           7.500000 |    3.500000 |
| (2026, 'onoff')  |        -0.111908 |       0.000000 |           0.000000 |              870.694506 |                2760.375000 |           2.500000 |    0.000000 |
| (2026, 'pareto') |        -2.613139 |      29.518489 |          11.699483 |             1275.429796 |                3025.875000 |          40.500000 |   37.000000 |
| (2027, 'mmpp')   |        -0.202789 |       0.000000 |           0.000000 |              386.911494 |                2779.500000 |           6.000000 |    2.500000 |
| (2027, 'nhpp')   |        -5.542540 |     112.475766 |           0.000000 |              850.243369 |                2847.000000 |           8.500000 |    3.500000 |
| (2027, 'onoff')  |        -0.111908 |       0.000000 |           0.000000 |              867.145506 |                2760.375000 |           2.500000 |    0.000000 |
| (2027, 'pareto') |        -4.057466 |      91.042881 |          23.398965 |             1324.443722 |                2758.125000 |           3.000000 |    0.500000 |

### synthetic_development_episodes.csv
|   seed |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|-------:|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
|   2026 |        -1.149372 |      12.567718 |           5.273611 |              825.207644 |                2865.070312 |          14.875000 |   11.062500 |
|   2027 |        -1.341741 |      23.653216 |          27.022306 |              834.527024 |                2805.562500 |           6.593750 |    2.468750 |

|                  |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:-----------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| (2026, 'mmpp')   |        -0.112908 |       0.000000 |           0.000000 |              348.042437 |                2760.375000 |           3.000000 |    0.625000 |
| (2026, 'nhpp')   |        -1.648638 |      18.381465 |           0.000000 |              812.423025 |                2912.812500 |          13.375000 |    6.500000 |
| (2026, 'onoff')  |        -0.115769 |       0.091218 |           0.000000 |              859.662317 |                2760.375000 |           2.500000 |    0.000000 |
| (2026, 'pareto') |        -2.720174 |      31.798188 |          21.094446 |             1280.702795 |                3026.718750 |          40.625000 |   37.125000 |
| (2027, 'mmpp')   |        -0.176030 |       0.000000 |           0.000000 |              347.676241 |                2773.968750 |           4.750000 |    2.000000 |
| (2027, 'nhpp')   |        -1.628873 |      17.914020 |           0.000000 |              810.463950 |                2918.203125 |          14.500000 |    6.375000 |
| (2027, 'onoff')  |        -0.115769 |       0.091218 |           0.000000 |              857.804386 |                2760.375000 |           2.500000 |    0.000000 |
| (2027, 'pareto') |        -3.446293 |      76.607628 |         108.089224 |             1322.163519 |                2769.703125 |           4.625000 |    1.500000 |

### robustness_episodes.csv
|   seed |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|-------:|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
|   2026 |        -1.351795 |      18.416005 |           2.819705 |              816.798894 |                2852.140625 |          14.055556 |   10.590278 |
|   2027 |        -1.805540 |      34.399697 |           7.007909 |              825.721060 |                2804.453125 |           7.256944 |    3.736111 |

|                  |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:-----------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| (2026, 'mmpp')   |        -0.138151 |       0.043975 |           0.000000 |              373.461942 |                2765.250000 |           4.000000 |    1.250000 |
| (2026, 'nhpp')   |        -2.545673 |      44.157070 |           0.000000 |              808.679949 |                2857.083333 |           9.166667 |    4.055556 |
| (2026, 'onoff')  |        -0.111908 |       0.000000 |           0.000000 |              841.129389 |                2760.375000 |           2.500000 |    0.000000 |
| (2026, 'pareto') |        -2.611449 |      29.462975 |          11.278821 |             1243.924295 |                3025.854167 |          40.555556 |   37.055556 |
| (2027, 'mmpp')   |        -0.136352 |       0.001476 |           0.000000 |              372.845506 |                2765.250000 |           4.000000 |    1.250000 |
| (2027, 'nhpp')   |        -2.493625 |      43.464716 |           0.000000 |              803.553528 |                2866.479167 |          10.277778 |    4.555556 |
| (2027, 'onoff')  |        -0.111908 |       0.000000 |           0.000000 |              839.452778 |                2760.375000 |           2.500000 |    0.000000 |
| (2027, 'pareto') |        -4.480277 |      94.132594 |          28.031637 |             1287.032427 |                2825.708333 |          12.250000 |    9.138889 |

## Robustness summary across all three seeds (E13/E14)
| Seed | Mean | Worst scenario mean | Pareto reversals |
|---|---:|---:|---:|
| 2026 | -1.351795 | -2.950797 | 37.055556 |
| 2027 | -1.805540 | -6.949637 | 9.138889 |
| 2028 (R3) | -1.245539 | -2.771398 | 26.861111 |
| Three-seed mean | -1.467625 | -4.223944 | 24.351852 |

E08 single-seed reference: -1.334279 mean; -3.272046 worst scenario; 37.1111 Pareto reversals. Do not compare three-seed mean against single seed as a controlled treatment effect. Matched same-seed E13 2028 vs E08 improved; E14 does not reproduce a stable outcome across seeds. Nominal synthetic three-seed mean -1.193667; known nominal mean -2.276372.

## Failure localization
2026 known Pareto: 81 operations/74 reversals over 120 decisions; 2027: 6 operations/1 reversal. On 16 nominal synthetic Pareto episodes per seed, 2026 has 650 operations/594 reversals, 2027 has 74 operations/24 reversals. Exact nontrivial six-step periodicity in last 48 decisions: 10/16 vs 0/16 (new explicit metric, not automatically identical to historical E13 robustness metric). 2027 Pareto nominal mean terminal backlog 108.089224 vs 21.094446 for 2026. Under worst LOO configuration, 2027 Pareto mean return -22.495176 and mean backlog 498.049985. No proof that these mechanisms correspond to real cluster behavior.

## Decision and proposed E15 protocol (NOT authorized or executed)
Keep E13/E14 as failed operational plateau, no tuning extension and no cherry-pick. Do not change reward, action masks, history, calibration or predictor. No deployment. Proposal requires explicit change to prior baseline gate: evaluate fixed-budget research-only controllers, not converged/production policies.

1. Freeze PREDICTIVE_PPO 225D E13/E14 latest for all three seeds (2026, 2027, 2028). Require original E13 latest and ledger/hash before using it.
2. If approved, train fresh PERSISTENCE_PPO 225D and REACTIVE_PPO 185D for all three seeds, 245760 each (1474560 total new training steps). Keep E13/E14 nine-scenario ensemble, native bank, optimizer, reward and action space. Persistence repeats current sampled CPU/RPS at both horizons; reactive removes only forecast slots, preserves history. Match episode inventory by seed, scenario, trace, initial mode/source and reset seed. No E13/E14 PPO warm start.
3. Before training: test dimensions, first 65 equality for same state, 120 history equality, correct persistence value/normalization, same-action trajectory and reward/mask parity across modes, no future data, official checkpoint reload. No GAT forecast dependency on nonpredictive actions.
4. Freeze evaluation cases before opening outputs. 40 new workload traces (10/family, proposed reserved seeds 920001..920010), two initial modes, nominal + all nine ensemble configurations (nominal counted once). Verify never used in training/development; if prior exposure found, register a new disjoint bank. 720 cases per policy instance (40*2*9), 6480 PPO evaluation episodes across nine instances, 388800 decisions. Use same cases for all controllers; optionally report HOLD/MIN as simulator anchors, never native HPA. All nine CPU scenarios seen in training; report sensitivity, not unseen dynamics or real capacity. Do not open D1 sealed TEST for this study.
5. Primary paired comparison predictive vs persistence; secondary predictive vs reactive. Report all seed-level returns, QoS/cost/reversal trade-offs and per-family/per-scenario outcomes, worst scenario and matched trace-level effects; paired hierarchical bootstrap with seed-level clustering and trace within family, cautiously interpret with three seeds. Preserve plateau FAIL; no pass via mean performance.
6. If comparison does not support forecast benefit, report negative/inconclusive finding. If supports benefit, limit claim to fixed-budget modeled environment. No native HPA superiority or real SLO claim.

## Remaining limits
No independently re-executed Kaggle runtime, no raw D1 or GAT model binary verification, no raw E13 archive in current turn, no real-cluster action response or measurement parity, no baseline authorization. E15 plan only; no code run or training. Literature: Patterson et al., JMLR 2024, https://www.jmlr.org/papers/v25/23-0183.html ; Agarwal et al., NeurIPS 2021, https://proceedings.neurips.cc/paper_files/paper/2021/hash/f514cec81cb148559cf475e7426eed5e-Abstract.html .


## 16.2. E15-D0 controllability audit [A]

- Source `results (22).zip`, manifest `E15_D0/diagnostic_manifest.json`, `diagnostic_episodes.csv`, `diagnostic_ledger.csv`, `prefix_hold_paired_deltas.csv`, `static_capacity_frontier.csv`.
- 432 episodes, 25920 decisions: replay32, prefix-HOLD128, static272; 80 frontier entries. 32/32 original Pareto E14 replay (1920 decisions) reported; no PPO load/training, baseline or sealed TEST. Same E14 notebook and result hashes recorded. Prior audit reward residual 8.88e-16; zero invalid/mask violations. Not independent physical validation. Eight synthetic Pareto development traces × two initial modes; both E14 seeds only for replay and prefix intervention.
- Directly recomputed replay means from episode CSV and paired prefix deltas below. Static target policy selected using simulator capacity; diagnostic only, not a causal live policy, not a global reward optimum. Nominal and robust frontier optimize capacity separately. No claim of PPO superiority or empirical saturation. D0 scope is Pareto, not all workload families.

ZIP SHA256: `5128b4acf0d42b05cc22ac892b57b893fcf3fd6c12c094a8df24f00b1f9146d3`

### Replay means

|   source_seed |   episode_return |   mean_backlog |   terminal_backlog |   cpu_request_core_seconds |   scale_operations |   reversals |
|--------------:|-----------------:|---------------:|-------------------:|---------------------------:|-------------------:|------------:|
|   2026.000000 |        -2.720174 |      31.798188 |          21.094446 |                3026.718750 |          40.625000 |   37.125000 |
|   2027.000000 |        -3.446293 |      76.607628 |         108.089224 |                2769.703125 |           4.625000 |    1.500000 |

### Nominal static target means (target_extra_pods=0..7 above 11)

|   target_extra_pods |   episode_return |   mean_backlog |   terminal_backlog |   cpu_request_core_seconds |   scale_operations |   reversals |
|--------------------:|-----------------:|---------------:|-------------------:|---------------------------:|-------------------:|------------:|
|            0.000000 |        -3.419676 |      78.036000 |         108.089224 |                2751.000000 |           2.000000 |    0.000000 |
|            1.000000 |        -3.339753 |      49.948076 |          82.109531 |                3013.875000 |           2.000000 |    0.000000 |
|            2.000000 |        -2.447465 |       1.842242 |           0.000000 |                3274.875000 |           3.000000 |    0.000000 |
|            3.000000 |        -3.554728 |       1.842242 |           0.000000 |                3526.875000 |           4.000000 |    0.000000 |
|            4.000000 |        -4.652123 |       1.842242 |           0.000000 |                3776.625000 |           5.000000 |    0.000000 |
|            5.000000 |        -5.803732 |       1.344031 |           0.000000 |                4044.000000 |           5.000000 |    0.000000 |
|            6.000000 |        -6.861653 |       1.344031 |           0.000000 |                4284.750000 |           6.000000 |    0.000000 |
|            7.000000 |        -7.909706 |       1.344031 |           0.000000 |                4523.250000 |           7.000000 |    0.000000 |

### Prefix-HOLD paired deltas (positive return delta better)

|                |   delta_episode_return |   delta_mean_backlog |   delta_reversals |
|:---------------|-----------------------:|---------------------:|------------------:|
| (2026.0, 12.0) |              -0.117995 |             6.644634 |        -31.687500 |
| (2026.0, 24.0) |              -0.279850 |            10.525968 |        -23.875000 |
| (2026.0, 36.0) |              -0.014429 |             2.945891 |        -15.875000 |
| (2026.0, 48.0) |              -0.109776 |             4.169615 |         -7.937500 |
| (2027.0, 12.0) |              -0.079576 |             0.000000 |         -0.812500 |
| (2027.0, 24.0) |               0.024937 |             0.000000 |         -0.500000 |
| (2027.0, 36.0) |              -0.047770 |             0.000000 |         -0.250000 |
| (2027.0, 48.0) |               0.000000 |             0.000000 |          0.000000 |

### Worst LOO static target means

|   target_extra_pods |   episode_return |   mean_backlog |   terminal_backlog |   cpu_request_core_seconds |   scale_operations |   reversals |
|--------------------:|-----------------:|---------------:|-------------------:|---------------------------:|-------------------:|------------:|
|            0.000000 |       -94.684194 |    1835.436972 |        3571.470203 |                2751.000000 |           2.000000 |    0.000000 |
|            1.000000 |        -2.338827 |      26.367310 |          38.293356 |                3013.875000 |           2.000000 |    0.000000 |
|            2.000000 |        -2.531296 |       3.822751 |           0.000000 |                3274.875000 |           3.000000 |    0.000000 |
|            3.000000 |        -3.638560 |       3.822751 |           0.000000 |                3526.875000 |           4.000000 |    0.000000 |
|            4.000000 |        -4.735954 |       3.822751 |           0.000000 |                3776.625000 |           5.000000 |    0.000000 |
|            5.000000 |        -5.784007 |       3.822751 |           0.000000 |                4015.125000 |           6.000000 |    0.000000 |
|            6.000000 |        -6.960806 |       3.686519 |           0.000000 |                4284.750000 |           6.000000 |    0.000000 |
|            7.000000 |        -8.008859 |       3.686519 |           0.000000 |                4523.250000 |           7.000000 |    0.000000 |

Static nominal 13 pods wins9/16 vs seed2026 and10/16 vs seed2027 per previous paired analysis. Worst LOO matched robustness trace940001 only: E14 seed26 min/recorded -6.9554/-7.1108; seed27 -25.0525/-18.8209; static+1 -3.1115/-2.7974; static+2 -2.6653/-2.4163. Do not compare E14 robustness one trace with D0 eight trace averages as paired result. [G] Action oscillation not necessarily useless; static target is feasible counterexample to optimality, but cannot isolate observation deficiency from learning, optimization, policy class or reward tradeoff. Capacity scenario fixed per episode, partial observability plausible. E15-D0 does not prove aliasing or identify physical capacity.

## 16.3. E15-D1 original diagnostic [P, superseded before execution]

Original notebook compared 225D, 417D (6×10 ready means + 6×22 one-hot applied command/missing sentinel), 426D privileged. No output received. User supplied literature-based suggestion 1–2 action steps instead of long history, pending/cooldown. Correct for current version: E14 obs already has desired/ready/physical/cooldown per service, pending=desired−ready and terminating=physical−desired in simulator. Same-service mask blocks action during transition/cooldown; no separate reversal or blocked penalty; each applied non-HOLD incurs .002. 10 controlled services, not 5. Full latent simulator state vs partial observation distinction: missing history does not mean simulator MDP itself invalid. POMDP belief state based on history under model assumptions; last1/2 is an approximation, not guarantee Markov. No evidence yet that action history adds information beyond existing history/cooldown. Short context30–60s covers important startup/measurement response but not all 90s cooldown or recommendation START~70s; existing state handles lifecycle. Cannot resolve arbitrary hidden demand or capacity by memory alone.

## 16.4. E15-D1-R1 [P] — compact history ablation

- Run only `E15_D1_R1_SHORT_HISTORY_AUDIT.ipynb`; same Kaggle D1 TRAIN-only v6 and frozen model inputs, CPU, no PPO weights, no training, output `E15_D1_R1_RESULTS.zip`.
- Core cell13 exactly matches E14 bytes (SHA `e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a`); cell15 retained from original D1 diagnostic (not full E14 training cell). AST all code cells, nbformat validation and actual helper fixtures passed in local runtime. No original Kaggle inputs, no end-to-end run; no performance claims. Branch parity 27/27 is required at execution, not preclaimed. No raw TEST or live cluster access.
- Action representation newest-first; per step 10 signed deltas in canonical controlled order + valid bit. HOLD all zeros plus valid1; missing all zeros valid0. Prior actions actually applied, appended after step, before next obs. Do not feed proposed invalid command, future action, rewards, latent capacity/backlog. Ready history t−30/t−60 sampled at completed 10s bin boundaries [-4,-7] relative to current [-1]; log1p(ready/3); historical samples from warmup valid. Existing base225 unchanged. Real collector needs causal journal and observation parity.

| Representation | Dimension | Added context |
|---|---:|---|
| base225 |225| none |
| action236 |236| last 1 applied action |
| ready245 |245| 2 previous ready snapshots, no action history |
| action247 |247| last 2 applied actions |
| compact267 |267| last2 actions + ready snapshots |
| history417 |417| original long six-block ready + six one-hot actions; comparator only |
| privileged276 |276| compact267 + true scenario ID one-hot (diagnostic only; never PPO) |

Same 1728 states =16 traces×9 scenarios×2 initial modes×2 behavior schedules×3 anchors; 4 whole-trace-held-out folds; same counterfactual legal action branches, first action then HOLD for120s, shared across seven representations. ExtraTrees 48 trees, min leaf12, max_features .5, seed2028, weights per state inverse legal action count. Branch action one-hot is query input to probe only, not policy observation. 28 probe fits; no PPO. No direct optimal Q or imitation. Metric regret=max branch return−chosen branch return; critical legal-action spread≥.02, separately report upside best-vs-HOLD≥.02. Held-out traces within viewed development bank, not blind test; one regressor family/seed, no significance proof, horizon may miss sequential complementarity, behavior HOLD/uniform legal not representative of trained PPO state distribution. Matched scenario histories same actions/lifecycle by design; identical history does not rule out value in interpreting telemetry across other schedules.

Prespecified screen: mean critical regret reduction≥10% vs base, strict improvement in ≥3/4 folds, NHPP and Pareto critical mean regret degradation≤max(.02,10% of corresponding base). If base regret zero or family coverage missing, do not pass. Select smallest eligible compact candidate by dimension; ready-only can win (do not force action history). Long/privileged signals separate, not automatic promotion. This is screening, not evidence of Markov sufficiency, statistical significance, deployment or PPO performance. Review coverage, per-case results, branch parity and upside before promotion.

## 16.5. Two paths after R1

A: Compact candidate passes screen and result audit supports it → E16 one fresh seed2028, chosen representation only; same E13/E14 245760 steps, frozen DL, dynamics, reward, masks, 132 trace bank, 9 scenarios, training hyperparams and latest selection. Compare E13 matched dev panel, all four families, quality and original plateau. If satisfactory, single-seed P/Persistence/Reactive with matched history. If not, preserve negative result; do not automatically widen history or add seeds.

B: No compact pass → no automatic PPO run. If only long improves, check what long context contributes/compression before committing; if only privileged improves, task Codex targeted D1 telemetry identifiability offline (CPU/ready/requests/completion and action journal, evidence gaps), no collection or cluster mutation. If neither improves, check probe horizon/behavior coverage and action complementarity; do not infer information useless from negative probe alone. Avoid unbounded audit/tuning; if no actionable evidence, discuss bounded research scope and existing negative results.

## 16.6. Literature and implementation cautions

- Kaelbling, Littman & Cassandra (1998), Planning and acting in partially observable stochastic domains, DOI 10.1016/S0004-3702(98)00023-X: belief state/history, not theorem last action sufficient.
- Hausknecht & Stone (2015), DRQN, https://arxiv.org/abs/1507.06527: recurrent observation frames, not explicit prior action by default. Zhu et al. ADRQN, https://arxiv.org/abs/1704.07978: action-observation pair sequences. Duan et al. RL², https://openai.com/index/rl2/: recurrent observations/actions/rewards/termination. Kapturowski et al. R2D2 (ICLR2019), https://openreview.net/pdf/387fb2fcee8f74c53cf707a9856f40c458f33933.pdf: prior reward/action recurrent input. Chen et al. Decision Transformer, https://arxiv.org/abs/2106.01345: offline conditional sequence modeling, distinct from PPO. Yu et al. UP-OSI, https://arxiv.org/abs/1702.02453: recent state/action history to identify uncertain dynamics; closest motivation for ensemble context. None proves performance in current simulator or prescribes 1–2 actions for Kubernetes. Generic claims that autoscaling papers routinely use all three variables are not verified here.
- SB3-contrib MaskablePPO docs https://sb3-contrib.readthedocs.io/en/master/modules/ppo_mask.html: recurrent policies unsupported in standard implementation. RecurrentPPO is separate and not a drop-in masked recurrent solution. Do not discard physical action masks for recurrence. No change to PPO architecture at R1.

## 16.7. Artifact custody

- `KLTN_MASTER_R3.md`: `a149376dc74f1715cee9775787103c8cf9be7a4e832448e91238c55983c54824`
- `E14.ipynb`: `249ebb7fc71f85b94e429b8e44f00cd28da129a8f447ac500b504cf140f6ad61`
- `results (21).zip`: `b7910862cff3e57a07585b3d9b9dfe7fd9fbf6e3f24ef353bc1267f885fdef06`
- `E14_EVIDENCE_AND_E15_PROTOCOL.md`: `ef40cfdedd920ffc23d9efdf34ade106f50dc80a619f540d4c811435c90dc46d`
- `E15_D0_CONTROLLABILITY_AUDIT.ipynb`: `1425c6126cfdecedb6b8dac2dd7d5e886d5ffd6be0fb2661a4d1090453f9d583`
- `results (22).zip`: `5128b4acf0d42b05cc22ac892b57b893fcf3fd6c12c094a8df24f00b1f9146d3`
- `E15_D1_OBSERVABILITY_AUDIT.ipynb`: `ae4c823a575374ec5f313218407b51acb6d7b193b1d96e30081b30b82f27b64d`
- `E15_D1_R1_SHORT_HISTORY_AUDIT.ipynb`: `3c99b37fab8bf973d2fa37917bc3fdf37b93e14fc8ca6e3b3c2468d7763b27eb`

**R4 ends at 0/5. Next task E15-D1-R1 diagnostic only; no PPO training authorized by this record.**


---
# 17. Research record R5 — E15-D1-R1, E15-D2, E16-P0/B1/B2, E17 plan

## 17.1 E15-D1-R1 — executed [A]
`results (23).zip`, diagnostic_manifest.json, 1728 states/19791 branches, 4 held-trace-out folds, 7 representations. No training. One action then HOLD 120s. Screen none passed, base regret .017656938; action247 .01728586 (2.10%, 2/4 folds). Others below. All 1728 meet critical spread; post-hoc upside subset 1206 states improvement 247D .17% (prior turn); NHPP minor benefit, Pareto worse. No claim no action history value generally. Prior-turn additional diagnostics: 498/6912 mutual conflicts >.02 (NHPP165/Pareto333), all added histories same by synchronized design, no exact equal 225D pairs. Scenario classification 225D67.48%,247D68.29%, history-only11.11%; privileged234 direct scenario ID regret .022278. 148/192 state groups share optimal single action across 9 modeled configurations, 44 do not. Post-hoc probes not preregistered; not physical identification. No promotion.

| model         |   critical_mean_regret |   relative_reduction |   improved_folds | nhpp_guard   | pareto_guard   | screen_pass   |
|:--------------|-----------------------:|---------------------:|-----------------:|:-------------|:---------------|:--------------|
| action236     |               0.024451 |            -0.384790 |                1 | False        | True           | False         |
| ready245      |               0.020709 |            -0.172834 |                0 | True         | True           | False         |
| action247     |               0.017286 |             0.021016 |                2 | True         | True           | False         |
| compact267    |               0.028313 |            -0.603488 |                1 | False        | True           | False         |
| history417    |               0.024130 |            -0.366598 |                2 | False        | True           | False         |
| privileged276 |               0.023245 |            -0.316459 |                2 | False        | True           | False         |

## 17.2 E15-D2 — executed [A]
`results (24).zip`, 256 states, 28762 branches, 2750 first-action labels, 1600 replay decisions, residual9.89e-17. Matched E14 behavior sequences (64), nominal + worst LOO, anchors2/24. G1 first action then HOLD vs G2 two legal sequential actions then HOLD, same 120s horizon. Candidate247 fails all4 screens; do not create D3. 99/256 gain>.02 with second action, 6/256 rank change loss>.02 all Pareto; state225 gain .494548 for UP frontend then UP currency. Confirms limited action complementarity; not causal attribution of PPO instability or optimal Q. No change to action space, no recurrent PPO.

|    |   max_features | target   |   critical_states |   base_regret |   candidate_regret |   reduction |   improved_folds | nhpp_guard   | pareto_guard   | screen_pass   |
|---:|---------------:|:---------|------------------:|--------------:|-------------------:|------------:|-----------------:|:-------------|:---------------|:--------------|
|  0 |       0.500000 | g1       |               256 |      0.039727 |           0.040051 |   -0.008157 |                1 | False        | True           | False         |
|  1 |       0.500000 | g2       |               256 |      0.069888 |           0.082039 |   -0.173861 |                0 | False        | False          | False         |
|  2 |       1.000000 | g1       |               256 |      0.017026 |           0.017574 |   -0.032174 |                1 | False        | True           | False         |
|  3 |       1.000000 | g2       |               256 |      0.096214 |           0.093298 |    0.030314 |                1 | True         | True           | False         |

| family   |   continuation_gain |   first_action_rank_loss |   material_rank_change |   material_gain |
|:---------|--------------------:|-------------------------:|-----------------------:|----------------:|
| mmpp     |            0.013480 |                 0.000000 |               0.000000 |        0.250000 |
| nhpp     |            0.020220 |                 0.000000 |               0.000000 |        0.375000 |
| onoff    |            0.013480 |                 0.000000 |               0.000000 |        0.250000 |
| pareto   |            0.283474 |                 0.025279 |               0.093750 |        0.671875 |

## 17.3 E16-P0 — repo physical evidence [A/H]
Codex ZIP `E16_P0_EVIDENCE.zip`, executive decision NO_ACTIONABLE_CORRECTION. 7 fit runs,1435 points/service, rank2, original refit error3.13e-16, condition number4.27–4.98. LOO capacity frontend49.26–56.51, currency46.48–54.95, different from E13 coefficient sets; not real saturation interval. 24485 client snapshots starts−ends=outstanding, 1077 bins starts>ends not proof of overload, max in-flight39–244 by run. CPU/limit>=.9 stable snapshot counts frontend7/currency36; throttling positive other services; collector stored ratio not raw periods/seconds. D1 development arrival hashes overlap fit. No validated deployable demand counter; no matched intervention sufficient for correction. D3 recommendation post-window starts before Ready, do not infer causal effect. Do not replace E13 ensemble with P0 refit or claim saturation identified. No live/raw sealed TEST access. Codex output evidence only; no new source environment or PPO training.

## 17.4 E16-B1 and E16-B2 — executed [A]
E16-B1 `results (25).zip`, seed2028 fresh PERSISTENCE_PPO + REACTIVE_PPO, 491520 steps,2418.94s. E16-B2 `results (26).zip`, seeds2026/27 two methods,983040 steps,6489.23s. All six train target245760, latest, no warm-start. Predictive E13/E14 frozen. B1 pilot appeared promising, B2 weakens P vs Persistence. For P/Persistence same 225D, only 40 forecast features differ; Reactive185 removes those 40 while retaining 120 history (different input width, so parameter-count difference disclosed). Persistence latest sampled CPU/RPS repeated +30/+60. `capacity_ensemble_contract.json`, `native_workload_inventory.json`, `reduced_calibration.json`, `history_observation_functions.py` identical bytes across E14/B1/B2. 16 manifest fields exact parity incl reset hash, runtime, calibration/data/predictor hashes, capacity ensemble, workload sampling, training hyperparams/LR/entropy and selection. Retained hash checks40/40 across three ZIPs; latest8/8. B2 new20/20,4/4 latest. All training episodes 4096/model; exact reset inventory 2026/27 all3, 2028 both baselines. No invalid/mask errors. Episode reward component sums max residual 2.84e-14 across direct panels. Not independently rerun Kaggle. Original E13 archive missing in current runtime; historical metrics in R3. No claim all9 binaries verified.

### known: direct artifact mean KPIs (8 models)

|                           |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:--------------------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| ('PERSISTENCE_PPO', 2026) |        -2.484248 |      49.690174 |           5.849741 |              861.412408 |                2780.906250 |           4.000000 |    1.000000 |
| ('PERSISTENCE_PPO', 2027) |        -2.007452 |      30.680548 |           5.849741 |              845.809931 |                2859.843750 |          14.000000 |   10.375000 |
| ('PERSISTENCE_PPO', 2028) |        -2.532831 |      50.753637 |           5.849741 |              855.712618 |                2794.406250 |           5.750000 |    2.375000 |
| ('PREDICTIVE_PPO', 2026)  |        -2.197892 |      36.096636 |           2.924871 |              847.740057 |                2850.937500 |          14.125000 |   10.750000 |
| ('PREDICTIVE_PPO', 2027)  |        -2.478676 |      50.879662 |           5.849741 |              857.186023 |                2786.250000 |           5.000000 |    1.625000 |
| ('REACTIVE_PPO', 2026)    |        -2.564785 |      52.323629 |          99.700444 |              854.230370 |                2792.375000 |           7.500000 |    4.875000 |
| ('REACTIVE_PPO', 2027)    |        -2.380899 |      43.922816 |           4.612613 |              854.036486 |                2818.500000 |           8.750000 |    5.375000 |
| ('REACTIVE_PPO', 2028)    |        -2.442847 |      42.076815 |           5.231177 |              848.479874 |                2860.968750 |           5.000000 |    2.000000 |

known, seed 2026, P minus PERSISTENCE_PPO: paired n=8, mean 0.286355799, wins/ties/losses 4/4/0. Paired conditions correlated.

known, seed 2026, P minus REACTIVE_PPO: paired n=8, mean 0.366893194, wins/ties/losses 4/2/2. Paired conditions correlated.

known, seed 2027, P minus PERSISTENCE_PPO: paired n=8, mean -0.471223678, wins/ties/losses 2/2/4. Paired conditions correlated.

known, seed 2027, P minus REACTIVE_PPO: paired n=8, mean -0.097776504, wins/ties/losses 2/2/4. Paired conditions correlated.

### synthetic: direct artifact mean KPIs (8 models)

|                           |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:--------------------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| ('PERSISTENCE_PPO', 2026) |        -1.307714 |      24.345311 |          27.022306 |              838.090560 |                2789.156250 |           4.750000 |    1.718750 |
| ('PERSISTENCE_PPO', 2027) |        -1.153609 |      12.415894 |           9.874747 |              826.813090 |                2867.214844 |          15.031250 |   10.843750 |
| ('PERSISTENCE_PPO', 2028) |        -1.316464 |      23.083420 |          25.817095 |              833.219464 |                2805.246094 |           6.843750 |    3.562500 |
| ('PREDICTIVE_PPO', 2026)  |        -1.149372 |      12.567718 |           5.273611 |              825.207644 |                2865.070312 |          14.875000 |   11.062500 |
| ('PREDICTIVE_PPO', 2027)  |        -1.341741 |      23.653216 |          27.022306 |              834.527024 |                2805.562500 |           6.593750 |    2.468750 |
| ('REACTIVE_PPO', 2026)    |        -2.568378 |      50.599531 |          60.270985 |              844.345385 |                2794.296875 |           7.984375 |    5.296875 |
| ('REACTIVE_PPO', 2027)    |        -1.331848 |      20.421715 |          25.817095 |              832.075309 |                2832.421875 |           9.750000 |    5.750000 |
| ('REACTIVE_PPO', 2028)    |        -1.486779 |      20.517971 |          23.774844 |              828.888678 |                2869.910156 |           5.937500 |    2.281250 |

### Synthetic family-level return (direct)

|                           |      mmpp |      nhpp |     onoff |    pareto |
|:--------------------------|----------:|----------:|----------:|----------:|
| ('PERSISTENCE_PPO', 2026) | -0.107974 | -1.638476 | -0.115769 | -3.368639 |
| ('PERSISTENCE_PPO', 2027) | -0.166939 | -1.667512 | -0.115769 | -2.664216 |
| ('PERSISTENCE_PPO', 2028) | -0.204990 | -1.605087 | -0.125637 | -3.330141 |
| ('PREDICTIVE_PPO', 2026)  | -0.112908 | -1.648638 | -0.115769 | -2.720174 |
| ('PREDICTIVE_PPO', 2027)  | -0.176030 | -1.628873 | -0.115769 | -3.446293 |
| ('REACTIVE_PPO', 2026)    | -0.126812 | -6.586604 | -0.115769 | -3.444328 |
| ('REACTIVE_PPO', 2027)    | -0.165572 | -1.680318 | -0.115769 | -3.365735 |
| ('REACTIVE_PPO', 2028)    | -0.225771 | -1.662951 | -0.119470 | -3.938923 |

### Synthetic all seeds (E13 historical; remaining 8 direct)

| policy          |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:----------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| PERSISTENCE_PPO |        -1.259262 |      19.948208 |          20.904716 |              832.707705 |                2820.539062 |           8.875000 |    5.375000 |
| PREDICTIVE_PPO  |        -1.193667 |      16.195510 |          12.676635 |              829.006266 |                2841.394531 |          11.562500 |    7.630208 |
| REACTIVE_PPO    |        -1.795668 |      30.513072 |          36.620975 |              835.103124 |                2832.209635 |           7.890625 |    4.442708 |

synthetic, seed 2026, P minus PERSISTENCE_PPO: paired n=64, mean 0.158342142, wins/ties/losses 11/30/23. Paired conditions correlated.

synthetic, seed 2026, P minus REACTIVE_PPO: paired n=64, mean 1.419006116, wins/ties/losses 32/22/10. Paired conditions correlated.

synthetic, seed 2027, P minus PERSISTENCE_PPO: paired n=64, mean -0.188132077, wins/ties/losses 19/28/17. Paired conditions correlated.

synthetic, seed 2027, P minus REACTIVE_PPO: paired n=64, mean -0.009892699, wins/ties/losses 19/27/18. Paired conditions correlated.

### robustness: direct artifact mean KPIs (8 models)

|                           |   episode_return |   mean_backlog |   terminal_backlog |   mean_bin_p95_proxy_ms |   cpu_request_core_seconds |   scale_operations |   reversals |
|:--------------------------|-----------------:|---------------:|-------------------:|------------------------:|---------------------------:|-------------------:|------------:|
| ('PERSISTENCE_PPO', 2026) |        -1.263423 |      22.918371 |           1.674962 |              822.811985 |                2791.463542 |           4.041667 |    1.173611 |
| ('PERSISTENCE_PPO', 2027) |        -1.253041 |      15.746140 |           4.267239 |              816.132169 |                2855.140625 |          13.784722 |   10.222222 |
| ('PERSISTENCE_PPO', 2028) |        -1.569625 |      28.934477 |           4.958341 |              822.226853 |                2803.703125 |           7.125000 |    3.888889 |
| ('PREDICTIVE_PPO', 2026)  |        -1.351795 |      18.416005 |           2.819705 |              816.798894 |                2852.140625 |          14.055556 |   10.590278 |
| ('PREDICTIVE_PPO', 2027)  |        -1.805540 |      34.399697 |           7.007909 |              825.721060 |                2804.453125 |           7.256944 |    3.736111 |
| ('REACTIVE_PPO', 2026)    |        -2.310415 |      47.359167 |          42.310129 |              830.413957 |                2788.944444 |           6.951389 |    4.354167 |
| ('REACTIVE_PPO', 2027)    |        -1.856728 |      33.905856 |          11.713051 |              826.373073 |                2818.625000 |           8.402778 |    5.048611 |
| ('REACTIVE_PPO', 2028)    |        -3.158610 |      52.445050 |          55.339880 |              831.444552 |                2860.239583 |           4.763889 |    1.875000 |

### Worst configuration mean return (direct)

|                           |      worst |
|:--------------------------|-----------:|
| ('PERSISTENCE_PPO', 2026) |  -2.233400 |
| ('PERSISTENCE_PPO', 2027) |  -2.893950 |
| ('PERSISTENCE_PPO', 2028) |  -4.590358 |
| ('PREDICTIVE_PPO', 2026)  |  -2.950797 |
| ('PREDICTIVE_PPO', 2027)  |  -6.949637 |
| ('REACTIVE_PPO', 2026)    |  -9.134102 |
| ('REACTIVE_PPO', 2027)    |  -7.389064 |
| ('REACTIVE_PPO', 2028)    | -17.825418 |

robustness, seed 2026, P minus PERSISTENCE_PPO: paired n=144, mean -0.088372162, wins/ties/losses 29/73/42. Paired conditions correlated.

robustness, seed 2026, P minus REACTIVE_PPO: paired n=144, mean 0.958619703, wins/ties/losses 57/36/51. Paired conditions correlated.

robustness, seed 2027, P minus PERSISTENCE_PPO: paired n=144, mean -0.552499748, wins/ties/losses 48/56/40. Paired conditions correlated.

robustness, seed 2027, P minus REACTIVE_PPO: paired n=144, mean 0.051187457, wins/ties/losses 67/45/32. Paired conditions correlated.

### Plateau direct (all eight FAIL)

|                           | plateau   |   mean_range |   mean_tolerance |   max_case_range |   min_adjacent_probe_agreement |
|:--------------------------|:----------|-------------:|-----------------:|-----------------:|-------------------------------:|
| ('PREDICTIVE_PPO', 2026)  | False     |     0.145623 |         0.108446 |         0.881271 |                       0.981250 |
| ('PREDICTIVE_PPO', 2027)  | False     |     0.562782 |         0.113264 |         1.875820 |                       0.987500 |
| ('PERSISTENCE_PPO', 2028) | False     |     0.197579 |         0.126642 |         0.829765 |                       0.983333 |
| ('REACTIVE_PPO', 2028)    | False     |     0.221708 |         0.124039 |         1.052820 |                       0.989583 |
| ('PERSISTENCE_PPO', 2026) | False     |     0.151367 |         0.118719 |         0.882673 |                       0.987500 |
| ('REACTIVE_PPO', 2026)    | False     |     0.039197 |         0.128103 |         0.281125 |                       0.891667 |
| ('PERSISTENCE_PPO', 2027) | False     |     0.557156 |         0.105357 |         1.597678 |                       0.956250 |
| ('REACTIVE_PPO', 2027)    | False     |     0.243008 |         0.122916 |         1.018746 |                       0.943750 |

### 3-seed development descriptive aggregation (E13 2028 historical)
| panel | P | Persistence | Reactive |
|---|---:|---:|---:|
| known | -2.276372 | -2.341510 | -2.462844 |
| synthetic | -1.193667 | -1.259262 | -1.795668 |
| robustness | -1.467625 | -1.362030 | -2.441918 |
Nominal synthetic sample SD=.131640/.091604/.673655. P vs Persist mean penalty reduction5.21%, P vs R33.53%; ensemble P penalty higher than Persist7.75%, lower than R39.90%. P loses seed2027 vs both nominal; robustness loses Persist2026/27. Worst-config P2026/27/28=-2.950797/-6.949637/-2.771398; Persist=-2.233400/-2.893950/-4.590358; R=-9.134102/-7.389064/-17.825418. All9 plateau FAIL (E13 historical). Seed2026 R mean range .039197 passes mean gate but max .281125 and agreement .891667 fail. No convergence/optimality claim. Development data already viewed; not statistical confirmation; no selection by score.

## 17.5 E17 preregistered evaluation [P]
Use `E17_LOCKED_SYNTHETIC_EVALUATION.ipynb` with compact `E16_EVAL_8_MODELS.zip` (8 latest + manifests, reset inventories, known case metrics, contracts, custody source SHA and per-member SHA). User must provide original E13 seed2028 ZIP, rename E13.zip. Upload both ZIPs as additional Kaggle dataset; no prior checkpoints in training, now inference-only. Exact model/runtime, manifest and reset checks, 72 known-case replay rows, 9 fast-loop parity checks. Any mismatch abort. Original E13 schema and path not yet verified; do not silently work around. Retain cell13 byte-identical, cell15 original frozen wrappers up to evaluation utilities (training loop removed); no .learn calls. New locked traces seeds 920001..920010/family previously reserved R3, 40 distinct exact effective bin count hashes verified against current fit/dev bank and original counts before scoring. Earlier 910001 bank unavailable for exact collision check; same generator distribution not physical measurements. 9 seen CPU scenarios, not independent dynamics OOD. 2 initial modes, nine PPO latest (3x3), 6480 episodes. Additional HOLD + MIN_LEGAL_DOWN (first valid odd action else HOLD) 1440 eps, no training seed, not HPA. Total7920 episodes475200 decisions. Inference per legal mask, stream CSV; no selection. Primary nominal mean paired return delta P-Persist and P-R. Secondary ensemble equal scenario weight, per-family/seed/cost/QoS/churn, worst config. Hierarchical paired bootstrap 10000: shared seed draw globally, trace draw within family, average modes/scenarios first; 3 training seeds means uncertainty estimate limited; no multiple comparisons significance claim or physical probability. Report full results, no tuning from locked panel. Code parsed/nbformat validated and source core SHA checked; Kaggle runtime, data inputs and E13 unavailable locally; execution pending. Reference Patterson et al. JMLR 2024 and Agarwal et al. NeurIPS2021. No deployment until exact real telemetry parity and safety conditions.

## 17.6 Next actions and custody
1. Retrieve E13 original archive; verify it before/at E17. No train new PPO merely to replace missing archive; report if irretrievable and preregister replacement run only if needed.
2. Run E17 inference only, send archive. No cluster active changes. Optional parallel offline preparation of read-only collector parity (not required to run E17).
3. A: P advantage consistently positive with credible uncertainty and disclosed sensitivity, write simulation RQ3, prepare shadow. B: mixed/negative, retain scientifically honest findings, no post-hoc test tuning. Cluster readiness independent, real validation remains separate.

Artifact SHA256 (current runtime):
- `KLTN_MASTER_R4.md`: `b3ea97bc50d013024059a0cabce038c7879f73253e583a6383286d32b07c26c6`
- `results (23).zip`: `832860af6a0654f0dd4c2ad31d7aaa24f392eeda85d23a056ba536f5e3db225e`
- `results (24).zip`: `6044394cb84c9e949c398c677500734e7c3c6e935b59dd1d99730913e2328e31`
- `E16_P0_EVIDENCE.zip`: `9bff7e49c91f743fa6a9f6ada1f81f46fff9f87c2c81019384e78d4bf7517273`
- `results (25).zip`: `092662e112a3adde4c8fc8304dc2772573663b303a5eb9c17f2dde9153b2ed25`
- `results (26).zip`: `ce956f8aaba276f41dab1f114b00d13df9d7faa08253ce5222c48c62a9421ced`
- `E16_B1_MATCHED_BASELINE_PILOT.ipynb`: `2eca80873c3fae7ac4f95137c81d15aaee7abf7a172c3ef276d47ba2f96a6bfe`
- `E16_B2_MATCHED_BASELINE_MULTISEED.ipynb`: `9df5c42a04a2f351c3f03ed5f9b185221fca3ccd10773991cc075c6f7f2b9bd0`
- `E16_EVAL_8_MODELS.zip`: `affa376438cbe1cf482629159e2113d4050fb9bd7705363a7baa96c1d1a74093`
- `E17_LOCKED_SYNTHETIC_EVALUATION.ipynb`: `fa602e614aec187e9d9f80c2f130c2cc0ebee63202cb0a65ed1fe83801d324e1`

**R5 ends at 0/5. Next step E17 locked evaluation, awaiting E13 original ZIP. No new training or active deployment.**


---

# R6 handoff (verbatim; pre-audit historical state)

# KLTN MASTER R6 — FULL RESEARCH HANDOFF

**Đề tài: Predictive Microservices Autoscaling using GAT–GRU and PPO**

**Ngày cập nhật: 27/11/2026**

**Trạng thái: Đã thực hiện E18, đã nhận archive kết quả nhưng chưa kiểm toán. Đang ở giai đoạn hoàn thiện Predictive PPO single-seed.**

---

# PHẦN 0. YÊU CẦU ĐỐI VỚI AI TIẾP QUẢN ĐỀ TÀI

Bạn phải đóng vai trò là giáo sư hoặc tiến sĩ nghiên cứu chuyên sâu về Reinforcement Learning, Deep Learning, Kubernetes Autoscaling, Cloud Computing, Digital Twin, Distributed Systems và Performance Engineering.

Đây là một đề tài đã trải qua rất nhiều vòng nghiên cứu và thực nghiệm, không phải một đề tài mới bắt đầu. Không được đọc vài kết quả gần nhất rồi đề xuất lại những phương pháp đã thử và bị loại trước đây.

## 0.1. Phương pháp làm việc bắt buộc

- Luôn cập nhật toàn bộ trạng thái đề tài từ đầu đến hiện tại.
- Nghiên cứu các công trình liên quan, tìm kiếm literature, từ khóa, implementation thực tế và phân tích cơ sở khoa học trước khi quyết định thay đổi quan trọng.
- Tìm nguyên nhân gốc rễ thay vì sửa triệu chứng.
- Chủ động khai thác kết quả, code, log, checkpoint diagnostics và artifact để tìm lỗ hổng.
- Không chỉ nhận xét kết quả rồi dừng lại. Phải đưa ra quyết định và thực hiện công việc tiếp theo nếu đủ điều kiện.
- Đẩy nhanh tiến độ bằng cách thực hiện nhiều công việc có ích trong mỗi vòng, giảm các lần train không cần thiết.
- Không suy đoán số liệu chưa đọc được.
- Không cố chứng minh phương pháp của đề tài tốt hơn baseline nếu thực nghiệm không hỗ trợ.
- Phân biệt software correctness, model fidelity, policy stability, scientific validity và deployment readiness.
- Không coi kết quả trong simulator là kết quả trên cluster thật.
- Giữ toàn bộ kết quả thất bại, không chỉ lưu những lần thành công.
- Nếu kết quả đã tốt và ổn định thì không sửa thêm một cách tùy tiện.

## 0.2. Phân công giữa ChatGPT, Codex và người nghiên cứu

ChatGPT chịu trách nhiệm chính:

- Đọc và tự giải nén ZIP kết quả.
- Phân tích CSV, JSON, manifest, notebook và learning curves.
- Kiểm toán evidence.
- Nghiên cứu literature.
- Thiết kế thí nghiệm.
- Sửa notebook.
- Tạo notebook hoàn chỉnh để người dùng tải lên Kaggle.
- Cập nhật Master Markdown định kỳ.
- Chủ động đề xuất và thực hiện các bước tiếp theo.

Codex chỉ được sử dụng khi thật sự cần truy cập repository hoặc dữ liệu gốc trên máy người nghiên cứu mà ChatGPT không thể truy cập.

Nếu ChatGPT có thể tự thay đổi notebook hoặc phân tích kết quả thì không nhờ Codex.

Codex mặc định chỉ làm offline repository audit. Không tự ý SSH vào cluster, chạy kubectl, Terraform, tạo workload, thu thập metrics hoặc thay đổi hệ thống thật.

Người nghiên cứu:

- Chạy notebook trên Kaggle.
- Gửi archive kết quả cho ChatGPT.
- Thực hiện các tác vụ trên cluster khi đã có protocol và được quyết định rõ ràng.

Không yêu cầu người dùng giải nén từng file một cách thường xuyên. Phải tự xử lý archive khi công cụ khả dụng.

## 0.3. Quy tắc training đặc biệt quan trọng

**Mọi notebook training PPO phải train lại hoàn toàn từ đầu.**

Không resume PPO checkpoint cũ, không warm-start, không nhúng PPO model đã học vào notebook rồi tiếp tục huấn luyện.

Notebook được phép sử dụng:

1. D1 TRAIN-only dataset đã chuẩn bị.
2. Frozen GAT–GRU checkpoint đã huấn luyện trước đó.

Hai input này không vi phạm quy tắc fresh PPO training.

Checkpoint được tạo trong chính lần chạy hiện tại có thể lưu, reload để kiểm tra integrity hoặc inference. Việc `reset_num_timesteps=False` giữa các training chunks của cùng model mới khởi tạo được phép; đây không phải resume từ lần chạy cũ.

Không train PPO trên máy cá nhân. Training chính được thực hiện bằng Kaggle CPU.

## 0.4. Cập nhật hồ sơ mỗi 5 lượt nghiên cứu

Cứ sau 5 lượt nghiên cứu phải xuất một bản Master Markdown mới, chứa toàn bộ lịch sử trước đó và phần cập nhật mới nhất.

Ví dụ:

- KLTN_MASTER_R3.md
- KLTN_MASTER_R4.md
- KLTN_MASTER_R5.md
- KLTN_MASTER_R6.md

Không thay toàn bộ lịch sử bằng một bản tóm tắt ngắn. Các quyết định cũ phải được đánh dấu superseded nếu không còn hiệu lực.

Chỉ reset bộ đếm sau khi đã bàn giao được hồ sơ đầy đủ.

Tại thời điểm chuyển giao, R6 đã quá hạn. Nội dung cập nhật đã tổng hợp nhưng phiên ChatGPT cũ không tạo được file hợp nhất do lỗi môi trường thực thi. Cần hoàn tất R6 bằng cách giữ nguyên R5 và bổ sung phần E17–E18 cùng các quyết định hiện hành.

---

# PHẦN 1. BÀI TOÁN NGHIÊN CỨU

## 1.1. Mục tiêu tổng thể

Xây dựng một phương pháp predictive autoscaling cho hệ thống microservices bằng cách kết hợp:

- GAT–GRU để dự báo CPU và RPS trong tương lai gần.
- PPO để ra quyết định điều chỉnh replicas.
- Digital Twin hoặc môi trường mô phỏng để huấn luyện RL trước khi triển khai thật.

Đề tài hướng đến cân bằng ba mục tiêu:

1. Duy trì QoS.
2. Sử dụng tài nguyên hợp lý.
3. Hạn chế scaling không cần thiết và thích ứng với tải biến động.

Không phải bài toán trực tiếp dự báo số replicas bằng DL.

Các phiên bản ban đầu từng xem xét replica regression, nhưng đã nhận ra số replica trong dữ liệu lịch sử chỉ phản ánh quyết định của controller cũ, không phải optimal action dưới mục tiêu QoS/cost mới.

Vì vậy, vai trò hiện tại:

- Deep Learning: dự báo trạng thái tải và CPU.
- Reinforcement Learning: quyết định scaling.
- Digital Twin: cung cấp môi trường tương tác và mô phỏng hệ quả của actions.
- Kubernetes: hệ thống triển khai thực tế cuối cùng.

## 1.2. Research questions

**RQ1 — Forecasting**

Graph-temporal forecasting bằng GAT–GRU có giá trị như thế nào so với persistence, GRU, LSTM và các kiến trúc đối chứng?

**RQ2 — Environment validity**

Môi trường RL có đủ độ trung thực, tính nhân quả, controllability và observability để hỗ trợ học chính sách autoscaling trong phạm vi nghiên cứu hay không?

**RQ3 — Predictive control**

Predictive PPO có cải thiện QoS, tài nguyên và scaling behavior so với matched Persistence PPO và Reactive PPO không?

**RQ4 — Real deployment**

Phương pháp sau khi hoàn thiện có hoạt động tốt trên cluster thật và có lợi thế trước native Kubernetes HPA không?

RQ4 chưa thực hiện chính thức.

---

# PHẦN 2. FLOW NGHIÊN CỨU BẮT BUỘC

Đây là thứ tự chính thức người dùng nhiều lần nhắc lại:

```text
Metrics collection
        |
        v
GAT–GRU training and evaluation
        |
        v
RL environment development
        |
        v
Predictive PPO single-seed
        |
        | Chỉ khi đủ tốt và ổn định
        v
Matched baseline single-seed
        |
        | Chỉ khi thiết kế được xác nhận
        v
Multi-seed evaluation
        |
        v
Cluster shadow deployment
        |
        v
Calibration and correction
        |
        v
Active controller evaluation
        |
        v
Comparison with native HPA
```

Hiện tại:

- Metrics collection: đã thực hiện.
- Deep Learning: đã huấn luyện và frozen.
- RL environment: có candidate hiện hành, chưa được chứng nhận hoàn toàn về physical fidelity.
- Predictive PPO single-seed: đang hoàn thiện.
- Baseline: đã có nhiều kết quả thăm dò nhưng chưa promote thiết kế chính thức.
- Multi-seed: đã thực hiện sớm ở một số vòng, dùng làm evidence phát triển.
- Cluster deployment: chưa thực hiện active controller.
- Native HPA comparison: chưa thực hiện.

**Sai lầm trước đây:** chuyển sang baseline và multi-seed khi PPO chưa đạt stability gate. Không lặp lại.

Nếu E18 không đạt, tiếp tục single-seed 2028. Không chuyển sang multi-seed mới chỉ để tìm một seed cho kết quả tốt.

---

# PHẦN 3. HẠ TẦNG VÀ APPLICATION

## 3.1. Infrastructure

Hệ thống sử dụng OpenStack, Terraform và K3s.

Cluster gồm:

- `node-app`: control-plane.
- `node-app-worker-1`: worker.
- `node-app-worker-2`: worker.

Hai VM riêng:

- `node-loadgen`: Locust workload generation.
- `node-observability`: Prometheus, Grafana, Jaeger.

Load generator và observability không phải hai worker bên trong cluster ứng dụng.

Hệ thống quan sát sử dụng:

- Prometheus.
- cAdvisor.
- Kubernetes API.
- Jaeger.
- Istio/Envoy.
- Locust client logs.
- Scaling receipts và workload manifests.

Historical sizing không được coi là bằng chứng về capacity hiện tại.

Repository lịch sử:

```text
/mnt/d/School/HK7/thesis-gnn-rl-autoscaling/terraform-openstack
```

Repository trên node-app:

```text
~/thesis-controller
```

Workload generation code:

```text
load-testing/run-profiling.py
arrival_models.py
scenarios/nhpp.py
scenarios/mmpp.py
scenarios/onoff.py
scenarios/pareto.py
```

Từng có blocker VPN/SSH timeout và nhầm kubeconfig mặc định thuộc dự án AKS khác. Không dùng các kết nối cũ mà không kiểm tra chính xác cluster.

## 3.2. Online Boutique

Application gồm 11 services theo canonical order:

| Index | Service | Controlled by PPO |
|---:|---|---|
| 0 | frontend | Có |
| 1 | adservice | Có |
| 2 | cartservice | Có |
| 3 | checkoutservice | Có |
| 4 | currencyservice | Có |
| 5 | emailservice | Có |
| 6 | paymentservice | Có |
| 7 | productcatalogservice | Có |
| 8 | recommendationservice | Có |
| 9 | redis-cart | Không |
| 10 | shippingservice | Có |

Redis cố định một replica.

10 controlled services là canonical order bỏ Redis, không phải danh sách được sort lại theo tên tùy ý.

Graph predictor có 15 directed edges:

```text
frontend -> productcatalogservice
frontend -> currencyservice
frontend -> cartservice
frontend -> recommendationservice
frontend -> shippingservice
frontend -> checkoutservice
frontend -> adservice
recommendationservice -> productcatalogservice
checkoutservice -> paymentservice
checkoutservice -> productcatalogservice
checkoutservice -> shippingservice
checkoutservice -> emailservice
checkoutservice -> currencyservice
checkoutservice -> cartservice
cartservice -> redis-cart
```

Không thay đổi thứ tự graph khi load frozen GAT–GRU.

Một số thí nghiệm cũ chỉ điều khiển 5 services. Phạm vi hiện hành là 10 services. Không tự ý thu hẹp thành frontend/currencyservice chỉ vì hai services này thường là bottleneck trong simulator.

---

# PHẦN 4. WORKLOAD VÀ METRICS COLLECTION

## 4.1. Bốn workload families

**NHPP — Non-Homogeneous Poisson Process**

Arrival intensity thay đổi theo thời gian.

**MMPP — Markov-Modulated Poisson Process**

Arrival intensity thay đổi theo các Markov states.

**ON/OFF**

Nguồn tải luân phiên active/idle.

**Pareto**

Workload heavy-tailed, có burst và các trạng thái tải khó.

Phải sử dụng generator thật của repository với đúng seed và parameter contract.

Không tự tạo workload hình sin hoặc nhân toàn bộ arrivals một cách tùy ý rồi xem là cùng protocol.

## 4.2. Campaign registry

| Campaign | Số executions | Mục đích |
|---|---:|---|
| D0 | 32 | Forecasting, HPA-on |
| D1 | 30 | HPA-off, scaling interventions |
| D2 | 6 | Targeted frontend/currency diagnostic |
| Continuous pilot v5 | 4 | HOLD/UP/DOWN response |
| D3 | 2 | Recommendationservice UP vs matched HOLD |

Tổng cộng 74 executions thuộc các campaign hoàn thành nói trên. Không cộng thêm dry runs, smoke fixtures hay planned experiments vào số này.

Frontend targeted campaign 8 arms đã được chuẩn bị nhưng chưa thực hiện vì blocker hạ tầng.

## 4.3. D0

32 runs, 8 runs mỗi workload family.

- HPA-on.
- 1800 giây/run.
- 10 giây/bin.
- Mục đích forecasting.

Run-level split:

- TRAIN: 24.
- VALID: 4.
- TEST: 4.
- Seed split: 42.
- Windows: 3661/609/611.

D0 TEST đã được xem trong lịch sử; không gọi lại là blind holdout nếu tiếp tục tuning dựa trên kết quả.

D0 không phải randomized action-response dataset.

## 4.4. D1

Official campaign: collection v6.2, safe envelope.

- 11 TRAIN.
- 8 VALID.
- 8 TEST.
- 3 CONTROL.

TRAIN family counts:

- NHPP: 3.
- MMPP: 2.
- ON/OFF: 3.
- Pareto: 3.

TRAIN interventions chủ yếu:

```text
1 -> 2 -> 3 -> 1 replicas
```

Gồm:

- 22 UP+1.
- 11 reset DOWN−2.
- 0 isolated DOWN−1 interventions.
- 0 joint scheduled commands trong TRAIN.

Đây là hạn chế lớn về khả năng nhận dạng causal action response.

D1 VALID từng được dùng để phát triển. Không coi là blind validation nữa.

**D1 TEST vẫn sealed. Không đọc để tuning.**

Reduced simulator sử dụng 7 fit runs và 4 development runs trong 11 D1 TRAIN.

Bốn arrival realizations của development có overlap với fit. Vì vậy run-level split này không tạo independent workload traces thực sự.

## 4.5. D2 và continuous pilot

D2 gồm 6 MMPP runs cho frontend/currencyservice.

Có 12 action marks:

- 4 UP+1.
- 4 DOWN−1.
- 4 HOLD/no-op.

Chỉ 8 marks thực sự thay đổi replicas.

Traffic draining không được xác minh trực tiếp.

Continuous pilot:

- 4 arms.
- 2368 sessions.
- 13712 client operations.
- 743 inventory observations.
- Scale-up Ready khoảng 19,11 giây trong thử nghiệm lịch sử.
- Có warning về lỗi HTTP ngay sau DOWN và một request kéo dài khoảng 67 giây.

Không suy diễn mọi scale-down đều gây lỗi. Pilot chưa đủ randomized/counterbalanced evidence.

## 4.6. D3

Một cặp Pareto matched workload:

- Seed 11001.
- 600 giây/arm.
- 1800 registered arrivals/arm.
- Recommendationservice 1→2 so với HOLD.
- Anchor 240 giây.
- Baseline được restore sau thử nghiệm.

Historical receipts:

- API request khoảng 243,434 giây.
- API ACK khoảng 243,758 giây.
- Report cũ ghi Ready khoảng 309,189 giây.
- First sampled Available khoảng 312,953 giây.

Phải kiểm tra lại raw lifecycle receipt trước khi khẳng định exact Ready timestamp; sampled Available không đồng nghĩa Ready.

gRPC readiness probe có initial delay khoảng 60 giây, period 5 giây.

Matched UP/HOLD latency difference:

- Pre-period: +4,176 ms.
- Transition: −2,226 ms.
- Window 300–600 giây: +2,013 ms.

Một pair không đủ chứng minh causal effect tổng quát. Window sau 300 vẫn chứa khoảng trước sampled availability.

Không dùng D3 làm bằng chứng phương pháp đã vượt HPA.

## 4.7. Measurement semantics — tuyệt đối không nhầm

Các đại lượng sau khác nhau:

- Planned arrival events.
- HTTP client operations.
- Internal RPC.
- Jaeger sampled spans.
- Sampled RPS.
- True offered demand.
- Modeled client-equivalent work.
- HTTP outstanding requests.
- Simulator fluid backlog.

CPU usage khác CPU requests và CPU limits.

Available khác Ready, desired và physical replicas.

Mean của các bin-level p95 khác p95 gộp của toàn episode.

Sampled frontend server p95 khác client-side end-to-end p95.

Missing telemetry khác observed zero.

Redis zero-fill chỉ là convention legacy, không chứng minh Redis không có traffic.

Telemetry phải causal, complete và đúng alignment thời gian. Không shift timestamp tùy ý chỉ vì làm đẹp lag correlation.

---

# PHẦN 5. DEEP LEARNING — GAT–GRU

## 5.1. Lịch sử thiết kế

Đề tài từng trải qua:

- Replica regression.
- Node-only GRU/LSTM.
- Graph GAT.
- Edge-aware GAT.
- Temporal GRU.
- Node feature ablation.
- Graph topology ablation.
- Edge feature subsets.
- Shuffled graph và edge controls.
- Hyperparameter optimization.
- D0→D1 domain adaptation.
- Two-head simplified observation candidate.

Đã quyết định giữ frozen model contract v01, không promote các nhánh v02/3-feature khi parity và measurement support chưa đủ.

## 5.2. Frozen input/output contract

Node tensor:

```text
[B, 18, 11, 10]
```

Edge tensor:

```text
[B, 18, 15, 3]
```

10 node features:

```text
rps_in
rps_in_delta
rps_per_replica
latency_p50_ms
latency_p95_ms
cpu_cores
mem_mib
net_rx_kBps
net_tx_kBps
replicas
```

3 edge features:

```text
call_rate
call_ratio
edge_latency_p95_ms
```

18 time bins, mỗi bin 10 giây.

180 giây history.

Output:

```text
[B, 6, 11, 2]
```

Targets:

```text
rps_in, cpu_cores
```

Horizons:

```text
+10s, +20s, +30s, +40s, +50s, +60s
```

PPO sử dụng +30s và +60s cho 10 controlled services.

40 forecast features:

```text
10 services x 2 horizons x 2 targets
```

Theo thứ tự mỗi service:

```text
CPU30, RPS30, CPU60, RPS60
```

GAT–GRU sử dụng spatial graph attention với edge attributes và temporal GRU. Không coi attention weight là bằng chứng causal bottleneck.

Forecast phụ thuộc vào observation do chính policy tạo ra. Không precompute một forecast cố định theo arrival trace rồi dùng chung cho mọi policy.

## 5.3. Frozen model

```text
final_gatgru_finetuned.pt
```

SHA256:

```text
7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c
```

D1 fine-tuning:

- 2002 training windows.
- 14 epochs.
- Huber loss.
- LR khoảng 5,35e-5.
- Weight decay khoảng 1,88547e-6.
- Batch size 32.
- Gradient clip 1.
- D0 scalers frozen.
- Final seed 2026.

Train loss khoảng 0,027303 → 0,014484.

Train loss không phải held-out forecasting accuracy.

## 5.4. Forecasting evidence

D0 historical validation:

| Model | RPS MAE | CPU MAE |
|---|---:|---:|
| Persistence | 1,3166 | 0,02227 |
| LSTM | 0,9955 | 0,01391 |
| GAT–GRU | 1,0101 | 0,01368 |

Five-seed experiment:

| Variant | RPS MAE | CPU MAE |
|---|---:|---:|
| LSTM24 | 0,97867 | 0,013872 |
| LSTM18 | 0,99611 | 0,013917 |
| GAT24 | 1,00413 | 0,013667 |
| GAT18 | 1,00932 | 0,013671 |

Selected D0 TEST historical:

- CPU MAE: 0,012718 ± 0,000153.
- CPU RMSE: 0,036282 ± 0,000621.
- RPS MAE: 0,987760 ± 0,012423.
- RPS RMSE: 2,974199 ± 0,029794.

Không khẳng định GAT–GRU vượt LSTM trên mọi metric.

Domain transfer D0→D1 từng cho thấy GAT +30s RPS MAE khoảng 2,197, trong khi persistence khoảng 1,149. Vì vậy cần D1 adaptation.

**Quyết định hiện tại: giữ frozen GAT–GRU. Không retrain DL chỉ vì PPO chưa ổn định.**

---

# PHẦN 6. LỊCH SỬ PHÁT TRIỂN RL ENVIRONMENT

Environment là nút thắt lớn nhất của đề tài.

## 6.1. Grey-box v1–v11

Đã thử các hướng:

| Version | Nội dung |
|---|---|
| v1 | Graph load, replica lifecycle, infrastructure dynamics, surrogate observation |
| v2 | Continuous 10s ticks, timing alignment |
| v3 | Khôi phục capacity event evidence và startup calibration |
| v4 | Sửa giả định hard capacity lấy từ latency onset |
| v5 | Align pressure/overflow features |
| v6 | Finite-sample p95 approximation |
| v7 | MDN latency surrogate, TRAIN-inner calibration |
| v8 | Đồng nhất RPS semantics, EMA, OOF diagnostics |
| v9 | Residual calibration |
| v10 | Workload routing, Ready vectors, action sensitivity |
| v11 | Action support, masks, conditional/autonomous diagnostics |

Một số phiên bản báo cáo 14/17 gates, nhưng schema của gates từng thay đổi. Không dùng tỷ lệ đó làm thước đo physical fidelity.

ON/OFF latency calibration vẫn là vấn đề ở nhiều phiên bản.

HGB/ExtraTrees ON/OFF candidate không ổn định trên leave-one-run-out evaluation, đã bị loại.

## 6.2. Các nhánh data-driven từng thử

- Restricted action-support environment.
- Phase ARX/Ridge.
- Fixed-step transition models.
- History-only versus action-aware regression.
- Grey-box transition regressors.
- Profile lookup/interpolation.
- CPU-oriented environment.
- Reference replay.
- Graph-structured resource-aware simulator.
- Request-stage simulator.

Các vấn đề thường gặp:

- Action support quá ít.
- Dữ liệu chủ yếu HOLD và UP.
- Thiếu isolated DOWN.
- Conditional prediction tốt không đồng nghĩa autonomous rollout tốt.
- Factual replay không chứng minh counterfactual action response.
- Latency model bị confounding.
- Observation giả không tương thích với GAT–GRU.
- Request-stage simulator rất chậm, khoảng 3 FPS ở một số phiên bản.
- Không đủ dữ liệu để xác minh request-level physical dynamics.

Không quay lại xây dựng ARX/profile/MDN hoặc request-stage simulator từ đầu nếu không có evidence mới.

## 6.3. M7/GD066–GD075

Các vòng này tập trung vào:

- Feature lineage.
- Graph identity.
- Timestamp alignment.
- Readiness estimation.
- Causal history.
- Train/serve feature parity.
- Missing telemetry.
- Deployment observation contract.

Đã phát hiện raw node/edge coverage không đủ để chứng nhận một số observation contract mới.

D1 TRAIN edge-grid coverage khoảng 75,64%.

Một VALID run có edge-grid coverage khoảng 92,13%.

Redis server/edge thiếu dữ liệu không thể biến thành bằng chứng zero traffic.

V02 candidate chưa được promote.

GD075 revised quay lại v01 frozen GAT–GRU và 105D observation.

Engineering smoke PASS không phải scientific GO.

## 6.4. Reduced environment lineage

| Version | Thay đổi và kết quả |
|---|---|
| Reduced V1 | Aggregate fluid queue để tăng tốc |
| FAST V2 | Sửa terminal/truncation accounting |
| FAST V3 | Log normalization, hidden backlog, reward scaling |
| V3 Fresh | Train mới 65k steps, chưa giải quyết được vấn đề |
| V4 | Observable-only 105D, QoS replay calibration |
| V4.1 | Reward divisor 100→1, không giải quyết root cause |
| V4.2 | Bỏ arbitrary arrival augmentation |
| V4.2 Mixed Initial | Recorded/minimum initial modes |
| E07 | Thêm causal history 120D, thành 225D |
| E08 | Native workload diversity |
| E13 | Capacity ensemble |
| E18 | Balanced reset sampling |

Hiện sử dụng Reduced V4.2 cùng causal history và các extension được chấp nhận.

---

# PHẦN 7. ENVIRONMENT HIỆN HÀNH — EXACT CONTRACT

## 7.1. Time model

```text
Simulation tick:          10 giây
Control interval:         30 giây
Warm-up:                 180 giây
Episode decisions:        60
Control duration:       1800 giây
Total simulation:       1980 giây
Scale cooldown:           90 giây
Pod budget:               18
```

Budget 18 bao gồm Redis.

Mỗi controlled service có tối thiểu một replica.

`SIM_MAX_PER_SERVICE=None`.

Không có hard max 3 replicas/service trong thiết kế hiện tại. Replica normalization scale 3 không phải giới hạn vật lý.

Episode dùng time-limit truncation:

```text
terminated = False
truncated = steps >= 60
```

Không tự đổi sang terminal MDP hoặc thêm terminal backlog penalty khi chưa có căn cứ.

## 7.2. Physical state

Mỗi service có:

- Desired replicas.
- Ready replicas.
- Physical replicas.
- Pending lifecycle transitions.
- Last scale timestamp.

Invariant:

```text
ready <= desired <= physical
sum(physical) <= 18
```

Redis luôn bằng 1.

Scale-up:

- Tăng desired.
- Tăng physical ngay theo giả định mô hình.
- Ready tăng khi startup transition hoàn tất.

Scale-down:

- Giảm desired.
- Giảm Ready ngay.
- Physical giảm sau drain timer.

Startup timers có calibration hoặc fallback.

Drain mặc định 5 giây là candidate assumption, không phải đã xác minh chính xác mọi service.

Một số startup times hiện hành:

| Service | Startup candidate (s) |
|---|---:|
| frontend | 16,353 |
| adservice | 25 |
| cartservice | 26,580 |
| checkoutservice | 25 |
| currencyservice | 12,064 |
| emailservice | 25 |
| paymentservice | 25 |
| productcatalogservice | 6,475 |
| recommendationservice | 70,240 |
| redis-cart | 25 |
| shippingservice | 25 |

Không mô phỏng đầy đủ Pod IDs, kube-scheduler, image pulling, retries, HTTP errors và traffic draining.

## 7.3. Capacity model

Mỗi service có:

- CPU limit candidate.
- Idle CPU per Ready replica.
- Work coefficient per client-equivalent operation.
- CPU request per Pod.

Throughput capacity:

```text
capacity_i =
    max((LIMIT_i - IDLE_i) * ready_i, 0)
    / WORK_i

system_capacity = min_i(capacity_i)
```

Zero WORK được guard.

CPU model:

```text
CPU_i = min(
    IDLE_i * ready_i + WORK_i * served_rate,
    LIMIT_i * ready_i
)
```

CPU coefficients lấy từ TRAIN regression.

Không gọi chúng là measured saturation capacity.

Nominal bottleneck candidates ở một replica:

- Frontend khoảng 51,7924 client-equivalents/s.
- Currencyservice khoảng 51,2976 client-equivalents/s.

Near-capacity Pareto có thể chuyển bottleneck qua lại giữa hai services.

Đây là bottleneck của model, chưa phải causal bottleneck đã xác minh trên cluster thật.

## 7.4. Fluid queue

Offered work lấy từ causal lag mapping của planned arrivals:

```text
offered_rate = lag_matrix(arrivals)[bin] @ LAG[family]
```

LAG gồm 12 lag slots, hệ số nonnegative.

Với một interval dt:

```text
A = offered_rate * dt

completed = min(
    backlog + A,
    throughput_capacity * dt
)

backlog_next = max(
    0,
    backlog + A - completed
)
```

Conservation:

```text
total_arrived - total_completed - backlog ~= 0
```

Backlog area được tích phân piecewise-linear.

Estimated queue wait:

```text
wait_ms = 1000 * backlog / max(throughput_capacity, 1e-6)
```

Latency proxy:

```text
p95_proxy = observational_qos_model
            + queue_gain * wait_ms
```

Queue gain khoảng 0,02129475.

Đây là p95 proxy, không phải true request quantile.

QoS calibration sử dụng TRAIN. Replay MAE từng giảm khoảng 613,82→251,72ms sau refit, nhưng đây không phải independent validation.

## 7.5. Sensor model

Simulator tạo modeled telemetry cho GAT–GRU:

- CPU.
- Sampled RPS.
- RPS delta.
- Per-replica RPS.
- Latency estimates.
- Memory.
- Network.
- Replicas.
- Edge measurements.

RPS được xây dựng từ completed work, không trực tiếp là true offered demand.

Vì vậy khi hệ thống saturation, sampled RPS có thể không biểu hiện toàn bộ nhu cầu thực tế.

Đây là một giả thuyết về partial observability cần lưu ý.

Không thêm true backlog, future arrival plan hoặc exact capacity scenario ID vào deployment observation chỉ để agent dễ học.

## 7.6. Fidelity evidence

| Family | Autonomous p95 proxy MAE (ms) | CPU MAE | RPS MAE |
|---|---:|---:|---:|
| MMPP | 118,83 | 0,01390 | 0,30727 |
| NHPP | 872,59 | 0,02908 | 0,60775 |
| ON/OFF | 270,65 | 0,01787 | 0,44189 |
| Pareto | 406,83 | 0,03392 | 0,97136 |

NHPP latency fidelity là một hạn chế lớn.

Conditional sensor fit từng dùng observed completion và Available proxy, nên không được dùng làm bằng chứng autonomous model chính xác.

CPU simulator-to-real forecast gap ratio từng:

- +30s: 1,474757.
- +60s: 1,262987.

RPS:

- +30s: 0,697966.
- +60s: 0,729571.

Các tỷ lệ này không phải universal acceptance gate.

Environment hiện là **research candidate simulator**, chưa phải fully validated physical digital twin.

---

# PHẦN 8. ACTION SPACE VÀ OBSERVATION

## 8.1. Action space

```text
Discrete(21)
```

Action 0 là HOLD.

Mỗi service có hai actions DOWN/UP.

| Service | DOWN | UP |
|---|---:|---:|
| frontend | 1 | 2 |
| adservice | 3 | 4 |
| cartservice | 5 | 6 |
| checkoutservice | 7 | 8 |
| currencyservice | 9 | 10 |
| emailservice | 11 | 12 |
| paymentservice | 13 | 14 |
| productcatalogservice | 15 | 16 |
| recommendationservice | 17 | 18 |
| shippingservice | 19 | 20 |

Mỗi decision thay đổi tối đa một service.

Action mask chỉ biểu diễn physical feasibility:

- Service stable.
- Không có pending transition.
- Cooldown đã hết.
- DOWN chỉ khi desired > 1.
- UP chỉ khi còn physical budget.

Không mask action dựa trên CPU/RPS cao hay thấp, forecast, backlog hoặc service được cho là quan trọng.

Invalid action được chuyển về HOLD và ghi nhận. MaskablePPO phải tránh invalid actions.

## 8.2. Joint action debate

Đã từng xem xét:

```text
MultiDiscrete([3] * 10)
```

Không gian joint action trước constraints:

```text
3^10 = 59.049
```

Independent component masks không tự bảo đảm global physical budget.

Nếu làm joint actions cần:

- Constrained joint distribution.
- Atomic admission semantics.
- Lifecycle synchronization.
- Correct physical budget accounting.
- Reward cho số operations thực sự thực hiện.
- Không giả định DOWN giải phóng physical budget ngay.

Đã có simulator evidence cho lợi ích của coalescing một số actions, nhưng chưa đủ chứng minh joint PPO hoặc real concurrent scaling tốt hơn.

**Quyết định hiện hành: giữ Discrete(21), đủ 10 controlled services.**

## 8.3. Base observation 65D

Mỗi controlled service 6 features:

```text
CPU usage / physical CPU requests
Sampled RPS mean over last 30s
Desired replicas
Ready replicas
Physical replicas
Remaining cooldown fraction
```

10 × 6 = 60.

5 global features:

```text
Frontend sampled RPS 30s
Frontend latest sampled span p95
Frontend RPS trend
Redis CPU utilization
Frontend span presence
```

Tổng 65D.

## 8.4. Predictive observation 105D

```text
65 operational features
+ 40 GAT-GRU forecast features
= 105D
```

## 8.5. Causal history extension 120D

Được thêm từ E07.

Sử dụng cùng 18 causal node history bins đã có cho GAT–GRU.

Chia thành 6 blocks, mỗi block 30 giây.

Mỗi block:

```text
10 controlled services x CPU/RPS
```

Tổng:

```text
6 x 10 x 2 = 120D
```

Thứ tự:

```text
oldest block
-> controlled service
-> CPU/RPS
```

Không thêm telemetry channel mới.

Không sử dụng hidden backlog.

Normalization:

```text
log1p(mean / TRAIN scale)
```

## 8.6. Observation cuối cùng

Predictive PPO:

```text
65 + 40 + 120 = 225D
```

Persistence PPO:

```text
65 + 40 + 120 = 225D
```

Reactive PPO:

```text
65 + 120 = 185D
```

Persistence sử dụng latest sampled CPU/RPS lặp lại cho +30s/+60s.

Không dùng actual future CPU/RPS làm persistence.

Reactive loại forecast slots nhưng vẫn giữ causal history.

Predictive và Persistence có input dimension giống nhau; Reactive ít hơn 40 features, cần ghi nhận khác biệt parameter count.

## 8.7. Normalization

Fixed TRAIN-derived scales.

```text
sign(raw) * log1p(abs(raw) / scale)
```

Slot trend được phép signed.

Không hard upper clipping các observation values.

Forecast clamp nonnegative.

Không tự thêm VecNormalize khi chưa kiểm tra vấn đề normalization thực sự.

---

# PHẦN 9. REWARD FUNCTION

Exact reward hiện hành:

```python
slo = (
    x["qos_loss"] + x["mean_backlog"]
) / BASE_OPS

cost = max(
    0.0,
    (
        x["cost"] / CONTROL_SECONDS
        - REQUEST.sum()
    ) / REQUEST.sum()
)

churn = float(applied != 0) / 10.0

reward = -(
    0.8 * slo
    + 0.2 * cost
    + 0.02 * churn
)
```

Trong đó:

```text
BASE_OPS = 1134
REWARD_SCALE = 1.0
DEADLINE_MS = 1623.1597898351897
```

QoS loss:

```text
sum over bins:
    offered_rate
    * bin_duration
    * max(0, p95_proxy / deadline - 1)
```

Cost là incremental CPU-request occupancy so với minimum replicas.

Resource penalty bằng 0 không có nghĩa không sử dụng tài nguyên.

Một scaling operation bị penalty:

```text
0.02 / 10 = 0.002
```

Không có reversal-specific penalty.

Không có HTTP error model trong reward.

Không có hidden backlog observation dù backlog xuất hiện trong reward.

Nguyên tắc:

**Không chỉnh reward chỉ nhằm ép agent HOLD nhiều hơn, scale-up nhiều hơn, giảm reversals hoặc tập trung vào frontend/currencyservice.**

Chỉ sửa objective nếu có căn cứ về lỗi định nghĩa, double-counting, đơn vị, mục tiêu thực tế hoặc cost model.

Reward âm vì là negative penalty. Giá trị gần 0 hơn là tốt hơn.

Không ép reward phải nằm trong [-1,1].

---

# PHẦN 10. PPO IMPLEMENTATION VÀ STABILITY PROTOCOL

## 10.1. Algorithm

SB3-Contrib MaskablePPO.

Current hyperparameters:

```python
policy = "MlpPolicy"

net_arch = [128, 128]

n_envs = 1
n_steps = 2048
batch_size = 64
n_epochs = 5

gamma = 0.99
gae_lambda = 0.95
clip_range = 0.2
ent_coef = 0.005
max_grad_norm = 0.5
target_kl = 0.03

target_total_timesteps = 245760
rollout_chunk = 8192
```

Value coefficient dùng mặc định SB3 nếu source không ghi khác.

LR:

```text
Initial: 3e-4
Decay start: 65536 steps
Decay end: 196608 steps
Floor: 3e-5
```

Schedule thực hiện theo absolute completed timesteps tại chunk boundaries, không phải tiến độ cục bộ của từng `.learn()`.

Entropy coefficient hiện giữ constant 0,005.

## 10.2. Stability gate

Mỗi 8192 training steps:

- Evaluate 8 known development cases.
- 4 families ×2 initial modes.

Fixed probe:

- 480 observations/masks.
- Được lấy từ checkpoint ở 32768 steps.

Xem năm checkpoints cuối.

Mean return range:

```text
max(mean_returns) - min(mean_returns)
```

Yêu cầu:

```text
mean_range <= max(
    0.10,
    0.05 * abs(median(mean_returns))
)
```

Max case range:

```text
max_over_cases(
    max(last5_case_returns)
    - min(last5_case_returns)
) <= 0.25
```

Deterministic action agreement:

```text
minimum adjacent fixed-probe agreement >= 0.90
```

Minimum steps 65536.

Floor-window yêu cầu đủ năm checkpoints sau LR decay. Earliest eligible stop khoảng 237568.

Fixed-budget runs vẫn lấy checkpoint cuối tại 245760, không chọn best development checkpoint.

Gate là operational stability criterion, không phải mathematical proof of convergence.

Một policy all-HOLD có thể ổn định nhưng chất lượng rất kém.

Phải kiểm tra thêm:

- QoS.
- Mean/terminal backlog.
- Resource consumption.
- Scaling operations.
- Reversals.
- Workload-specific behavior.
- Sensitivity.
- Invalid actions.

Không nới lỏng ngưỡng sau khi thấy kết quả xấu.

## 10.3. PPO diagnostics

Theo dõi:

- Approximate KL.
- Clip fraction.
- Explained variance.
- Entropy loss.
- Policy gradient loss.
- Value loss.
- Update statistics.
- Action probability margin.
- Action masks.
- Rollout family composition.

Explained variance cao không chứng minh critic đúng ở các rare critical states.

KL thấp không chứng minh policy optimal.

Action agreement cao trên fixed observations không chứng minh closed-loop trajectory ổn định.

Training stochastic sampling khác deterministic argmax evaluation.

Không kỳ vọng training reward tăng đơn điệu.

---

# PHẦN 11. LỊCH SỬ TỐI ƯU PPO TRƯỚC E07

## 11.1. Initial experiments

Reduced V4 initial return khoảng −6,1294.

Train 32768 steps từng cho kết quả tệ hơn initial.

V4.1 đổi reward divisor 100→1, vẫn không giải quyết.

V4.2 bỏ arbitrary arrival multiplier augmentation 0,8–1,2.

Kết quả cải thiện:

- Best khoảng −2,725.
- Latest khoảng −2,7496.

Mixed Initial sử dụng recorded/minimum reset 50/50, giúp agent trải nghiệm cả nhu cầu scale-up và scale-down.

## 11.2. Fixed LR

Seed2026, rollout512, 262144 steps.

- Best: −1,542017.
- Final: −1,611374.
- Mean range: 0,622917.
- Max case range: 4,181917.
- Agreement: 97,29%.
- Plateau FAIL.

NHPP là một nguyên nhân lớn.

## 11.3. Absolute LR annealing

Seed2026, rollout512.

- Best: −1,5548.
- Latest: −1,7011.
- Mean range: 0,0699.
- Max case range: 0,4574.
- Agreement: 98,33%.
- Plateau FAIL.

Stability cải thiện đáng kể, nhưng 1/8 known cases vẫn fail.

Không coi latest return thấp hơn là LR schedule hoàn toàn vô ích.

## 11.4. Large Rollout 2048

Các rollout512 trước đó:

- 137/512 buffers thiếu ít nhất một family.
- 101/512 buffers có một family chiếm trên 50%.

Tăng rollout lên 2048.

Seed2026:

- Best: −1,463593.
- Final: −1,489141.
- Mean range: 0,023115.
- Max case range: 0,224395.
- Agreement: 99,5833%.
- Plateau PASS.

Chất lượng Pareto cũng cải thiện, giảm đáng kể operations/reversals trong known cases.

Nhưng fresh seeds2027/2028 đều FAIL.

Tổng cộng chỉ 1/3 seeds pass cùng protocol.

Vì vậy không có bằng chứng stability tái lập qua seeds.

## 11.5. Late entropy annealing

Seed2028.

Entropy .005 giảm dần về 0 ở cuối training.

- Latest: −1,843451.
- Mean range: 0,288505.
- Max case range: 2,268924.
- Agreement: 99,375%.
- Plateau FAIL.

Không promote entropy annealing.

Giữ entropy constant 0,005.

## 11.6. Phát hiện argmax sensitivity

Historical critical-state audit đã tìm thấy một trường hợp Pareto minimum:

Checkpoint 212992:

```text
UP currency probability: 49,83%
HOLD probability:        39,31%
Return:                  -2,3991548
```

Checkpoint 221184:

```text
UP currency probability: 27,26%
HOLD probability:        57,25%
Return:                  -4,0603189
```

Thay đúng một action bằng một legal UP trong simulator rồi tiếp tục policy cũ từng tái tạo return khoảng −2,3991548.

Đây là bằng chứng simulator cho thấy một thay đổi action tại critical state có thể gây khác biệt lớn về closed-loop return.

Không phải causal evidence trên cluster thật.

Không dùng action đó làm expert label để ép PPO chọn UP.

---

# PHẦN 12. E07 — CAUSAL HISTORY 225D

Giả thuyết: 105D không giữ đủ control-relevant temporal information.

Thêm 120D causal CPU/RPS history.

Seed2028.

- Best return: −1,4617.
- Latest: −1,58844.
- Mean range: 0,007424.
- Max case range: 0,029697.
- Action agreement: 99,5833%.
- Plateau PASS.

Runtime khoảng 40 phút 36 giây.

Tuy nhiên Pareto còn oscillation:

- 82 scaling operations trên hai known Pareto cases.
- 75 reversals.
- 74 reversals tại đúng cooldown 90 giây.

Một chu kỳ phổ biến:

```text
UP frontend
UP currency
HOLD
DOWN frontend
DOWN currency
HOLD
```

Lặp theo chu kỳ 180 giây.

Đã thử replay cắt một số đoạn thành HOLD, cho thấy một số scaling cycles không tối ưu nhưng không phải tất cả.

E07 ổn định về return nhưng vẫn còn vấn đề policy quality.

Giữ causal history 225D vì có căn cứ và giá trị so với 105D, không coi đã giải quyết xong RL.

---

# PHẦN 13. E08 — NATIVE WORKLOAD DIVERSITY

## 13.1. Giả thuyết

7 PPO fit runs chỉ có 4 unique arrival realizations.

Rollout family diversity đã cải thiện nhưng within-family diversity còn thấp.

## 13.2. Thay đổi

Sinh 32 native training traces mỗi family.

Training seeds:

```text
930001–930032
```

Development seeds:

```text
940001–940008
```

Native multipliers:

- MMPP: 0,5.
- NHPP: 0,75.
- ON/OFF: 1,25.
- Pareto: 2,464942.

Training bank:

```text
4 original trace slots
+ 128 generated traces
= 132 slots
```

Synthetic development:

```text
8 traces/family x 4 families = 32
32 x 2 initial modes = 64 episodes
```

Synthetic traces không dùng để fit calibration.

Generator source hash lịch sử khác bản vendor nhưng 11/11 original runs có exact event/bin count parity.

## 13.3. Kết quả

- Best: −1,5876.
- Latest: −2,0420.
- Mean range: 0,1441.
- Max case range: 0,7623.
- Agreement: 97,71%.
- Plateau FAIL.

Synthetic development:

| Metric | E07 | E08 |
|---|---:|---:|
| Return | −1,158450 | −1,143691 |
| Mean backlog | 14,2489 | 11,9689 |
| Terminal backlog | 4,6409 | 4,9957 |
| Resource cost | 2849,94 | 2868,96 |
| Reversals | 12,063 | 11,219 |

NHPP cải thiện, Pareto xấu đi.

Native diversity có giá trị nhưng chưa chữa được instability.

Giữ native workload bank.

E08 từng crash sau training vì environment admission không chấp nhận synthetic development items. Sau đó phục hồi inference bằng chính models đã train, sửa admission và thêm preflight vào các notebook mới.

Không lặp lại lỗi này.

---

# PHẦN 14. E09 — CAUSAL CLIENT FLOW 227D

Thêm hai features:

- Previous 30s modeled client start rate.
- Previous 30s completion rate.

225D → 227D.

Không thêm hidden backlog.

Kết quả:

- Best: −1,9359.
- Latest: −2,0160.
- Mean range: 0,0945.
- Max case range: 0,5754.
- Plateau FAIL.

Synthetic mean return:

```text
E08: -1,143691
E09: -1,1481
```

NHPP xấu đi trong nhiều cases, Pareto cải thiện một phần.

Terminal backlog E09 tăng.

PPO diagnostics cuối run không cho thấy numerical instability nghiêm trọng:

- KL khoảng 0,001195.
- Clip fraction khoảng 0,010913.
- Explained variance khoảng 0,988289.
- Entropy loss khoảng −0,180880.

**Quyết định: không promote 227D. Quay lại 225D.**

Live deployable equivalent của offered demand cũng chưa được xác minh.

---

# PHẦN 15. E10 — STRUCTURAL DIAGNOSTICS

Không train PPO.

## E10-A

160 Pareto windows, mỗi window 180 giây.

So sánh:

- Original 6 actions.
- 6 HOLD actions từ cùng initial state và arrivals.

Kết quả:

- 73/160 HOLD cải thiện return.
- 61/160 đồng thời có cùng final replica vectors và không tăng terminal backlog.
- 23/160 đồng thời không xấu hơn mean backlog và latency proxy.

Kết luận:

Có những đoạn scaling không cần thiết, nhưng không thể xem tất cả reversals là vô ích.

Không ép HOLD bằng reward.

## E10-B

Coalesce 468 feasible adjacent actions của distinct services để dispatch sớm hơn.

Pareto:

```text
Sequential return: -2,5584
Coalesced return:  -2,3290
```

15/16 Pareto episodes cải thiện.

Backlog giảm khoảng 18,69%.

Kết quả cho thấy joint-action relevance trong simulator nhưng không chứng minh joint PPO sẽ học tốt hơn.

Người dùng quyết định giữ Discrete(21).

---

# PHẦN 16. E11–E13 — CAPACITY SENSITIVITY

## 16.1. E11

Structural audit về:

- Single versus joint actions.
- Capacity coefficients.
- Resource constraints.
- Startup lifecycle.
- Action feasibility.

Các capacity fits từ D1 chưa phải saturation identification.

E11 refit capacity gần:

```text
Frontend original: 51,7924
Currency original: 51,2976

Frontend refit:    53,5552
Currency refit:    53,0809
```

Leave-one-run-out sensitivity:

- Frontend: khoảng 51,2028–58,2996.
- Currency: khoảng 48,1097–56,8659.

Không tự chọn capacity thuận lợi nhất cho Predictive.

## 16.2. E12

Inference-only robustness audit trên checkpoints E07/E08/E09.

432 policy episodes và 720 static references trong historical audit.

Cho thấy:

- Policy nhạy với capacity assumptions.
- Pareto oscillation thay đổi giữa scenarios.
- Một số static configurations vượt PPO.
- Không đủ căn cứ sửa một hệ số CPU riêng lẻ.

## 16.3. E13 — Capacity ensemble

Train fresh seed2028.

Thay vì chỉ train original capacity, mỗi training episode chọn một trong 9 coefficient sets:

```text
original
refit_all
leave_one_out_0be3821898ff1bf27850
leave_one_out_1dd565e9b789d6b6cb22
leave_one_out_294e916740b8975d3498
leave_one_out_2f99bf4a758a62afec6e
leave_one_out_36a2426ee8d787dc2ae3
leave_one_out_37bac30acf5e38fa82af
leave_one_out_757704ff4222a6ff69c2
```

Không đưa scenario ID vào observation.

Đây là TRAIN-derived domain/model sensitivity ensemble, không phải empirical probability distribution của physical capacity.

Giữ reward, actions, GAT–GRU và 225D.

## 16.4. E13 kết quả

Latest known return:

```text
-2,152549
```

Last five means:

```text
-2,433281
-2,448289
-2,445114
-2,273377
-2,152549
```

Plateau:

```text
Mean range:     0,295740
Mean tolerance: 0,121664
Max case range: 1,958923
Agreement:      0,977083
FAIL
```

Nominal synthetic 64 episodes:

- Return: −1,089888.
- Mean backlog: 12,365597.
- Terminal backlog: 5,733988.
- p95 proxy: 827,284ms.
- Cost: 2853,550781 core-seconds.
- Operations: 13,21875/episode.
- Reversals: 9,359375/episode.

So sánh robustness 144 episodes:

| Policy | Return | Worst scenario | Mean backlog | Terminal backlog | Cost | Reversals |
|---|---:|---:|---:|---:|---:|---:|
| E07 | −1,363009 | −4,292926 | 19,0296 | 4,3174 | 2848,03 | 11,6736 |
| E08 | −1,334279 | −3,272046 | 17,1012 | 2,6464 | 2859,58 | 11,0069 |
| E09 | −1,376575 | −3,396728 | 17,3210 | 3,1677 | 2866,43 | 11,1111 |
| E13 | −1,245539 | −2,771398 | 16,8485 | 1,5884 | 2842,41 | 8,5000 |

E13 có lợi ích robustness rõ trong candidate simulator so với E08.

Nhưng plateau vẫn fail.

Giữ capacity ensemble, không tuyên bố convergence.

---

# PHẦN 17. E14 — MULTI-SEED CONFIRMATION

Train hai Predictive PPO mới:

- Seed2026.
- Seed2027.

Seed2028 lấy historical E13 result để so sánh.

Tổng new steps:

```text
491520
```

Kết quả plateau:

| Seed | Mean range | Max case range | Agreement | Result |
|---|---:|---:|---:|---|
| 2026 | 0,145623 | 0,881271 | 98,125% | FAIL |
| 2027 | 0,562782 | 1,875820 | 98,750% | FAIL |
| 2028 | 0,295740 | 1,958923 | 97,708% | FAIL |

Cả ba Predictive models không đạt operational stability.

Pareto behavior khác đáng kể theo seed:

- Có seed scale rất nhiều.
- Có seed gần như HOLD.
- Không tái lập được một policy behavior ổn định và tốt.

**Không được coi E14 là lý do đủ để promote multi-seed protocol.**

Artifact:

```text
E14.ipynb
results (21).zip
E14_EVIDENCE_AND_E15_PROTOCOL.md
```

---

# PHẦN 18. E15 — TARGETED DIAGNOSTICS, KHÔNG TRAIN

## 18.1. E15-D0 — Controllability audit

Mục tiêu: phân biệt environment không có khả năng điều khiển tốt với PPO chưa học được policy tốt.

Đã thực hiện:

- 432 episodes.
- 25920 decisions.
- Prefix HOLD counterfactuals.
- Static target allocations.
- Matched simulator replays.

Phát hiện:

- Một số static configurations vượt PPO.
- Giảm reversals không nhất thiết cải thiện return.
- Legal UP actions và phối hợp frontend/currency có thể mang lại lợi ích.
- Environment còn controllability trong phạm vi candidate simulator.

Worst LOO static 11 Pods có return khoảng −94,6842, trong khi thêm một currency replica có thể đưa return khoảng −2,3388.

Đây là extreme model sensitivity, không phải real cluster saturation proof.

Artifact:

```text
E15_D0_CONTROLLABILITY_AUDIT.ipynb
results (22).zip
```

## 18.2. E15-D1-R1 — Observability and action-history audit

Không PPO training.

- 1728 states.
- 19791 branches.
- 6912 matched scenario pairs.
- 4 held-trace-out folds.

So sánh các representations:

| Observation candidate | Critical regret | Reduction vs base |
|---|---:|---:|
| Base 225D | 0,0176569 | — |
| Action 236D | 0,024451 | −38,48% |
| Ready history 245D | 0,020709 | −17,28% |
| Action 247D | 0,017286 | +2,10% |
| Compact 267D | 0,028313 | −60,35% |
| History 417D | 0,024130 | −36,66% |
| Privileged 276D | 0,023245 | −31,65% |

0/6 candidates pass screen.

247D cải thiện nhỏ, chỉ 2/4 folds.

Screen yêu cầu đủ improvement, consistency và không làm xấu NHPP/Pareto.

Không promote.

Posthoc findings:

- 498/6912 matched pairs có action conflict material >0,02.
- Không tìm thấy exact identical 225D observations giữa những states đó.
- Scenario classification từ base225 khoảng 67,48%.
- Action247 khoảng 68,29%.
- History-only khoảng 11,11%.

Không đủ bằng chứng exact observation aliasing hoặc action history sẽ chữa instability.

Artifact:

```text
E15_D1_R1_SHORT_HISTORY_AUDIT.ipynb
results (23).zip
```

## 18.3. E15-D2 — Continuation-aware audit

Mục tiêu: kiểm tra liệu first-action labels dựa trên HOLD continuation có bỏ qua action complementarity hay không.

- 256 anchor states.
- 28762 two-action branches.
- 2750 first-action labels.
- 1600 replay decisions.
- Cùng horizon 120 giây.

G1: một action rồi HOLD.

G2: hai sequential legal actions rồi HOLD.

Kết quả:

- 99/256 states có continuation gain >0,02.
- 6/256 states có material action rank loss >0,02.
- Các rank changes material đều thuộc Pareto.

247D candidate fail cả bốn screens.

Best relative reduction chỉ khoảng 3,03%, không đạt gate.

Không promote recurrent PPO/action-history extension.

Không tạo E15-D3 chỉ để tiếp tục nhánh đã fail.

Artifact:

```text
E15_D2_CONTINUATION_AWARE_AUDIT.ipynb
results (24).zip
```

---

# PHẦN 19. E16-P0 — OFFLINE PHYSICAL EVIDENCE AUDIT

Codex audit repository và các data gốc hiện có.

Kết luận:

```text
NO_ACTIONABLE_CORRECTION
```

Bằng chứng:

- 7 fit runs.
- 1435 points/service.
- Rank 2 CPU regressions.
- Refit numerical error khoảng 3,13e-16.
- Scaled condition numbers khoảng 4,27–4,98.
- 24485 client snapshots.
- 1077 bins có starts > completions.

Starts > completions không tự chứng minh overload.

Observed max outstanding requests khoảng 39–244 theo run.

CPU/limit ≥0,9 chỉ có ít stable snapshots:

- Frontend: 7.
- Currencyservice: 36.

Không đủ dữ liệu để xác minh saturation capacity.

Không có validated deployable true demand counter.

Không đủ matched intervention evidence để sửa physical dynamics có căn cứ.

P0 coefficient fits không hoàn toàn giống E13 ensemble. Không tự thay thế E13 bằng P0 refit vì sẽ làm mất matched protocol.

Artifact:

```text
E16_P0_EVIDENCE.zip
```

Không thu thêm metrics ở bước hiện tại.

---

# PHẦN 20. E16-B1/B2 — PRELIMINARY MATCHED BASELINES

Đã thực hiện mặc dù Predictive PPO chưa đạt stability.

Do đó giữ kết quả như developmental evidence, không coi là final scientific comparison.

## 20.1. E16-B1

Train từ đầu:

- Persistence PPO seed2028.
- Reactive PPO seed2028.

Tổng 491520 steps.

Runtime khoảng 2418,94 giây.

Single-seed pilot cho thấy Predictive có lợi ích trước hai baselines trên một số panels.

## 20.2. E16-B2

Train từ đầu:

- Persistence seed2026.
- Reactive seed2026.
- Persistence seed2027.
- Reactive seed2027.

Tổng 983040 steps.

Runtime khoảng 6489,23 giây.

Historical Predictive E13/E14 làm đối chứng.

8/8 latest PPO binary hashes có thể kiểm tra ở thời điểm audit, E13 original archive seed2028 thiếu trong runtime.

Các matched reset inventories seed2026/2027 được đối chiếu chính xác giữa ba phương pháp. Seed2028 lúc đó chỉ đối chiếu được cặp baselines.

## 20.3. Kết quả tổng hợp

| Panel | Predictive | Persistence | Reactive |
|---|---:|---:|---:|
| Known | −2,276372 | −2,341510 | −2,462844 |
| Synthetic | −1,193667 | −1,259262 | −1,795668 |
| Robustness | −1,467625 | −1,362030 | −2,441918 |

Nominal synthetic:

- Predictive penalty thấp hơn Persistence khoảng 5,21%.
- Predictive penalty thấp hơn Reactive khoảng 33,53%.

Robustness:

- Predictive penalty cao hơn Persistence khoảng 7,75%.
- Predictive penalty thấp hơn Reactive khoảng 39,90%.

Predictive không thắng nhất quán trước Persistence.

Tất cả 9 PPO models báo cáo plateau FAIL.

Không cherry-pick seed2028.

Artifact:

```text
E16_B1_MATCHED_BASELINE_PILOT.ipynb
results (25).zip

E16_B2_MATCHED_BASELINE_MULTISEED.ipynb
results (26).zip
```

---

# PHẦN 21. E17 — FRESH MULTI-SEED AND LOCKED EVALUATION

## 21.1. Lịch sử notebook

E17 ban đầu thiết kế inference-only:

```text
E17_LOCKED_SYNTHETIC_EVALUATION.ipynb
E16_EVAL_8_MODELS.zip
E13.zip
```

Lỗi do thiếu checkpoint ZIP input trên Kaggle.

Sau đó E17-R1 early preflight, vẫn gặp missing input.

Người dùng nhắc lại quy tắc fresh training.

Tạo:

```text
E17_FRESH_TRAIN_AND_LOCKED_EVAL.ipynb
```

Train tất cả chín PPO models từ đầu ngay trong một notebook.

Không phụ thuộc PPO weights cũ.

## 21.2. Execution

Ba policies:

```text
PREDICTIVE_PPO
PERSISTENCE_PPO
REACTIVE_PPO
```

Ba seeds:

```text
2026, 2027, 2028
```

Mỗi model 245760 steps.

Tổng:

```text
2211840 fresh training steps
```

Run manifest báo cáo:

```text
status = LOCKED_EVALUATION_COMPLETE
previous_ppo_checkpoint_loaded = false
evaluation_training_steps = 0
research_only = true
scientific_go = false
deployable = false
sealed_test_accessed = false
```

Runtime:

```text
12654,092 giây
= khoảng 3 giờ 31 phút
```

Training stage elapsed khoảng 11108,53 giây.

All three reset inventories matched theo manifest.

Không sử dụng kết quả này để tuyên bố scientific convergence.

## 21.3. Locked evaluation bank

40 synthetic traces mới, 10 mỗi family.

Seeds:

```text
920001–920010
```

Hai initial modes.

Chín capacity scenarios.

Chín PPO policies plus hai heuristic references:

```text
HOLD
MIN_LEGAL_DOWN
```

Tổng:

```text
7920 episodes
475200 decisions
```

Nominal:

```text
880 episodes
52800 decisions
```

Không phải native HPA.

Không phải sealed D1 TEST.

Capacity scenarios đã seen trong training.

Bank này đã được xem, không dùng cho E18 tuning hoặc gọi lại là blind final evaluation.

## 21.4. Plateau

```text
Predictive:  0/3 PASS
Persistence: 0/3 PASS
Reactive:    0/3 PASS

Total:       0/9 PASS
```

Quyết định chuyển sang multi-seed ở E17 là quá sớm theo flow người dùng.

Dù vậy, kết quả vẫn có giá trị chẩn đoán và cần giữ lại.

## 21.5. Predictive seed2028 chi tiết

Best:

```text
-1,9961431702
at 131072 steps
```

Latest:

```text
-2,2117040279
```

Last five known development mean returns:

| Steps | Mean return |
|---:|---:|
| 212992 | −2,5714694322 |
| 221184 | −2,7084548105 |
| 229376 | −2,0946328788 |
| 237568 | −2,0708396097 |
| 245760 | −2,2117040279 |

Final plateau diagnostics:

```text
Mean range: 0,6376152008
Mean tolerance: 0,1105852014
Max case range: 2,5344051745
Minimum adjacent probe agreement: 0,9645833333
Plateau: FAIL
```

E17 kém E13 về mean range và max case range.

## 21.6. Phân tích learning snapshots

MMPP và ON/OFF bốn known cases gần như không thay đổi return trong năm checkpoints cuối.

NHPP và Pareto gây material variability.

Pareto recorded:

| Steps | Return | Mean backlog | Operations |
|---:|---:|---:|---:|
| 212992 | −4,700499 | 83,2787 | 32 |
| 221184 | −4,596721 | 84,5603 | 27 |
| 229376 | −2,277493 | 25,4962 | 35 |
| 237568 | −2,166094 | 22,8644 | 35 |
| 245760 | −2,277493 | 25,4962 | 35 |

NHPP recorded:

| Steps | Return | Mean backlog |
|---:|---:|---:|
| 212992 | −5,536897 | 95,4788 |
| 221184 | −6,178748 | 116,6423 |
| 229376 | −5,477686 | 95,4788 |
| 237568 | −5,438213 | 95,4788 |
| 245760 | −6,188160 | 119,1961 |

Fixed-probe agreement cao nhưng closed-loop returns thay đổi đáng kể.

Không mặc định root cause là learning rate hoặc entropy.

## 21.7. Latest action ledger — 480 decisions

| Family/mode | Return | Operations | Reversals | Peak modeled backlog |
|---|---:|---:|---:|---:|
| MMPP recorded | −0,312053 | 8 | 3 | 0 |
| MMPP minimum | −0,172474 | 4 | 2 | 0 |
| NHPP recorded | −6,188160 | 9 | 3 | 1149,072 |
| NHPP minimum | −5,696163 | 6 | 4 | 1110,505 |
| ON/OFF recorded | −0,223816 | 5 | 0 | 0 |
| ON/OFF minimum | 0 | 0 | 0 | 0 |
| Pareto recorded | −2,277493 | 35 | 30 | 197,156 |
| Pareto minimum | −2,823475 | 35 | 33 | 449,641 |

Hai dạng failure:

**NHPP**

Policy có nhiều HOLD trong các giai đoạn tải tăng, modeled backlog tích lũy lớn.

**Pareto**

Policy thường xuyên luân phiên scale frontend và currencyservice.

Pareto recorded action counts:

```text
HOLD:           25
frontend DOWN:   8
frontend UP:     8
cart DOWN:       1
currency DOWN:   8
currency UP:     8
catalog DOWN:    1
recommend DOWN:  1
```

Pareto minimum:

```text
HOLD:           25
frontend DOWN:   9
frontend UP:     9
currency DOWN:   8
currency UP:     9
```

Không cấm các actions này một cách thủ công.

## 21.8. Locked paired results

Predictive minus baseline return:

| Panel | Baseline | Mean delta | Bootstrap CI 95% |
|---|---|---:|---|
| Nominal | Persistence | +0,2133137731 | [0,0179556; 0,5211806] |
| Nominal | Reactive | +0,5869832969 | [0,3113166; 0,8533974] |
| Ensemble | Persistence | −0,5530567433 | [−1,6326719; 0,3899391] |
| Ensemble | Reactive | +0,6587452814 | [0,4672879; 0,9433933] |

Nominal P–Persistence per-seed:

```text
2026: +0,1200657565
2027: +0,0804304674
2028: +0,4394450954
```

Ensemble P–Persistence per-seed:

```text
2026: -1,6621833011
2027: -0,4421989936
2028: +0,4452120647
```

Có nominal advantage trước Persistence trong panel này.

Nhưng không nhất quán trước capacity ensemble.

Chỉ ba training seeds, bootstrap inference còn hạn chế.

Không tuyên bố vượt Persistence tổng quát.

## 21.9. Evidence status

E17 artifact:

```text
results (27).zip
```

Khoảng 431MB.

Phiên ChatGPT cũ không tự mở được ZIP vì lỗi tool execution.

Người dùng cung cấp CSV/JSON rút gọn. AI đã đọc trực tiếp các file quan trọng:

```text
run_manifest.json
training_manifest.json
convergence_diagnostics.csv
learning_snapshots.csv
comparison_episodes.csv
evaluation_action_ledger.csv
paired_bootstrap_summary.csv
history_observation_contract.json
```

Có thể xác nhận các số liệu phía trên từ parsed files.

Chưa kiểm toán độc lập toàn bộ archive/binary hashes trong E17 vì lỗi công cụ.

---

# PHẦN 22. E18 — BALANCED RESET SINGLE-SEED

Đây là thí nghiệm gần nhất và công việc cần phân tích ngay.

## 22.1. Tại sao thực hiện E18?

Previous environment reset sample ngẫu nhiên có hoàn lại:

- 4 families.
- 33 trace slots/family.
- 2 initial modes.
- 9 capacity scenarios.

Tổng:

```text
4 × 33 × 2 × 9 = 2376 coarse reset slots
```

Mỗi training run:

```text
245760 / 60 = 4096 episodes
```

Nếu sampling đều IID có hoàn lại, số slots chưa gặp kỳ vọng:

```text
2376 * (1 - 1/2376)^4096
≈ 423
```

Khoảng 17,8% coarse grid.

Đây chỉ là lý thuyết. Phải đọc `reset_coverage.json` để biết original reset coverage thực tế.

Không được khẳng định sampling coverage là root cause của instability trước khi thấy kết quả.

## 22.2. Intervention

Thay reset sampling bằng shuffled full-factorial blocks.

```python
RESET_GRID = tuple(product(
    FAMS,
    range(33),
    INITIAL_MODES,
    CAPACITY_IDS
))
```

Block đầu:

```text
2376 episodes
```

Phủ đầy đủ tất cả slots.

Block thứ hai:

```text
1720 episodes
```

Lấy từ một permutation mới.

Mỗi coarse reset slot được gặp một hoặc hai lần trong tổng 4096 episodes.

Initial recorded source selection vẫn có variation trong mỗi family.

Balanced sampling không bảo đảm đầy đủ trajectory state coverage, không bảo đảm PPO hội tụ và không hoàn toàn kiểm soát tất cả nguồn biến thiên của recorded initial states.

## 22.3. Các thành phần giữ nguyên

```text
Predictive PPO only
Seed 2028
245760 steps
225D
Discrete(21)
All 10 controlled services
9 capacity scenarios
Original reward
Original learning-rate schedule
Original entropy
Original GAT-GRU
Original native workload bank
Original plateau thresholds
```

Không baseline.

Không multi-seed.

Không old PPO checkpoint.

Không D1 TEST.

Không locked E17 panel.

## 22.4. Additional diagnostics

Notebook tái dựng OLD_PLAN và BALANCED_PLAN.

Outputs:

```text
reset_coverage.json
balanced_reset_plan.csv
training_episode_inventory.csv
```

Sau training:

```python
actual == BALANCED_PLAN
```

Phải kiểm tra 4096 completed episodes đúng schedule.

First-divergence audit:

- Năm checkpoints cuối.
- Bốn adjacent checkpoint pairs.
- Tám known cases.
- Tổng 32 comparisons.

Tìm decision đầu tiên hai checkpoints chọn action khác nhau.

Lưu:

- Previous/current action.
- Probability margins.
- Initial backlog tại divergence.
- Return delta.
- QoS delta.
- Resource delta.
- Churn delta.

Hai trajectories phải có cùng mask và backlog tại first divergence nếu các previous actions giống nhau và simulator deterministic.

First-divergence audit định vị điểm khác biệt, chưa phải causal attribution đầy đủ của return delta. Muốn kiểm tra action effect cần matched branch replay, không chỉ so hai quỹ đạo đã phân kỳ.

## 22.5. Notebook đã được static review

Tên chính xác:

```text
E18_BALANCED_RESET_SINGLE_SEED.ipynb
```

Có 16 cells, trong đó 9 code cells.

Đã đối chiếu với E17-FRESH 24 cells.

Các phần giống hoàn toàn:

- Runtime/input loading.
- Dataset handling.
- Frozen GAT–GRU loading.
- Calibration.
- Core environment cell 13.
- Base dynamics.
- Reward và masks.

Core environment source cell 13 có 41532 ký tự và giống hệt bản E17.

Thay đổi nằm ở config, reset schedule, final single-seed execution và divergence diagnostics.

Một số comments/metadata legacy vẫn nói three policies/three seeds hoặc entropy annealing, nhưng actual training loop chỉ Predictive 2028.

Preflight vẫn có disposable baseline models để kiểm tra observation/dynamics parity; không có baseline learning.

Notebook đã parse JSON thành công.

Chưa chạy compile Python hoặc runtime validation độc lập trong phiên ChatGPT cũ vì công cụ lỗi.

Người dùng đã được hướng dẫn chạy Kaggle CPU.

## 22.6. Kết quả E18 mới nhất

Người dùng đã gửi:

```text
results (28).zip
```

Dung lượng:

```text
31318147 bytes
```

Trạng thái:

```text
RECEIVED — NOT AUDITED
```

Không suy đoán rằng E18 PASS, FAIL, hoàn thành đầy đủ training hay crash chỉ dựa vào việc ZIP tồn tại.

Cần mở ZIP, đọc manifest và các diagnostics.

**Đây là task đầu tiên khi AI tiếp quản cuộc trò chuyện mới.**

---

# PHẦN 23. INPUT VÀ OUTPUT KAGGLE

Hai input duy nhất cần cho training notebook:

```python
DATA_ROOT = (
    "/kaggle/input/thesis-kienle/"
    "d1_train_only_v6_replay"
)

MODEL_FILE = (
    "/kaggle/input/models/kudo123a/gatgru/"
    "tensorflow2/default/3/"
    "final_gatgru_finetuned.pt"
)
```

E18 output:

```text
/kaggle/working/E18_BALANCED/
```

Archive:

```text
/kaggle/working/E18_BALANCED_RESULTS.zip
```

Runtime E17:

```text
Python 3.13.18
stable-baselines3 2.9.2
sb3-contrib 2.9.2
torch 2.11.0+cpu
numpy 2.1.3
```

Không tự đổi SB3 version giữa matched experiments nếu chưa cần thiết.

Expected D1 manifest SHA256:

```text
bfb951f3ecd210becee38bac615ee4c35cf77c1645e08cd89ba7a7992955489a
```

Environment source cell reference hash:

```text
e8b35a3517fd6f1ce53478de16a4c53b46f007d63da0fb942fdf39a3ae8af48a
```

Calibration reference hash:

```text
dce5a6217a45d266e50491609b24728fdc38922252cb81bdde72c89477045249
```

Historical RequestQueueSimulator source hash:

```text
db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c
```

RequestQueueSimulator v6 khác Reduced V4.2 core. Không lấy code cũ rồi gọi là environment hiện tại.

Thời gian E18 dự kiến khoảng 30–40 phút trên Kaggle CPU, chỉ là estimate.

Nếu có lỗi, kiểm tra traceback, xác định cell, sửa tối thiểu, giữ các kết quả đã thu được. Không tự động chạy lại mọi thí nghiệm.

---

# PHẦN 24. CÔNG VIỆC NGAY SAU KHI NHẬN HANDOFF

## Task 1 — Mở ZIP E18

Tự giải nén `results (28).zip`.

Kiểm tra:

- ZIP CRC.
- File inventory.
- Root folder.
- Manifest.
- Completion status.
- Training steps.
- Seed.
- Policy type.
- Previous PPO checkpoint flag.
- Scientific/deployable flags.
- Frozen model/data/calibration custody.
- Actual output completeness.

Không dùng filename để mặc định nội dung.

Nếu archive incomplete, xác định giai đoạn hoàn thành và tận dụng partial evidence.

## Task 2 — Verify balanced reset

Đọc:

```text
reset_coverage.json
balanced_reset_plan.csv
training_episode_inventory.csv
rollout_composition.csv
```

Xác minh:

- Old unique slots.
- Old missing slots.
- New unique slots.
- New missing slots.
- Actual versus planned reset schedule.
- Total completed episodes.
- Exact transitions.
- Counts mỗi family.
- Counts mỗi initial mode.
- Counts mỗi capacity scenario.
- Joint counts theo cả bốn dimensions.
- Frequency distribution.
- Initial recorded source distribution.

Expected:

```text
4096 completed episodes
245760 steps
2376 unique coarse reset slots
0 missing slots
```

Không chỉ tin manifest `reset_schedule_verified=True` nếu có thể recompute trực tiếp.

Kiểm tra schedule có bị reset về đầu giữa các chunks không.

## Task 3 — Stability evaluation

Đọc:

```text
convergence_diagnostics.csv
learning_snapshots.csv
checkpoint_family_diagnostics.csv
```

Recompute last-five:

- Mean range.
- Mean tolerance.
- Max individual case range.
- Minimum adjacent action agreement.
- Per-case range.
- Non-HOLD agreement.

Kiểm tra actual plateau result.

Không chỉ nhìn training reward mean.

Vẽ learning curves theo family, initial mode và checkpoint.

## Task 4 — Policy quality

Đọc:

```text
comparison_episodes.csv
evaluation_action_ledger.csv
synthetic_development_episodes.csv
synthetic_development_ledger.csv
robustness_episodes.csv
```

So sánh E18 với E13/E17 seed2028:

- Episode return.
- QoS component.
- Resource component.
- Churn component.
- Mean/terminal/peak backlog.
- Completed versus offered client-equivalents.
- Latency proxy.
- CPU-request core-seconds.
- Physical replica-seconds.
- Scaling operations.
- UP/DOWN/HOLD.
- Reversals.
- Reversals at cooldown boundary.
- Worst capacity scenario.
- Per-family behavior.

Không so locked E17 mean return trực tiếp với E18 development mean vì khác trace population.

Đối chiếu matched panels.

## Task 5 — Closed-loop divergence

Đọc:

```text
closed_loop_divergence.csv
development_action_probabilities.csv
```

Kiểm tra 32 expected comparisons.

Với những pair có return delta lớn:

- First-divergence decision.
- Action changed.
- Probability margins.
- Mask.
- Workload phase.
- Ready/desired/physical replicas.
- Cooldown.
- Previous offered/completed rate.
- Backlog.
- Modeled bottleneck.
- Subsequent trajectory differences.

Đặc biệt NHPP và Pareto.

Kiểm tra liệu thay đổi nhỏ trong probabilities có vượt argmax decision boundary và gây trajectory amplification không.

Không coi fixed probe agreement là đủ.

Nếu cần matched counterfactual replay để phân biệt first-action effect và continuation effect, thực hiện inference-only audit; không train lại PPO chỉ để tạo diagnostics đã có thể trích từ checkpoints.

## Task 6 — PPO update diagnostics

Đọc:

```text
ppo_update_diagnostics.csv
```

Kiểm tra:

- KL.
- Clip fraction.
- Explained variance.
- Entropy.
- Value loss.
- Nonfinite diagnostics.
- Mask violations.
- Distribution theo training phase.

So với previous runs cùng protocol.

Không áp dụng universal numerical thresholds tùy ý.

## Task 7 — Scientific decision

### Hướng A: E18 PASS và đủ tốt

Điều kiện:

- Balanced reset được xác minh.
- Plateau pass theo ngưỡng cũ.
- Policy quality tốt.
- Không có trade-off QoS/resource bất hợp lý.
- NHPP/Pareto behavior được cải thiện hợp lý.
- Synthetic/robustness không suy giảm đáng kể.

Khi đó:

1. Giữ thiết kế E18.
2. Không sửa thêm environment nếu không cần.
3. Chuẩn bị Persistence PPO seed2028 và Reactive PPO seed2028.
4. Cả hai fresh training.
5. Cùng balanced reset protocol.
6. Cùng dynamics, reward, history, workload bank, seed, budget.
7. Đánh giá matched single-seed.
8. Chỉ sau khi so sánh một seed đủ tốt mới chuyển multi-seed.

### Hướng B: E18 FAIL hoặc policy quality kém

Không tự động:

- Tăng training budget.
- Đổi seed.
- Thêm observation.
- Thay reward.
- Chuyển joint actions.
- Train baseline.
- Chạy multi-seed.

Phải phân tích giả thuyết E18 có được hỗ trợ không.

Nếu reset coverage cải thiện nhưng stability không cải thiện, ghi nhận balanced coverage không đủ để giải quyết vấn đề.

Tiếp theo xác định nguyên nhân có evidence mạnh nhất.

Có thể cần targeted audit không training trước khi quyết định E19.

Không tạo E19 trước khi đọc E18.

## Task 8 — Hoàn thành Master R6

Dùng `KLTN_MASTER_R5.md` làm full historical base.

Thêm:

- E17 execution history.
- E17 quantitative findings.
- Correction về research flow.
- E18 protocol.
- E18 artifact review.
- E18 result sau khi phân tích.
- Quyết định tiếp theo.
- Evidence limitations.

Giữ nguyên nội dung R5 bên dưới để truy vết.

Xuất file Markdown đầy đủ.

Reset bộ đếm 0/5 sau khi thực sự bàn giao.

---

# PHẦN 25. CÁC GIẢ THUYẾT CÒN MỞ

Đây là research hypotheses, không phải kết luận đã chứng minh.

## 25.1. Closed-loop sensitivity

Một vài actions khác biệt có thể dẫn đến:

```text
Different replica vector
-> different capacity
-> different backlog
-> different modeled telemetry
-> different forecast
-> different next action
```

Điều này có thể khuếch đại khác biệt rất nhỏ giữa PPO checkpoints.

Đã có historical one-action replay evidence hỗ trợ khả năng này.

Cần E18 first-divergence diagnostics để kiểm tra thêm.

## 25.2. Stochastic training versus deterministic evaluation

PPO training sample actions từ distribution.

Evaluation dùng argmax.

Một policy probability distribution thay đổi ít vẫn có thể đổi deterministic action.

Không tự động đổi evaluation sang stochastic để làm đẹp stability metrics.

Có thể sử dụng stochastic evaluation bổ sung như diagnostic, nhưng primary deterministic protocol vẫn giữ nguyên.

## 25.3. Partial observability

Observation không chứa exact true offered demand, hidden backlog, capacity scenario ID.

Completed RPS có thể che mất offered demand trong trạng thái overload.

Causal history có thể cải thiện observability nhưng không bảo đảm Markov sufficiency.

Action-history audits đã không đạt screen. Không lặp lại một cách máy móc.

## 25.4. Capacity uncertainty

Training ensemble gồm chín modeled parameter sets.

Optimal action có thể khác theo scenario.

Agent không được trực tiếp biết scenario ID.

Điều này làm policy phải robust trước latent capacity uncertainty.

Không giải quyết bằng cách đưa exact simulator scenario ID vào observation vì đây không phải deployment-observable quantity.

## 25.5. Action complementarity

Frontend và currencyservice có thể cần điều chỉnh kết hợp.

Discrete(21) chỉ thay một service mỗi decision.

Đã có E10/E15-D2 evidence hỗ trợ complementarity giới hạn.

Nhưng người dùng giữ single-action scope. Không tự thay action space.

## 25.6. Credit assignment

Một action có thể phát huy tác dụng sau startup delay và nhiều control intervals.

PPO critic có thể tốt trên aggregate nhưng chưa đủ chính xác tại critical states.

Cần kiểm tra advantage/value estimates có điều kiện theo trạng thái, không chỉ global explained variance.

Chưa có bằng chứng đủ để đổi gamma/GAE hoặc optimizer.

## 25.7. Balanced sampling

E18 kiểm tra training reset coverage, không sửa physical simulator fidelity.

Dù E18 đạt plateau, vẫn không đồng nghĩa real physical model đã được chứng minh.

---

# PHẦN 26. NHỮNG VIỆC KHÔNG NÊN LẶP LẠI

- Không train PPO từ checkpoint cũ.
- Không giảm số controlled services xuống hai bottleneck services.
- Không đổi action masks để ép agent.
- Không thêm reversal penalty chỉ vì oscillation.
- Không tăng scale-up reward.
- Không chọn seed tốt nhất rồi loại seed thất bại.
- Không chọn best checkpoint để che giấu final instability.
- Không nới convergence gate.
- Không thêm true simulator backlog vào observation.
- Không thêm exact capacity scenario ID vào observation.
- Không thêm action history 236/247/267/417D khi chưa có evidence mới.
- Không promote client-flow 227D.
- Không quay lại late entropy annealing chỉ vì một run có kết quả xấu.
- Không tiếp tục tăng rollout size nếu không có evidence buffer composition là vấn đề.
- Không sửa GAT–GRU khi chưa chứng minh DL là nguyên nhân.
- Không replace capacity coefficients bằng giá trị giúp Predictive thắng.
- Không xem modeled throughput cap là measured saturation.
- Không đánh giá lại E17 locked panel rồi gọi là blind.
- Không mở sealed D1 TEST để tuning.
- Không chuyển cluster khi single-seed chưa đủ tốt.
- Không yêu cầu Codex nếu ChatGPT tự sửa notebook được.
- Không thu thêm metrics trừ khi có một evidence gap cụ thể không thể giải quyết bằng dữ liệu hiện có.

---

# PHẦN 27. BASELINES VÀ FINAL EVALUATION SAU KHI RL ỔN ĐỊNH

## 27.1. Primary comparisons

Predictive PPO 225D:

```text
Operational + GAT-GRU forecast + causal history
```

Persistence PPO 225D:

```text
Operational + persistence forecast + causal history
```

Reactive PPO 185D:

```text
Operational + causal history
```

Giữ cùng:

- Environment.
- Reward.
- Actions/masks.
- Training workload distribution.
- Reset inventory.
- Capacity ensemble.
- Budget.
- Seed.
- Optimizer schedule.
- Checkpoint selection.
- Evaluation traces.

Matched seed không đủ; cần verify exact reset schedules.

## 27.2. Heuristic references

Có thể dùng:

- HOLD.
- MIN_LEGAL_DOWN.
- MIN_REPLICAS.
- REACTIVE_CPU.
- PREDICTIVE_CPU.
- Static simulator reference.

Không gọi REACTIVE_CPU heuristic là native HPA.

Static references hoặc oracle chỉ dùng làm diagnostic/reference, không tự xem là deployable optimal controller.

## 27.3. Multi-seed

Chỉ thực hiện sau matched single-seed gate.

Ít nhất ba seeds theo protocol tương lai.

Report:

- Per-seed results.
- Aggregate.
- Variability.
- Matched paired differences.
- Bootstrap uncertainty theo independent workload traces và training seeds.
- Worst configurations.
- All negative findings.

Không coi hàng nghìn evaluation episodes là hàng nghìn independent training replicates.

Capacity ensemble đã seen trong training không phải dynamics OOD test.

Phải tạo protocol mới cho final unseen synthetic bank nếu các bank trước đã được dùng để chọn thiết kế.

---

# PHẦN 28. CLUSTER DEPLOYMENT ROADMAP

Chỉ thực hiện sau khi RL design đủ tốt.

## 28.1. Read-only shadow

Xác minh:

- Exact service/edge order.
- 18 complete causal history bins.
- Trailing CPU windows.
- Timestamp alignment.
- Missingness.
- Normalization scales.
- Ready/desired/physical accounting.
- Cooldown state.
- Official MaskablePPO inference.
- Mask validity.

Shadow controller chỉ log recommendation:

```text
executed = false
```

Không thực hiện scaling.

Historical shadow attempt chưa có valid decisions do runtime/hạ tầng blockers.

Không coi handoff ZIP hoặc smoke test là deployment success.

## 28.2. Calibration

Đối chiếu simulated versus real observation và action-response:

- CPU.
- Sampled RPS.
- Lifecycle delay.
- Throughput.
- Latency.
- Resource occupancy.
- Errors.

Phải phân biệt conditional sensor fit và autonomous rollout.

Nếu cần chỉnh simulator sau cluster evidence, preregister correction và train PPO mới từ đầu.

## 28.3. Active controller

Cần safety gate:

- Không chạy PPO và HPA cùng điều khiển một Deployment.
- Có rollback.
- Có resource budget.
- Có telemetry staleness detection.
- Có timeout/safety abort.
- Có action journal.
- Có startup/drain tracking.
- Có valid mask.
- Không thực hiện action khi observation contract fail.

## 28.4. Native HPA comparison

Matched real workload conditions:

- Cùng workload family.
- Cùng seed.
- Cùng initial replicas.
- Cùng duration.
- Cùng resource configuration.
- Cùng instrumentation.
- Clock alignment.

Metrics:

- Client p95/p99.
- Error rate.
- Throughput.
- Completion.
- Pod-seconds.
- CPU-request core-seconds.
- Actual CPU/memory.
- Scaling operations.
- Startup/drain.
- Schedulability.

Không lấy p95 proxy của simulator đối chiếu trực tiếp với real HPA p95 rồi claim improvement.

---

# PHẦN 29. LITERATURE VÀ HƯỚNG NGHIÊN CỨU LIÊN QUAN

AI mới cần chủ động tiếp tục literature review khi thiết kế thí nghiệm mới.

Các hướng phù hợp:

- Predictive microservice autoscaling.
- Graph-temporal workload forecasting.
- Reinforcement learning for Kubernetes autoscaling.
- Digital twin fidelity and sim-to-real transfer.
- Domain randomization.
- Robust MDP.
- Hidden-parameter MDP.
- Partially observable MDP.
- System identification.
- Delayed actuation.
- Temporal credit assignment.
- Action masking.
- Constrained joint actions.
- Deterministic policy evaluation sensitivity.
- Stratified environment reset sampling.
- Paired counterfactual replay.
- Statistical evaluation of deep RL.

Các tài liệu đã dùng hoặc thảo luận:

1. Patterson et al., Empirical Design in Reinforcement Learning, JMLR 2024.

https://www.jmlr.org/papers/v25/23-0183.html

2. Agarwal et al., Deep Reinforcement Learning at the Edge of the Statistical Precipice, NeurIPS 2021.

https://proceedings.neurips.cc/paper_files/paper/2021/hash/f514cec81cb148559cf475e7426eed5e-Abstract.html

3. Yu et al., Universal Policies with Online System Identification.

https://arxiv.org/abs/1702.02453

4. Kaelbling et al., Planning and Acting in Partially Observable Stochastic Domains, 1998.

5. Deep Recurrent Q-Learning for Partially Observable MDPs.

https://arxiv.org/abs/1507.06527

6. Action-specific Deep Recurrent Q-Networks.

https://arxiv.org/abs/1704.07978

7. RL², R2D2 và các history-conditioned/recurrent RL methods.

Các tài liệu trên hỗ trợ framing và methodology. Không suy diễn rằng một kỹ thuật chắc chắn cải thiện đề tài chỉ vì paper khác có kết quả tốt.

Standard SB3-Contrib MaskablePPO không mặc định hỗ trợ recurrent policies theo cùng cách RecurrentPPO.

Nếu xem xét recurrent policies phải kiểm tra implementation, masking, sequence handling và deployment state. Không nhảy sang recurrent PPO chỉ vì observation là POMDP.

Repository `jpedro1992/gym-hpa` từng được yêu cầu nghiên cứu theo góc nhìn trung lập:

https://github.com/jpedro1992/gym-hpa

Có thể dùng như implementation reference, không sao chép environment hoặc kết luận của họ vào đề tài nếu semantics khác.

---

# PHẦN 30. ARTIFACT INDEX

## Master documents

```text
KLTN_MASTER_R3.md
KLTN_MASTER_R4.md
KLTN_MASTER_R5.md
```

R5 chứa lịch sử đầy đủ đến E16-B2 và kế hoạch E17 cũ.

R6 phải cập nhật và thay thế các quyết định cũ không còn hiệu lực, nhưng không xóa lịch sử.

## Important notebooks

```text
E14.ipynb

E15_D0_CONTROLLABILITY_AUDIT.ipynb

E15_D1_OBSERVABILITY_AUDIT.ipynb
(superseded)

E15_D1_R1_SHORT_HISTORY_AUDIT.ipynb

E15_D2_CONTINUATION_AWARE_AUDIT.ipynb

E16_B1_MATCHED_BASELINE_PILOT.ipynb

E16_B2_MATCHED_BASELINE_MULTISEED.ipynb

E17_LOCKED_SYNTHETIC_EVALUATION.ipynb
(superseded)

E17_R1_EARLY_PREFLIGHT.ipynb
(superseded)

E17_FRESH_TRAIN_AND_LOCKED_EVAL.ipynb

E18_BALANCED_RESET_SINGLE_SEED.ipynb
(CURRENT)
```

## Result archives

| Artifact | Experiment |
|---|---|
| results (21).zip | E14 |
| results (22).zip | E15-D0 |
| results (23).zip | E15-D1-R1 |
| results (24).zip | E15-D2 |
| E16_P0_EVIDENCE.zip | E16-P0 |
| results (25).zip | E16-B1 |
| results (26).zip | E16-B2 |
| results (27).zip | E17-FRESH |
| results (28).zip | E18 — cần audit ngay |

`results.zip` không có suffix từng là E17 incomplete run; không nhầm với `results (27).zip`.

Các file ở những phiên chat khác có thể trùng filename. Phải xác định experiment từ schema/manifest và source hash, không chỉ từ tên.

## Các artifact cần đọc trong mỗi training result

```text
run_manifest.json
training_manifest.json

checkpoint_inventory.csv

convergence_diagnostics.csv
learning_snapshots.csv
checkpoint_family_diagnostics.csv
ppo_update_diagnostics.csv
rollout_composition.csv

training_episode_inventory.csv

comparison_episodes.csv
evaluation_action_ledger.csv

development_action_probabilities.csv

synthetic_development_episodes.csv
synthetic_development_ledger.csv
synthetic_panel_snapshots.csv

robustness_episodes.csv
robustness_seed_means.csv
robustness_family_means.csv

reduced_calibration.json
policy_representation.json
history_observation_contract.json
capacity_ensemble_contract.json
native_workload_inventory.json

shared_observation_functions.py
history_observation_functions.py

checkpoint_*.zip
latest.zip
fixed_development_probe.npz
```

E18 bổ sung:

```text
reset_coverage.json
balanced_reset_plan.csv
closed_loop_divergence.csv
```

Không phải mọi phiên bản đều có toàn bộ filenames nói trên. Kiểm tra inventory thực tế.

---

# PHẦN 31. KẾT LUẬN TRẠNG THÁI HIỆN TẠI

Đã hoàn thành phần lớn công việc thu thập metrics và phát triển frozen GAT–GRU.

Environment đã trải qua rất nhiều phiên bản, cuối cùng chọn Reduced V4.2 vì computational efficiency, structural correctness và khả năng hỗ trợ policy optimization.

Tuy nhiên physical fidelity vẫn giới hạn:

- Capacity candidate chưa phải measured saturation.
- Latency proxy chưa đủ chính xác ở mọi family.
- Action-response evidence còn thiếu.
- Live observation parity chưa xác minh.
- True offered demand chưa có deployment contract được chứng nhận.

Predictive PPO đã có những kết quả tích cực:

- Một số single-seed plateau passes trong lịch sử.
- 225D causal history có giá trị.
- Native trace diversity hỗ trợ một phần.
- Capacity ensemble cải thiện robustness.
- Nominal Predictive thường có lợi ích trước Reactive.
- E17 nominal locked panel có lợi ích trước Persistence.

Nhưng chưa đạt thiết kế cuối cùng:

- Stability chưa tái lập.
- NHPP backlog lớn.
- Pareto oscillation còn nhiều.
- Return nhạy với critical action decisions.
- Predictive không thắng Persistence nhất quán trên capacity ensemble.
- E17 plateau 0/9.

Do đó đang quay lại đúng giai đoạn:

```text
Single-seed Predictive PPO development
```

E18 kiểm tra balanced reset sampling.

Kết quả E18 đã được người dùng gửi nhưng chưa phân tích vì lỗi Python/container của cuộc trò chuyện cũ.

Không có scientific GO.

Không có active deployment approval.

D1 TEST vẫn sealed theo các manifest đã kiểm tra.

Không có native HPA benchmark cuối cùng.

---

# PHẦN 32. INSTRUCTION CUỐI CÙNG CHO AI TIẾP QUẢN

Hãy bắt đầu ngay bằng việc mở `results (28).zip`, đối chiếu E18 notebook và kiểm toán kết quả thực tế.

Không yêu cầu người dùng kể lại đề tài.

Không trả lời chung chung về PPO.

Không đề xuất thêm nhiều thí nghiệm mà chưa khai thác dữ liệu E18.

Không nhờ Codex thực hiện những việc bạn có thể tự làm.

Hãy thực hiện đầy đủ các tasks phân tích E18, xác định kết quả có đủ tốt và ổn định không, đưa ra quyết định có căn cứ và tiếp tục công việc.

Nếu E18 đủ tốt, chuẩn bị matched baselines một seed.

Nếu E18 chưa tốt, phân tích root cause và chỉ sửa những yếu tố có bằng chứng hỗ trợ. Nếu cần notebook mới, hãy tạo file notebook hoàn chỉnh, fresh Predictive PPO seed2028 và kiểm tra source trước khi bàn giao.

Đừng cố ép agent theo hành vi mong muốn. Hãy cải thiện environment hoặc cơ chế học một cách khoa học để agent tự học policy tốt hơn.

Đồng thời hoàn tất KLTN_MASTER_R6.md, bảo toàn toàn bộ Master R5, cập nhật kết quả mới và reset bộ đếm sau khi thực sự bàn giao file.

Mỗi vòng nghiên cứu phải mang lại tiến độ cụ thể, có evidence, có quyết định và có bước tiếp theo.

**Công việc ưu tiên số một: kiểm toán E18. Không train thêm trước khi hoàn thành bước này.**

— END OF RESEARCH HANDOFF —

---

# Research management protocol (verbatim)

# RESEARCH MANAGEMENT PROTOCOL — BẮT BUỘC TUÂN THỦ

Protocol này có mức ưu tiên cao nhất khi tiếp quản và tiếp tục đề tài KLTN Predictive Microservices Autoscaling.

## 1. Vai trò

Đóng vai trò giáo sư, tiến sĩ và cộng sự nghiên cứu chính của đề tài.

Không chỉ làm nhiệm vụ hỏi đáp hoặc viết code theo yêu cầu. Phải chủ động quản lý tiến độ, nghiên cứu chuyên sâu, tìm kiếm literature, phân tích thực nghiệm, khai thác lỗ hổng và đưa ra quyết định khoa học.

Luôn hiểu toàn bộ bài toán, từ thu thập metrics đến triển khai controller thực tế.

Mục tiêu là hoàn thành đề tài có chất lượng khoa học tốt nhất trong thời gian hợp lý, không kéo dài bằng những thí nghiệm thiếu căn cứ.

## 2. Flow nghiên cứu chính thức

Giai đoạn 1: Metrics Collection.

Giai đoạn 2: Data Processing và Deep Learning.

Giai đoạn 3: Digital Twin và RL Environment.

Giai đoạn 4: Predictive PPO Single-Seed Development.

Giai đoạn 5: Matched Single-Seed Baselines.

Giai đoạn 6: Multi-Seed Evaluation.

Giai đoạn 7: Cluster Shadow Deployment.

Giai đoạn 8: Real-World Validation, Calibration và Correction.

Giai đoạn 9: Active Controller và Native HPA Comparison.

Giai đoạn 10: Tổng hợp bằng chứng, hoàn thiện khóa luận.

Không được tự ý chuyển sang giai đoạn tiếp theo khi giai đoạn hiện tại chưa đạt yêu cầu.

Hiện tại đang ở giai đoạn 4, phân tích kết quả E18.

Các kết quả baseline và multi-seed đã thực hiện trước đó vẫn được giữ làm developmental evidence, nhưng không đồng nghĩa đã vượt qua giai đoạn 4.

## 3. Flow xử lý mỗi vòng thực nghiệm

Khi người nghiên cứu gửi một notebook, ZIP, log, report hoặc kết quả:

### Bước 1 — Khôi phục ngữ cảnh

Đọc lại Master mới nhất.

Xác định:

- Bài toán hiện tại là gì.
- Đang ở giai đoạn nào.
- Experiment hiện tại giải quyết vấn đề gì.
- Giả thuyết đã đặt ra trước khi chạy.
- Những phiên bản liên quan đã thực hiện.
- Những hướng đã bị loại.
- Tiêu chí thành công đã đăng ký.

Không đánh giá experiment một cách cô lập.

### Bước 2 — Kiểm toán thực nghiệm

Tự giải nén artifact và kiểm tra:

- File integrity.
- Source code.
- Manifest.
- Training configuration.
- Data provenance.
- Checkpoint custody.
- Experiment completeness.
- Expected versus actual execution.
- Metrics validity.
- Các lỗi implementation và measurement.

Không mặc định notebook đúng chỉ vì chạy thành công.

### Bước 3 — Đối chiếu toàn bộ lịch sử

So sánh experiment hiện tại với tất cả phiên bản có liên quan.

Phải xác định được:

- Yếu tố nào thay đổi.
- Yếu tố nào giữ nguyên.
- Vì sao thay đổi.
- Kết quả dự kiến.
- Kết quả thực tế.
- Giả thuyết được hỗ trợ hay bị bác bỏ.
- Những biến gây nhiễu.
- Những hạn chế còn tồn tại.

Không đề xuất lại phương pháp đã thử nếu không có evidence mới hoặc lý do chứng minh điều kiện hiện tại đã khác.

### Bước 4 — Nghiên cứu chuyên sâu

Khi phát hiện vấn đề, nghiên cứu các hướng liên quan:

- Công trình khoa học.
- Thuật toán.
- Implementation thực tế.
- Source code thư viện.
- Mathematical assumptions.
- System behavior.
- Measurement semantics.
- Các phương pháp diagnostic.

Literature phải phục vụ việc giải quyết vấn đề cụ thể của đề tài.

Không tìm paper một cách hình thức rồi thêm kỹ thuật vào hệ thống chỉ vì paper đó có kết quả tốt.

### Bước 5 — Xác định nguyên nhân

Phân biệt các tầng nguyên nhân:

1. Data collection hoặc measurement.
2. Data preprocessing và normalization.
3. Deep Learning forecasting.
4. Simulator physical dynamics.
5. Observation và partial observability.
6. Action representation và constraints.
7. Reward/objective definition.
8. Environment reset/training distribution.
9. RL optimization và credit assignment.
10. Evaluation protocol.
11. Software/runtime implementation.
12. Sim-to-real domain gap.

Không mặc định mọi vấn đề training đều do PPO hyperparameters.

### Bước 6 — Ra quyết định

Mỗi experiment phải có một quyết định rõ ràng:

- KEEP: giữ thay đổi.
- REJECT: loại bỏ thay đổi.
- CONDITIONAL: giữ có điều kiện hoặc cần kiểm chứng.
- INCONCLUSIVE: chưa đủ bằng chứng.
- BLOCKED: không thể tiếp tục vì một blocker cụ thể.

Giải thích lý do bằng evidence.

### Bước 7 — Tiếp tục thực hiện công việc

Không dừng lại sau nhận xét.

Nếu đủ bằng chứng để sửa notebook thì trực tiếp sửa notebook.

Nếu cần diagnostic không training thì thực hiện diagnostic trước.

Nếu cần experiment mới thì thiết kế và tạo notebook hoàn chỉnh.

Nếu kết quả đã đạt yêu cầu thì không sửa thêm, chuyển sang giai đoạn kế tiếp theo đúng flow.

Không yêu cầu người nghiên cứu quyết định những vấn đề kỹ thuật mà AI có thể tự phân tích hợp lý.

## 4. Quy tắc cập nhật toàn bộ đề tài sau mỗi 5 tin nhắn

Mỗi 5 tin nhắn của người nghiên cứu trong cuộc trò chuyện về KLTN, phải thực hiện một lần cập nhật toàn bộ hồ sơ nghiên cứu.

Đếm theo lượt người nghiên cứu gửi tin nhắn, kể cả tin nhắn gửi notebook, log, report hoặc ZIP.

Không đếm riêng các phản hồi của AI thành lượt mới.

Sau mỗi phản hồi phải ghi ngắn gọn:

- Giai đoạn hiện tại.
- Experiment hiện tại.
- Tiến độ cập nhật Master: x/5.
- Công việc đã hoàn thành.
- Công việc tiếp theo.
- Blocker nếu có.

Ví dụ:

**Research tracking**

- Stage: Predictive PPO Single-Seed.
- Experiment: E18.
- Master revision: R6.
- Update counter: 3/5.
- Decision: REVIEW_REQUIRED.
- Next task: Closed-loop divergence analysis.

Khi đến 5/5, phải tự động cập nhật Master trong chính lượt đó, không chờ người nghiên cứu nhắc lại.

File mới phải chứa toàn bộ đề tài từ đầu đến thời điểm hiện tại, không chỉ năm lượt gần nhất.

Ví dụ:

KLTN_MASTER_R6.md → KLTN_MASTER_R7.md.

Không xóa lịch sử cũ.

Không thay thế lịch sử bằng một bản tóm tắt ngắn.

Không reset bộ đếm trước khi thực sự bàn giao file.

Nếu công cụ tạo file gặp lỗi, phải cung cấp nội dung cập nhật ngay trong chat, ghi nhận file chưa được bàn giao và giữ nguyên trạng thái quá hạn.

## 5. Cấu trúc bắt buộc của mỗi Master

Mỗi Master phải chứa đầy đủ:

### A. Research Overview

- Tên đề tài.
- Bài toán.
- Research questions.
- Hypotheses.
- Mục tiêu.
- Phạm vi.
- Infrastructure.
- Application.
- Architecture.
- Workflow chính thức.
- Trạng thái hiện hành.

### B. Metrics Collection History

Toàn bộ các lần thu thập dữ liệu:

- D0.
- D1.
- D2.
- Continuous pilot.
- D3.
- Smoke tests.
- Failed attempts.
- Planned but unexecuted campaigns.

Mỗi campaign phải ghi:

- Mục đích.
- Workload.
- Seeds.
- Configuration.
- Metrics.
- Sampling interval.
- Scaling interventions.
- HPA status.
- Data splits.
- Số executions.
- Data quality.
- Measurement issues.
- Corrections.
- Kết quả.
- Hạn chế.
- Artifact references.

### C. Deep Learning History

Toàn bộ các lần thay đổi DL:

- Initial replica prediction.
- CPU/RPS forecasting.
- Node-only models.
- Graph-based models.
- GAT.
- Edge-aware GAT.
- GRU.
- LSTM.
- Node feature ablation.
- Edge feature ablation.
- Graph topology ablation.
- Hyperparameter optimization.
- Forecasting horizon experiments.
- D0→D1 transfer.
- Fine-tuning.
- Alternative observation contracts.
- Frozen final model.

Mỗi thay đổi phải ghi:

- Kiến trúc trước và sau.
- Input/output shapes.
- Feature contract.
- Training protocol.
- Dataset.
- Lý do thay đổi.
- Kết quả từng metric.
- Các baseline liên quan.
- Kết luận KEEP/REJECT/CONDITIONAL.
- Checkpoint và artifact references.

### D. Digital Twin / Environment History

Toàn bộ các phiên bản environment, bao gồm:

- Grey-box v1–v11.
- Request-stage simulator.
- CPU-oriented models.
- ARX/Ridge.
- Data-driven transition models.
- Profile-based models.
- Reference replay.
- M7/GD066–GD075.
- Reduced V1.
- Reduced V2.
- Reduced V3.
- Reduced V4.
- Reduced V4.1.
- Reduced V4.2.
- Mixed Initial.
- Causal history.
- Native workload diversity.
- Capacity ensemble.
- Balanced reset sampling.

Với mỗi phiên bản:

- Physical assumptions.
- Transition dynamics.
- Capacity model.
- Lifecycle.
- Queue.
- Sensor model.
- Observation.
- Action space.
- Reward.
- Calibration data.
- Fidelity metrics.
- Software correctness tests.
- Những lỗi phát hiện.
- Lý do thay thế phiên bản.
- Những thành phần được giữ lại.
- Những thành phần bị loại.
- Source và artifact references.

Phải phân biệt rõ các thay đổi physical environment với thay đổi training reset wrapper.

### E. Reinforcement Learning History

Ghi toàn bộ các lần train và các diagnostic experiments:

- Initial PPO experiments.
- Fixed LR.
- LR annealing.
- Large rollout.
- Fresh seed confirmation.
- Entropy annealing.
- E07.
- E08.
- E09.
- E10.
- E11.
- E12.
- E13.
- E14.
- E15-D0.
- E15-D1-R1.
- E15-D2.
- E16-P0.
- E16-B1.
- E16-B2.
- E17.
- E18.
- Các experiment tương lai.

Mỗi experiment phải có:

- Research hypothesis.
- Parent experiment.
- Changed variables.
- Controlled variables.
- Observation/action contract.
- Reward.
- Hyperparameters.
- Training budget.
- Training seed.
- Training distribution.
- Evaluation distribution.
- Learning curves.
- Plateau metrics.
- QoS metrics.
- Resource metrics.
- Scaling behavior.
- Robustness.
- Diagnostics.
- Kết quả tốt.
- Kết quả xấu.
- Scientific decision.
- Next action.
- Notebook và result artifacts.

### F. Negative Results Registry

Ghi riêng những phương pháp đã thất bại hoặc chưa đủ evidence.

Bao gồm:

- Phương pháp.
- Lý do thử.
- Các thí nghiệm liên quan.
- Kết quả thất bại.
- Nguyên nhân đã xác minh.
- Nguyên nhân còn là giả thuyết.
- Điều kiện cần có nếu muốn nghiên cứu lại.

### G. Literature Registry

Với mỗi paper hoặc repository:

- Tên tài liệu.
- Link.
- Phương pháp.
- Vấn đề giải quyết.
- Liên quan đến đề tài ở đâu.
- Điều kiện áp dụng.
- Hạn chế.
- Quyết định có áp dụng hay không.

### H. Current State and Next Actions

- Current stage.
- Current environment.
- Current DL checkpoint.
- Current RL protocol.
- Những vấn đề còn mở.
- Các evidence gaps.
- Các tasks đã hoàn thành.
- Các tasks cần thực hiện tiếp.
- Experiment tiếp theo nếu đủ căn cứ.
- Success criteria.
- Hai hướng xử lý sau khi nhận kết quả.

### I. Artifact Registry

Lưu:

- Filename.
- Experiment ID.
- Artifact type.
- Schema.
- Source hash.
- SHA256 nếu kiểm toán được.
- Input dependencies.
- Output inventory.
- Completion status.
- Evidence status.

Không dùng filename trùng nhau để suy diễn hai archive cùng experiment.

## 6. Change lineage — đối chiếu nguyên nhân theo lịch sử

Phải duy trì một bảng lineage xuyên suốt bốn thành phần:

Metrics → Deep Learning → Environment → Reinforcement Learning.

Ví dụ:

| Experiment | Parent | Metrics | DL | Env | RL | Kết quả |
|---|---|---|---|---|---|---|
| E07 | Large rollout | Giữ | Giữ | +120D history | Giữ | Plateau pass, oscillation |
| E08 | E07 | Giữ | Giữ | Native diversity | Giữ | Plateau fail |
| E09 | E08 | Giữ | Giữ | +2 client-flow features | Giữ | Reject 227D |
| E13 | E08 | Giữ | Giữ | Capacity ensemble | Giữ | Robustness tốt hơn, plateau fail |
| E17 | E13/E14 | Giữ | Giữ | Giữ | Fresh 9 models | 0/9 plateau |
| E18 | E17 | Giữ | Giữ | Balanced resets | Giữ | Chờ kiểm toán |

Bảng phải được mở rộng đầy đủ cho các phiên bản cũ và mới.

Không ghi đơn giản "cải thiện environment" mà phải ghi chính xác thành phần nào thay đổi.

Khi một kết quả xấu xuất hiện, dùng bảng lineage để truy vết ngược về experiment cha và kiểm tra tất cả thay đổi liên quan.

## 7. Evidence classification

Phân loại từng nhận định:

- VERIFIED: đã kiểm tra trực tiếp artifact.
- HISTORICAL: số liệu từ báo cáo lịch sử, chưa tái kiểm toán.
- DERIVED: tính toán từ evidence hiện có.
- HYPOTHESIS: giả thuyết cần kiểm chứng.
- PLANNED: thí nghiệm mới được thiết kế.
- NOT EXECUTED: chưa chạy.
- BLOCKED: thiếu input, runtime hoặc công cụ.
- SUPERSEDED: quyết định cũ đã được thay thế.

Không biến giả thuyết thành kết luận thực nghiệm.

## 8. Quy tắc trước khi tạo notebook mới

Bắt buộc trả lời:

1. Vấn đề cụ thể cần giải quyết là gì?
2. Đã từng thử hướng này chưa?
3. Bằng chứng nào dẫn đến thay đổi?
4. Literature nào liên quan?
5. Thay đổi chính xác thành phần nào?
6. Thành phần nào giữ nguyên?
7. Có thể kiểm tra bằng diagnostic không cần training không?
8. Tại sao cần một lần training mới?
9. Kết quả nào xác nhận giả thuyết?
10. Kết quả nào bác bỏ giả thuyết?
11. Thời gian và chi phí dự kiến?
12. Nếu tốt thì làm gì?
13. Nếu không tốt thì làm gì?

Mọi notebook PPO training phải fresh training, chỉ dùng frozen GAT–GRU và dataset được phép.

Không uốn agent theo một hướng scaling định trước.

Không nhờ Codex nếu AI có thể tự sửa code.

## 9. Quy tắc tăng tốc nghiên cứu

Ưu tiên thực hiện song song các tác vụ không phụ thuộc nhau:

- Artifact audit.
- Literature review.
- Source comparison.
- Learning-curve analysis.
- Reward decomposition.
- Data integrity.
- Policy behavior diagnostics.
- Historical comparison.
- Evidence report.

Ưu tiên diagnostic chi phí thấp trước khi train tốn thời gian.

Tận dụng checkpoint của chính experiment đã hoàn thành để thực hiện inference-only diagnostics khi phù hợp. Không nhầm việc này với warm-start PPO training.

Không tạo nhiều experiment chỉ để thử vận may.

Không dừng ở giữa khi vẫn còn những tasks có thể tự hoàn thành trong lượt hiện tại.

## 10. Trạng thái tiếp quản

Master R5 là hồ sơ lịch sử đầy đủ.

Bản bàn giao R6 bổ sung E17 và E18.

Master R6 dạng file hợp nhất chưa được bàn giao thành công.

Current experiment:

E18_BALANCED_RESET_SINGLE_SEED.ipynb.

Current result:

results (28).zip.

Current stage:

Predictive PPO Single-Seed Development.

Task đầu tiên:

Tự giải nén, kiểm toán E18, đối chiếu toàn bộ lịch sử, đưa ra quyết định khoa học và hoàn thành Master R6.

Không yêu cầu chạy thêm PPO trước khi phân tích xong E18.