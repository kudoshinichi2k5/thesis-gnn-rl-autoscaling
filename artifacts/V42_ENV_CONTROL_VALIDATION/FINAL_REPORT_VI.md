# Báo cáo kiểm định điều khiển offline — Reduced Environment V4.2 Mixed Initial

**Ngày:** 25/11/2026  
**Phạm vi:** đúng Environment trong `GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb`; dùng checkpoint đã có, D1 TRAIN và bằng chứng D1–D3/V41. Không mở TEST, không huấn luyện lại, không sửa notebook/checkpoint, không dùng kết quả RequestQueue Simulator.

## Kết luận điều hành

| Câu hỏi | Kết luận | Căn cứ ngắn |
|---|---|---|
| Environment có đúng về toán học không? | **GO trong mô hình đã khai báo** | Bảo toàn work fluid và các bất biến lifecycle/budget được khẳng định ở từng bin; đây không phải chứng minh mô hình đại diện đầy đủ microservice. |
| Implementation V4.2 có đúng không? | **GO có điều kiện** | Cell kiểm định gốc pass; checkpoint nạp đúng qua SB3-Contrib; 504 episode và 30.240 bước không có action ngoài mask; reward khớp công thức. Không tìm thấy lỗi triển khai đủ bằng chứng để sửa. |
| Bằng chứng đã đủ cho huấn luyện RL điều khiển có giá trị khoa học tổng quát chưa? | **PARTIAL / chưa đủ cho kết luận xác nhận** | Học được policy trong mô hình, nhưng capacity và QoS là surrogate; action-response matched quá ít; reward và deadline chưa phải SLO thực; một stress capacity đảo thứ hạng Predictive/Persistence. |
| Có phù hợp cho thí nghiệm mô phỏng giới hạn không? | **GO, nếu ghi rõ là exploratory/simulation-only** | Có thể so sánh policy trong miền D1 đã quan sát và các giả định nêu dưới đây. Không suy rộng sang triển khai hoặc ưu thế trên cụm thật. |

Không có sửa đổi Environment: chưa có defect cụ thể cần hotfix. Không đổi kiến trúc, observation, action, reward hoặc tham số chính; do đó checkpoint không bị làm mất tương thích bởi phiên audit này.

## Tiêu chí và miền bất định đã khóa trước replay

1. **Bất biến toán học/triển khai:** pass nếu các assert gốc V4.2 pass, mọi bước giữ `arrived − completed = backlog` trong tolerance gốc, `ready ≤ desired ≤ physical`, Redis luôn 1, tổng Pod không vượt budget 18, mọi action được mask cho phép và công thức reward tái lập với sai số < `1e−10`.
2. **Factual replay:** không đặt ngưỡng MAE tổng quát sau khi xem kết quả. Báo MAE theo đại lượng và workload; replay quan sát lịch sử là factual agreement, không phải phản thực nhân quả.
3. **Action-response:** gọi là có hỗ trợ điều khiển tổng quát khi có ít nhất hai matched UP/HOLD và DOWN/HOLD độc lập cho mỗi service/action được tuyên bố. D1 event và D2 diagnostic không được tính là cặp matched. Một cặp D3 không đạt tiêu chí tổng quát.
4. **Độ nhạy:** tiêu chí ổn định là thứ hạng đầy đủ của ba PPO đã train và service-direction phổ biến nhất không đổi trong bất kỳ kịch bản bất định đã định trước nào. Một lần đảo thứ hạng được ghi nhận là nhạy cảm; đây là tiêu chí kỹ thuật của audit, không phải kiểm định thống kê.
5. **Miền capacity:** chỉ dùng stress một service theo cực đại `observed throughput / candidate capacity` trong V41: currencyservice ×1,206 (61/2.175 cửa sổ) và frontend ×1,194 (57/2.171). Đây là biên stress liên quan, không phải khoảng tin cậy của V4.2.
6. **Startup:** 14 khoảng READY interval-censored từ 7 D1 TRAIN fit runs, trên 5 service có support. Replay biên thấp/cao của khoảng từng service; giữ nguyên fallback của service thiếu bằng chứng. Chạy thêm điểm D3 ACK→Ready 65,431 giây riêng cho recommendationservice, không gộp với D1 hay gọi là phân bố.
7. **Queue/latency:** bootstrap 500 lần theo run ID của 7 fit runs (không resample từng bin độc lập); lấy bộ hệ số fit cùng deadline ở phân vị 5/50/95 để replay. Đây là sensitivity có phụ thuộc vào tập fit nhỏ, không phải CI ngoài mẫu.

## 1. Factual trajectory: workload và trạng thái

Đã chạy nguyên cell 13 của notebook V4.2 trên 11 execution D1 TRAIN (7 fit + 4 development, bốn workload family). Mỗi file notebook tiêu thụ và từng raw payload của 11 execution được SHA-verify theo manifest. D1 TEST không nằm trong archive. Mô hình GAT–GRU và ba PPO được nạp từ handoff bằng hash đã ghi trong `raw/source_manifest.json`.

| Workload development | CPU MAE (cores) | RPS MAE (ops/s) | Ready/available proxy MAE (replicas) | Client p95 so với proxy MAE (ms) | Completion MAE (client-equivalent/bin) |
|---|---:|---:|---:|---:|---:|
| MMPP | 0,013904 | 0,307275 | 0,002661 | 118,83 | 12,96 |
| NHPP | 0,029079 | 0,607746 | 0,002661 | 872,59 | 36,89 |
| ON/OFF | 0,017872 | 0,441888 | 0,001774 | 270,65 | 12,33 |
| Pareto | 0,033925 | 0,971363 | 0,002217 | 406,83 | 40,58 |

Kết quả cho thấy CPU/RPS/replica proxy bám các trace development khá sát theo MAE, nhưng sai lệch completion và nhất là p95 thay đổi mạnh theo family. NHPP p95 proxy không đạt mức agreement cần để coi latency fidelity đã được xác nhận. Các metric này không đo trực tiếp mọi operation/HTTP error; “client-equivalent” là đơn vị công việc nội bộ của mô hình.

Các assert trong `ReducedCore.advance_bin()` kiểm tra mỗi bin rằng `total_arrived − total_done − backlog` trong tolerance; tại mỗi bin còn kiểm tra thứ tự replica và budget. Tác vụ replay factual cũng chạy qua cùng core. `core_checks()` pass deterministic reset, shape observation 65D/105D, scale-up/down lifecycle, mask/budget và một stress fixture tạo tải nhân tạo. Fixture đó chỉ chứng minh code phản ứng theo cấu trúc đã định, không phải dữ liệu đo thực.

**Phân loại:** bảo toàn công việc và trạng thái là **RESOLVED trong semantics reduced-order**; factual agreement của telemetry là **NON-BLOCKING WITH LIMITATIONS** cho exploratory simulation, nhưng không xác nhận latency/action response. Không dùng RequestQueue v6 hoặc kết quả replay của nhánh simulator cũ.

## 2. Action-response: dữ kiện và giả định cấu trúc

### Bằng chứng thực nghiệm

- **D1:** READY interval events là quan sát lịch sử có censoring và sampling lag. Chúng hỗ trợ một số startup midpoint theo service, nhưng không tạo cặp đối chứng scale-up/hold; replica availability không đồng nghĩa chính xác với thời điểm Pod Ready/API ACK.
- **D2:** sáu diagnostic runs tập trung frontend/currencyservice trong bối cảnh MMPP. Chúng hữu ích để mô tả clock/startup/scale response, nhưng không matched đầy đủ across services/workloads và không chứng minh quan hệ nhân quả tổng quát.
- **D3 B7_11001:** một Pareto matched UP/HOLD, recommendationservice 1→2, 11.964 client rows mỗi nhánh, hai nhánh cùng trace identity và action anchor đúng hạn. Lần đầu thấy Available=2 ở 312,953s kể từ anchor; Pod Ready condition ở 309,189s, tức anchor→Ready 69,189s. API ACK→Ready khoảng 65,431s.

| Cohort p95 | UP (ms) | HOLD (ms) | UP−HOLD (ms) |
|---|---:|---:|---:|
| Trước action [0,240) | 232,419 | 228,243 | +4,176 |
| Chuyển tiếp [240,300) | 234,888 | 237,113 | −2,226 |
| Sau [300,600) | 253,413 | 251,401 | +2,013 |

Tác động QoS ở cặp này nhỏ và đổi dấu giữa cửa sổ; dữ liệu không chứng minh scale-up làm p95 giảm. DOWN được khôi phục nhưng cặp không cung cấp estimate action-response DOWN tổng quát. Không đồng nhất p95 client hoàn tất/không censor với p95 surrogate của simulator.

### Hành vi được áp đặt bởi cấu trúc V4.2

UP tăng desired và physical ngay, Ready tăng sau timer `START`; DOWN giảm desired và Ready ngay, physical giảm sau `DRAIN_TIME`. Throughput là minimum service-capacity sau khi trừ idle CPU; backlog là một fluid queue toàn cục. Vì vậy hướng tác động *trong simulator* gần như được quyết định bởi công thức capacity, nhưng độ lớn và thời điểm dựa trên các hệ số candidate. Timer một giai đoạn không mô phỏng tách rời scheduling, image pull, probe, API delay và sampling.

D3 cho recommendationservice gần với startup candidate `START≈70,24s` ở mức aggregate, nhưng chỉ một service/một can thiệp; không xác nhận startup median/fallback cho 10 service. V4.2 synthetic high-load check cho thấy UP không làm throughput giảm trong core giả lập; đây là **structural consistency**, không phải causal validation.

**Kết luận action-response:** tác động hướng/độ lớn/thời gian là **NON-BLOCKING WITH LIMITATIONS** cho nghiên cứu mô phỏng có gắn nhãn; **insufficient evidence** cho fidelity nhân quả. Không có defect triển khai chứng minh được.

## 3. Sensitivity của checkpoint và baseline

Đã nạp đúng ba checkpoint qua `sb3-contrib MaskablePPO`; dimensions/action đều khớp: Predictive 105D, Persistence 105D, Reactive 65D; cả ba `Discrete(21)`. So sánh dùng đúng 4 trace development × 2 initial modes (recorded/minimum), lặp y nguyên qua 9 kịch bản, tổng 504 episode. Không có training/retraining.

| Kịch bản | Predictive return | Persistence return | Reactive return | PPO đứng đầu |
|---|---:|---:|---:|---|
| Nominal | −1,928 | −2,276 | −3,167 | Predictive |
| Capacity currency ×1,206 | −1,168 | −1,476 | −1,892 | Predictive |
| Capacity frontend ×1,194 | −1,667 | −1,376 | −3,162 | Persistence |
| D1 startup lower envelope | −1,870 | −2,242 | −3,167 | Predictive |
| D1 startup upper envelope | −1,985 | −2,332 | −3,167 | Predictive |
| D3 recommendation ACK→Ready 65,431s | −1,928 | −2,276 | −3,167 | Predictive |
| Bootstrap queue/latency q05 | −1,877 | −2,192 | −3,035 | Predictive |
| Bootstrap queue/latency q50 | −1,872 | −2,182 | −3,024 | Predictive |
| Bootstrap queue/latency q95 | −1,962 | −2,356 | −3,244 | Predictive |

Thứ hạng đầy đủ ba PPO giữ ở 8/9 kịch bản; tiêu chí nghiêm ngặt “không đảo hạng ở bất kỳ scenario nào” **không đạt**, vì riêng capacity frontend ở biên stress liên quan làm Persistence vượt Predictive. Dải return qua các stress: Predictive −1,985…−1,168; Persistence −2,356…−1,376; Reactive −3,244…−1,892. Đây không phải CI hoặc phép kiểm định policy.

Action preference phổ biến nhất giữ nguyên 9/9 kịch bản: Predictive chủ yếu DOWN frontend; Persistence chủ yếu DOWN currencyservice; Reactive chủ yếu DOWN cartservice. Tổng UP/DOWN trong một kịch bản nominal (480 quyết định mỗi policy): Predictive 89/103; Persistence 51/65; Reactive 0/14. Thay capacity làm số action ở service bị stress thay đổi nhẹ; thay startup và queue/latency hầu như không đổi tần suất. Kết quả cho thấy action preference ổn định hơn thứ hạng utility, nhưng PPO có xu hướng DOWN rõ.

### Startup và queue/latency

14 interval D1 TRAIN nằm ở currencyservice 5,835–17,798s; frontend 12,768–25,095s; recommendationservice 64,631–75,635s; cartservice 23,349–29,758s; productcatalogservice 0,764–12,626s. Các khoảng là bounds quan sát interval-censored, không phải CI startup. Sáu service còn lại giữ fallback candidate, vì không có support đủ để dựng range.

Bootstrap theo fit-run cho queue-delay gain: q05 `0`, median `0,02202`, q95 `0,02814`. Deadline-derived q95: 1.355, 1.611, 1.933 ms. Đây là deadline nội bộ rút từ phân bố p95 TRAIN, **không phải SLO do người dùng/vận hành xác định**. Bootstrap chỉ có bảy run với các workload trace tương quan.

## 4. Reward exploitation và scale lặp

Reward của notebook tái lập theo:

`−[0,8 × (offered-weighted latency excess + mean backlog)/BASE_OPS + 0,2 × CPU-request cost + 0,02 × churn]`.

Reward component ledger tái lập công thức từng bước với sai số tối đa `<1e−10`. Backlog không bị cộng terminal bonus lần nữa; mean backlog vẫn bị phạt mỗi interval. Tuy vậy, queue wait đã góp phần vào latency proxy, rồi backlog area lại được cộng riêng trong QoS loss. Đây là **hai tín hiệu QoS tương quan có trọng số**, không phải lỗi bảo toàn hay phép cộng trùng cùng một đại lượng đơn vị; nó có thể làm mức phạt backlog lớn hơn dự định.

Deadline là phân vị 95 của p95 client TRAIN dùng làm ngưỡng calibration, không phải SLO. `http_error_rate=None`; core không mô hình hóa HTTP failures/timeouts/censored work. Do đó reward không đủ đại diện cho toàn bộ QoS.

| Policy/baseline nominal | Return | p95 proxy TB (ms) | Backlog TB | CPU-request core-s | UP/DOWN | Diễn giải |
|---|---:|---:|---:|---:|---:|---|
| Predictive PPO | −1,928 | 802,7 | 24,84 | 2.912 | 89/103 | Composite tốt nhất ở nominal; vẫn scale lặp. |
| Persistence PPO | −2,276 | 849,1 | 39,56 | 2.845 | 51/65 | Tốn ít CPU-request hơn Predictive nhưng QoS xấu hơn. |
| Reactive PPO | −3,167 | 864,1 | 56,19 | 2.882 | 0/14 | Chỉ DOWN; backlog cao hơn, phù hợp incentive tiết kiệm tài nguyên. |
| MIN_REPLICAS | −2,613 | 865,0 | 56,19 | 2.756 | 0/2,25 (UP/DOWN mỗi episode trung bình) | Tốt hơn HOLD do reward coi trọng cost; không phải baseline an toàn. |
| HOLD | −4,940 | 752,7 | 51,53 | 3.344 | 0/0 | QoS proxy trung bình thấp hơn MIN_REPLICAS nhưng cost cao. |

Cooldown được tuân thủ: giữa hai action liên tiếp trên cùng service trong nominal replay, khoảng ngắn nhất đúng 90s, không có vi phạm mask. Tuy nhiên action đảo chiều xảy ra thường xuyên khi vừa hết cooldown: Predictive có 162 đảo chiều trong 164 cặp action liền nhau cùng service; Persistence 91/93. Đây là **oscillation hợp lệ theo code** nhưng bộc lộ churn penalty thấp và hệ động lực/quan sát không chắc chắn. Không chứng minh policy khai thác lỗi triển khai; cần coi là hành vi không ổn định trong simulator và báo cáo trong kết quả cuối. Không tự tăng churn/cooldown hoặc sửa reward trong audit này.

Minimum-replica baseline cho return tốt hơn HOLD dù backlog và latency-excess lớn hơn vì tiết kiệm CPU-request cost. Đây là trade-off đúng theo objective đã khai báo nhưng cho thấy agent có thể chọn giảm tài nguyên trước QoS, nhất là khi deadline chưa phải SLO thực. Không thể gọi kết quả composite là QoS superiority.

## 5. Action scope, nguồn giới hạn và phân loại

`Discrete(21)` gồm HOLD và UP/DOWN ±1 cho một trong 10 controllable services, tối đa một service mỗi decision 30s; Redis cố định. Đây không tương đương yêu cầu ban đầu `MultiDiscrete([3]×10)` cho phép quyết định đồng thời trên nhiều service. Tuy nhiên đây là action space checkpoint hiện tại đã train. Không thay trong audit vì thay action semantics làm checkpoint không tương thích và cần train lại. **Giới hạn scope đã biết**, không phải defect của V4.2 hiện tại.

| Hạng mục | Mô phỏng hạn chế | Dùng làm bằng chứng triển khai |
|---|---|---|
| Conservation, lifecycle, mask, reset, reward arithmetic | **RESOLVED trong semantics code** | Không chứng minh hệ thống thật tuân cùng mô hình. |
| CPU/RPS/Ready factual fit trên 4 development traces | **NON-BLOCKING WITH LIMITATIONS** | Không chứng minh telemetry/live parity. |
| Capacity và bottleneck | **NON-BLOCKING WITH LIMITATIONS**; hard-cap chưa được xác nhận, V41 vượt cap ở số cửa sổ nhỏ | **BLOCKING** cho khẳng định capacity/deployment fidelity. |
| Backlog và latency | **NON-BLOCKING WITH LIMITATIONS**; global client-equivalent fluid backlog, p95 proxy error cao theo family | **BLOCKING** cho QoS/SLO assurance. |
| Startup/lifecycle | **NON-BLOCKING WITH LIMITATIONS**; support 5/11 services, một timer, fallback | **BLOCKING** cho general action timing. |
| UP/DOWN causal action response | **Insufficient evidence**; một matched D3 UP/HOLD, D2 diagnostic không matched | **BLOCKING** cho causal/controller readiness. |
| HTTP errors/failures | Không mô phỏng, không có trong reward | **BLOCKING** cho QoS assurance. |
| Discrete(21) thay MultiDiscrete 3^10 | Hợp lệ cho checkpoint hiện hành, giới hạn action scope | Không đáp ứng yêu cầu multi-service đồng thời. |
| Reward và scaling lặp | Tính đúng, nhưng queue/latency chồng lấn; DOWN/oscillation đáng kể | Không đủ để bảo đảm hành vi vận hành an toàn. |

## 6. Việc tối thiểu tiếp theo

1. **Không sửa code chỉ để policy thắng.** Giữ V4.2 nguyên trạng nếu làm simulation study trong phạm vi đã định; gắn nhãn candidate/reduced-order và đưa sensitivity/oscillation vào báo cáo.
2. Trước thí nghiệm final confirmatory, cần quyết định/ghi rõ deadline reward là ngưỡng calibration hay SLO nghiên cứu; nếu muốn đổi, cần phê duyệt và xem checkpoint cũ là potentially incompatible.
3. Nếu luận văn tuyên bố action-response, bổ sung matched UP/HOLD và DOWN/HOLD tối thiểu cho các service được đưa vào kết luận, với nhiều run/trace độc lập; ưu tiên service/action có support D1/D2/D3. Một cặp mới không đủ cho 10 service.
4. Giới hạn khẳng định capacity theo V4.2/D1 support; không dùng V41 stress ratio làm hiệu chỉnh chính thức. Thu/khôi phục dữ liệu CPU throughput gắn với cùng service/Ready count trước khi tuyên bố capacity fidelity.
5. Báo cáo riêng HTTP errors và QoS đo được trong bất kỳ đánh giá cuối nào; không dùng p95 proxy như client p95.
6. Khóa protocol và giữ TEST kín cho đến khi architecture/evaluation protocol được đóng băng. Không thay action space nếu không chấp nhận retrain và đổi checkpoint.

## Tái lập và nội dung gói

Chạy trong checkout repo bằng Python có phiên bản tương thích với dependency runtime, sau khi cài `scipy` và `sb3-contrib` vào môi trường được chọn:

```powershell
$deps = Join-Path $env:TEMP 'v42-env-control-validation-deps'
$env:PYTHONPATH = $deps
python artifacts/V42_ENV_CONTROL_VALIDATION/run_v42_control_audit.py --repo . --runtime-deps $deps
```

Script chỉ giải nén D1 TRAIN-only v5 vào `%TEMP%`; nó kiểm SHA raw files, nạp notebook cells 2/5/7/8/9/11/13, giữ cell Environment nguyên vẹn, nạp checkpoint bằng SB3-Contrib và chạy inference/evaluation. Package v5 có schema cũ hơn notebook v6 và RequestQueue SHA khác. Script chỉ bỏ qua hai điều kiện version/source-identity này sau khi xác minh manifest, đúng 11 execution D1 TRAIN và tất cả files notebook dùng; RequestQueue không được import/chạy. Những SHA khác và phiên bản data package được ghi trong `raw/source_manifest.json`. Đây là giới hạn provenance cần công khai, không được gọi là byte-for-byte reproduction của archive v6.

Gói gồm script tái lập, notebook nguồn, checkpoint frozen, package D1 TRAIN-only cần để chạy lại, output raw factual replay, 504 episode sensitivity, step/action/reward ledger, bootstrap draws, D3 source evidence và report này. Không chứa D1 VALID/TEST payload. Không có sửa đổi Environment, checkpoint hoặc kết quả huấn luyện.
