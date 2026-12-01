# Báo cáo corrective execution mục tiêu

## Quyết định cuối

**PARTIAL_SUPPORT**.

Có thể sử dụng simulator frozen v6 cho factual replay và đánh giá observation
trong miền D1 TRAIN/D1 VALID đã có. Không đủ bằng chứng để gọi latency surrogate
là Digital Twin đã xác nhận, không đủ bằng chứng action-causal để cho phép
scientific PPO training, và không được truy cập D1 TEST.

## Kiểm soát nguồn

- Frozen v6 package:
  `2d7dff7c56f57f3a6d8ea3d890d2d305ef81e5f91a14e9f50391c5131853456b`.
- Frozen v6 simulator:
  `db36f4295214dfff26ab26b9853ca09d85d0a4d98e5454997e61dff2b60b665c`.
- Simulator repository không được thay thế:
  `66c1777a2d415205c71be774d53509dbcaedeec27108f65b398c8211f9abdc73`.
- GAT-GRU checkpoint:
  `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`.

Không retrain checkpoint, không đổi reward/threshold, không chạy PPO local và
không mutation Kubernetes.

## Root cause latency

### Thí nghiệm cô lập cadence

Cùng 100 request, cùng demand/capacity, cùng lịch arrival và không đổi topology:

| tick | p50 | p95 | mean | completed | unfinished |
|---:|---:|---:|---:|---:|---:|
| 1.0 s | 600 ms | 990 ms | 588.5 ms | 100 | 0 |
| 0.1 s | 100 ms | 140 ms | 99.0 ms | 100 | 0 |

Kết quả chứng minh arrival/readiness tick quantization là một nguồn residual có
thể đo được. Tuy nhiên đây chỉ là controlled isolation; nó không chứng minh
toàn bộ D1 p95 residual đến từ tick.

### D1 factual replay

Các MAE client-p95 nominal đã tái lập:

- NHPP: 3786.5954 ms.
- MMPP: 2034.6730 ms.
- ON/OFF: 1812.9509 ms.
- Pareto: 3816.4558 ms.

Request conservation đúng trong replay, nhưng conservation không kiểm chứng
wall-clock latency. Code v6 đã có completion timestamp nội tick, vì vậy các
nguyên nhân còn lại cần giữ riêng:

1. request-stage topology đang là surrogate, không phải full sequential/parallel
   RPC graph;
2. simulator chỉ có một active job trên mỗi replica;
3. CPU core-seconds chưa định danh được wall-clock RPC/network wait;
4. workload population và completion cohort không đồng nhất hoàn toàn với
   sampled Jaeger population;
5. window censoring/unfinished requests làm p95 cohort khác nhau.

Do đó candidate 0.1 s được version hóa trong `latency/`, nhưng **không thay
baseline v6** và chưa được tuyên bố là calibrated latency model.

## RPS và CPU forecast fidelity

Đã chạy lại pipeline trên D1 VALID bằng paired frozen GAT-GRU inference. Kết quả
được tách riêng theo service, target và horizon trong
`forecast/forecast_output_fidelity.csv`.

- RPS mismatch là kênh gây lệch lớn nhất trong hybrid experiment.
- CPU được báo riêng, không cộng chung với RPS vì khác đơn vị.
- Kênh latency được đánh giá riêng.
- Memory/network và dynamic edges **chưa được chứng minh là không quan trọng**:
  chúng bị giữ theo model convention do simulator chưa có measurement mapping
  tương ứng.

Các kết quả có 192 history windows trên một correlated VALID execution; đây
không phải external validation độc lập.

## Scientific gate v3

Gate v3 đã sửa các lỗi sau:

- `forecast_reference_abs_error` được tính lại từ
  `abs(forecast_input_prediction - observed_target)`, không còn đồng nhất với
  `abs(forecast_real)`.
- Cho phép nhiều service/target/horizon cùng timestamp bằng composite identity.
- Bắt chronology không giảm và duplicate identity.
- Đối chiếu trajectory `desired/available/ready` real-vs-sim thay cho
  `desired == available`.
- Kiểm tra provenance bằng đúng approved hashes.
- Kiểm tra service, execution, target, horizon, coverage và action support.
- Từ chối incomplete/fabricated row và non-finite numeric values.

Regression suite mới: **11 passed**.

## D3

Archive D3 đã được inventory và hash ở `d3/archive_inventory.json`. Kết quả
HOLD-vs-INTERVENTION được tính từ client request-level records và giữ đúng
transition semantics. Đây chỉ là một matched pair:

- transition p95 difference: -2.2255 ms;
- post-transition p95 difference: +2.0125 ms;
- error fraction difference: 0;
- causal generalization: false.

Không gọi đây là action-response fidelity tổng quát. Dữ liệu còn thiếu để định
danh order/carryover và counterfactual ground truth.

## Notebook

`KAGGLE_REACTIVE_PREDICTIVE_MAIN.ipynb` giữ simulator/dynamics/reward/action
contract chung, thêm gate v3 fail-closed và các mode:

- `PREFLIGHT`;
- `TRAIN_REACTIVE`;
- `TRAIN_PREDICTIVE`;
- `RESUME`;
- `EVALUATE`;
- `EXPORT_RESULTS`.

Scientific execution chỉ được phép khi raw v3 evidence manifest có hash và
paired rows hợp lệ. Nếu không có manifest, notebook trả `NO_GO`; không bypass
bằng boolean attestation.

## Phân loại phần chưa giải quyết

| Hạng mục | Phân loại |
|---|---|
| Simulator identity và frozen checkpoint | Đã giải quyết |
| Gate logic | Đã giải quyết bằng source-code fix và tests |
| Tick quantization | Đã định lượng, candidate còn research-only |
| RPS mapping | Có quantitative evidence nhưng chưa đủ external validation |
| Client wall-clock latency | Model approximation error và thiếu identifiability |
| Memory/network/dynamic edges | Structurally unobservable từ simulator hiện tại |
| D3 causality | Một matched pair, ngoài miền hỗ trợ |
| PPO scientific authorization | Bị chặn bởi evidence gate |

## Exact next external action

Thực hiện một matched experiment duy nhất, không cần retrain:

1. ghi monotonic/UTC action admission và API ACK;
2. ghi Pod Ready, desired/available/terminating theo từng service;
3. ghép client request id/window với p95, throughput và error;
4. giữ HOLD/control cùng workload và cùng release;
5. xuất raw JSONL/CSV với schema, split identity và SHA256;
6. chạy gate v3, không sửa threshold.

Đây là phép đo tối thiểu để giải quyết interval-censored readiness, cohort
misalignment và carryover confounding còn lại.
