# Bối cảnh luận văn hiện hành — 25/11/2026

Registry này tổng hợp bằng chứng và giới hạn suy luận; không chứng nhận scientific GO hoặc phê duyệt triển khai. Chỉ ghi ba tệp được yêu cầu; không dùng Git, sửa source/model/dataset, truy cập mạng/cụm, chạy training hoặc đọc payload TEST. Không liệt kê dataset và không đọc CSV raw/dẫn xuất. Số liệu được tái sử dụng từ metadata JSON/audit và báo cáo hiện có.

## Cách đọc và provenance

EVIDENCE_REGISTRY.csv gồm 26 mục. `measurement` mô tả nguồn đo thực trong báo cáo lịch sử, không phải phép đo mới; `derived` là kết quả tổng hợp/tính toán audit; `assumption` là quy ước, thiết kế hoặc giả định. `source_path` tương đối repository; `source_pointer` là JSON pointer hoặc heading; `source_sha256_current` xác nhận bytes báo cáo/metadata đã đọc, không thay hash raw. `None` là thiếu/chưa xác minh; count=0 chỉ là không có event trong population audit, không phải response vật lý bằng 0.

ACTION_RESPONSE_SUPPORT_MATRIX.csv gồm 145 dòng, giữ riêng campaign/split/scenario/service/transition. Dòng là stratum, không số can thiệp. P95 D1/D2 là trước→steady cùng run; D3 là INTERVENTION−HOLD, khác estimand. Ready delay là mean upper bound của snapshot interval, không exact startup. Không cộng chồng matrix với action_evidence.json vì có thể cùng events. HOLD component không phải matched HOLD arm độc lập.

## Population đã kiểm tra trước khi dựng ma trận

- D0: lịch sử 32 runs dưới HPA, chỉ đọc báo cáo. Demand/capacity đồng biến nên không nhận dạng counterfactual scaling. D0 VALID đã dùng lựa chọn mô hình. Không mở forecast TEST hoặc raw (E01).
- D1 TRAIN-only v6: INPUT_MANIFEST báo 11 runs, 234 files, sealed_test_included=false. SHA archive tham chiếu `2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b`. ZIP không tồn tại tại `C:/Users/pc/Downloads/d1_train_only_v6_replay.zip` khi kiểm tra. Chỉ xác minh metadata/audit package; chưa mở lại archive, kiểm tra CRC hoặc hash bytes gói. Không tìm rộng dataset để thay thế (E02).
- Panel D1 mở rộng: 11 TRAIN + 8 VALID + 3 CONTROL, metadata khai báo không mở TEST. Manifest lịch sử có primary_fit=19, 65 action groups/169 service commands. Provenance hiện hành hạn chế fit về TRAIN, giữ legacy_fit_population; CONTROL tách riêng. VALID đã dùng adaptive development, không independent confirmation (E03–E04).
- D2: 6 runs frontend/currencyservice, 12 boundaries nhưng 8 actual changes: 4 UP/4 DOWN; 252 windows. Completion cohort; trace identity/physical state chưa xác minh. Không coi các run là independent workload holdout (E05–E06, E09).
- Pilot v5: 4 arms, 56 transitions 30s, một trace group, fixed order HOLD1/UP/HOLD2/DOWN. Start cohort khác D2 completion cohort. P2 là kế hoạch, không cộng campaign đã thu (E07, E26).
- D3 B7_11001: một matched pair recommendationservice 1→2/HOLD, Pareto seed 11001. Chỉ descriptive support trong context này (E18–E19).
- Transition/in-flight audit: 22 D1 non-TEST runs, 6 D2 và 4 smoke; 198 commands thuộc tổng các populations. Metadata kiểm tra trước khi dựng ma trận; không cần đọc CSV dẫn xuất để tái sử dụng audit (E10).

Nguồn population: `research/thesis_dynamics_development_v1/{d2_dataset_manifest.json,d1_expanded_panel_manifest.json,provenance.json,action_evidence.json}`, `research/development_intervention_analysis_v3/report.json`, `research/transition_inflight_evidence/transition_inflight_evidence.json`. Các nguồn được dẫn cụ thể và hash trong CSV.

## Action-response support và thiếu hụt

D1 TRAIN có 22 UP+1, 11 reset DOWN−2, mỗi event chỉ đổi một service. Frontend/currencyservice mỗi service 8 UP/4 reset trên bốn workloads. Cartservice chỉ ON/OFF, productcatalogservice chỉ Pareto, recommendationservice chỉ NHPP; mỗi service 2 UP/1 reset. Không diễn giải reset 3→1 là hai isolated DOWN−1. Năm service còn lại không có isolated TRAIN intervention trong audit. Ma trận thêm các dòng UP/DOWN−1 thiếu và joint TRAIN thiếu (E14).

VALID có 136 service commands trong 32 groups, có grouped/joint actions. Không vì TRAIN thiếu joint mà kết luận toàn bộ lịch sử không có joint. VALID là development; inventory thiếu Redis/terminating nên command exposure không chứng minh policy-valid budget hoặc schedulability. Historical budget 17 và V4.2 budget 18 thuộc scope khác nhau (E03, E22).

D2 có DOWN 2→1 nhưng phase/carryover và thiếu matched hold-B ngăn nhận dạng hiệu ứng; session IDs giống nhau không chứng minh scheduled arrival trace giống nhau. Pilot v5 không randomize. D3 post 300–600s có p95 INTERVENTION−HOLD khoảng +2.0125 ms; không chứng minh UP cải thiện latency. Window bắt đầu trước Pod Ready 309.189s, không phải toàn bộ là steady-ready. Một pair không xác nhận response magnitude mọi service/action/workload (E09, E18).

## Measurement, derived và missingness

Client p95 từ request cohorts khác Jaeger sampled server p95, khác mean bin p95 proxy mô phỏng. HTTP outstanding tái dựng khớp driver theo audit TRAIN không phải queue depth/per-Pod drain/backlog mô phỏng. Jaeger n=0 phải giữ NA; zero-fill predictor là training convention, không measurement zero (E06, E12–E13, E17).

CPU counter delta và Prometheus rate cùng đơn vị core nhưng khác smoothing. Audit ghi 50,842 paired observations, MAE khoảng 0.047707 cores. Historical collector SHA khác current, rate window lịch sử chưa xác minh. Contract CPU trailing 40s hiện hành không chứng minh acquisition lịch sử luôn cùng cửa sổ (E11).

Desired, Ready, Available và physical không hoán đổi; schedule time không phải API write/ACK. Readiness v6 reconciliation cho 17 D1 VALID events: MAE lower 9.783812s, upper 4.344015s, midpoint 7.055492s. Giữ discrepancy cũ 14.5294/3.5294/9.4118s cùng source/convention riêng; không chọn số nhỏ nhất. Hybrid forecast giữ memory/network/dynamic edges cố định, full_10x3_parity=false; không dùng làm full parity hoặc V4.2 validation (E15–E17).

## Trạng thái hiện hành và lịch sử

Ưu tiên phần UPDATE ngày 25/11 sau persistence trong `BAO_CAO_TONG_HOP_KLTN_25-11-2026_SAU_PERSISTENCE.md` và `artifacts/V42_FINAL_READINESS_HANDOFF/FINAL_REPORT_VI.md` so với archived history.

Candidate hiện tại là V4.2 Mixed Initial ReducedCore fluid queue, frozen GAT–GRU 10+3, reactive 65D/predictive 105D. 89D và RequestQueue v6 là nhánh riêng. Discrete(21) cho tối đa một service/action mỗi 30s, cooldown 90s, reset recorded/minimum 50/50. Phạm vi so với joint MultiDiscrete10 ban đầu chưa chốt; registry không thay action space hoặc reward (E21, E25).

Persistence ablation đã hoàn tất: một seed 2026, 32,768 steps/policy. Mean return GAT–GRU −1.92811645, persistence −2.27606404, reactive −3.16748863. GAT–GRU chỉ vượt persistence ở 2/8 scenarios thuộc NHPP, dùng nhiều CPU/actions hơn. Development traces dùng lại population fit; predictor đã fit D1 TRAIN. Không gọi independent generalization hoặc real QoS benefit. Chưa có final multi-seed hoặc native HPA superiority (E20).

Fluid bottleneck capacity, latency surrogate, deadline percentile95 TRAIN khoảng 1623.16ms và weights 0.8/0.2/0.02 là model/objective assumptions. http_error_rate=None. Pod budget 18 là fit-grid maximum, không node schedulability; simulator proxy không phải real client SLO/hóa đơn (E22).

Audit shadow gần nhất ghi 0 live decisions, endpoint không kết nối, official SB3 runtime chưa pass. Không kiểm tra lại mạng/dependencies trong lượt này. Numerical aggregate replay và 11 offline tests là engineering evidence; synthetic fixture không là telemetry live. Freeze/final experiment còn PARTIAL; active pilot NO-GO theo audit. Trạng thái PPO chưa train của báo cáo cũ không phủ nhận development training đã hoàn tất; development cũng không tự tạo scientific GO (E23–E25).

## Sử dụng và kiểm tra

Có thể trình bày forecasting, action exposure, response mô tả và single-seed simulation cùng giới hạn. Trước confirmatory evaluation cần freeze action scope/protocol/checkpoint rule/populations/metrics. Không cần đo lại chỉ để tạo registry; chỉ xem xét phép đo bổ sung khi xác định gap ảnh hưởng claim. Không mở sealed TEST trong development. Handoff không phê duyệt load, scale, HPA hoặc thay hạ tầng.

CSV dùng UTF-8 BOM; Markdown ghi bằng Set-Content UTF8. Đã kiểm tra ID duy nhất, số cột, evidence references, source path/hash và ký tự tiếng Việt. Các kiểm tra xác nhận tính nhất quán registry, không phải tái tính thực nghiệm. Lỗi mất dấu qua pipeline PowerShell ban đầu đã được sửa trước bàn giao; chỉ ba tệp được yêu cầu được ghi.
