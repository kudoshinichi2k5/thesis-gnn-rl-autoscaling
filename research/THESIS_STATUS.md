# Trạng thái chuẩn của luận văn và Digital Twin

## Milestone 2B — final correctness fix

Đã sửa vòng implementation tập trung trước khi chạy Kaggle:
- Notebook/chính sách mount: bỏ giả định chỉ có một campaign copy và một module copy; campaign/module duplicate được so SHA-256, copy trùng được chấp nhận, copy xung đột bị từ chối. Module được chọn từ một package root `d1_train_only_v4_replay` duy nhất.
- Replay scaling: bỏ vòng `while`, chỉ áp action `-1/0/+1` trong mỗi interval, kiểm target 1–4 và Redis bằng 1; jump nhiều replica được ghi limitation thay vì invent action.
- Workload: replay exact top-level operations từ `client_requests.csv` (`GET /`, `/product`, `/cart`, `/cart/checkout`, `/setCurrency`). Khi thiếu identities, chỉ cho phép fallback source-defined approximate; không gắn nhãn synthetic như lịch sử HTTP thực.
- Measurement: quy epoch client sang relative time, CPU mean 30s tương thích, throughput completion HTTP, và latency completion cohort; p95 không alignment được ghi `UNSUPPORTED`.
- Accounting: conservation có completed/cancelled/rejected/unfinished/offered. RPC wall-time được giữ `UNSUPPORTED_IN_REQUEST_QUEUE_CORE`.
- Kết luận khoa học: giữ `SIM_REPLAY_LIMITED` cho đến khi có output replay Kaggle thực tế; không dùng passing tests làm thay bằng bằng chứng empiricism.

Files chính: [factual_replay_validation.py](../modeling-common/factual_replay_validation.py), [package_d1_replay_v4.py](./package_d1_replay_v4.py), [train_ppo_kaggle.ipynb](../notebooks/rl/train_ppo_kaggle.ipynb), [test_factual_replay_validation.py](../tests/test_factual_replay_validation.py).

**Test tập trung cuối**
- 5 test batch smoke pass cho duplicate/conflict/module version/replica/authorization/workload/notebook contract.
- Full replay four-family local: 5 test pass trong batch full replay; thời gian thực tế khoảng 544 giây.
- Warning không chặn: PytestRemovedIn10Warning.

**Package cuối**
- [d1_train_only_v4_replay.zip](./kaggle_packages/d1_train_only_v4_replay.zip)
- SHA-256: `fbc21aba78acbce82ed130a388d4571a747437cc746032ec8124cd885040ab3e`

**Save & Run All trên Kaggle**
1. Attach Dataset `thesis-kienle` với package v4.
2. Mở notebook canonical.
3. Run All trong chế độ calibration/replay.
4. Tải `/kaggle/working/thesis_calibration_replay_v1.zip`.

## Mốc Milestone 2B — Replay factual pipeline sẵn sàng

Trạng thái hiện tại: **CALIBRATION_EXECUTED_LIMITED_NOT_VALIDATED**. Notebook hiện tại giữ calibration v3 thành công và được nối replay factual; chưa có kết quả replay Kaggle thực tế để công bố `SIM_REPLAY_VALIDATED_WITH_LIMITS` hoặc `SIM_REPLAY_LIMITED`.

**Thay đổi implementation**
- Thêm [factual_replay_validation.py](../modeling-common/factual_replay_validation.py): replay 4 execution đại diện NHPP/MMPP/ON/OFF/Pareto, dùng arrival trace, capacity schedule, node/service/client 30s và các module simulator hiện có.
- Thêm [package_d1_replay_v4.py](./package_d1_replay_v4.py): mở rộng package D1 TRAIN v3 thành một package replay duy nhất, đồng thời đóng gói `request_queue_simulator.py`, `boutique_request_paths.py`, `session_workload.py`, `control_oriented_simulator.py`, `request_queue_gym.py`, `calibration_pipeline.py` và replay module.
- Cập nhật [train_ppo_kaggle.ipynb](../notebooks/rl/train_ppo_kaggle.ipynb) bằng hai cell replay tối thiểu sau calibration v3; không thay hoặc retrain GAT–GRU, không chạy PPO, không mở sealed TEST.
- Giữ input layout auto-extracted `/kaggle/input/thesis-kienle`; không cần attach thêm calibration output vì nominal được tái tạo trong cùng Run All.

**Kiểm thử local**
- 20 test pass: replay package/module 2 test, request queue 12 test, Simulation Core acceptance 6 test.
- Hai warning không chặn: PytestRemovedIn10Warning và Gym Box upper bound vô hạn.
- Không chạy fitting; không truy cập cluster/TEST; không train PPO.

**Package replay**
- [d1_train_only_v4_replay.zip](./kaggle_packages/d1_train_only_v4_replay.zip)
- SHA-256: `e36d2542a2d5123abcddf16ed8d2ee246d46f31aaac4b5a3b29221b38fc6db7d`

**Chạy Kaggle**
1. Cập nhật/attach package v4 làm Dataset `thesis-kienle`; dataset được Kaggle auto-extract.
2. Mở notebook canonical và Run All: calibration v3 chạy lại, sau đó replay 4 scenario và 3 variant.
3. Tải `/kaggle/working/thesis_calibration_replay_v1.zip`.

ZIP output kỳ vọng gồm factual replay JSON, nominal calibration JSON và provenance JSON. Kết luận còn phải dựa trên output thực; không có cổng chính xác giả định 60–70%.

## Mốc Calibration & Validation — PIPELINE SẴN SÀNG, CHƯA CHẠY KAGGLE

Trạng thái: **CALIBRATION_PIPELINE_READY**. Chưa có fitting thực tế; chưa công bố `CALIBRATION_VALIDATION_PASS` hoặc `CALIBRATION_VALIDATION_LIMITED`.

**Thay đổi kỹ thuật**
- Cập nhật [request_queue_simulator.py](../modeling-common/request_queue_simulator.py) để hoàn thành job theo thời gian nhỏ hơn tick. `completed_at` dùng công việc core-seconds còn lại chia cho capacity; stage hạ lưu nhận `enqueued_at` thực tế. Sửa này loại bỏ floor nhân tạo một giây cho request đơn giản, nhưng chưa khẳng định latency cluster đã calibration.
- Thêm [calibration_pipeline.py](../modeling-common/calibration_pipeline.py): đọc D1 TRAIN, fit CPU work core-seconds/invocation khi request_count dương và throttle dưới 10%; effective capacity dùng giả định nominal 80% CPU limit.
- Thêm [package_calibration_kaggle_v1.py](./package_calibration_kaggle_v1.py) để tạo package Kaggle versioned.
- Cập nhật [train_ppo_kaggle.ipynb](../notebooks/rl/train_ppo_kaggle.ipynb) với chế độ `CALIBRATION_ONLY`; các cell lịch sử còn lại ở dạng raw và không thực thi.

**Kết quả local**
- Tổng batch: 19 test pass; request queue 12/12, acceptance 6/6, package integrity 1/1.
- Hai cảnh báo không chặn: tên lớp pytest/anyio cũ và Gym Box upper bound vô hạn.
- Không fitting local, không truy cập cluster, không mở TEST, không sửa GAT–GRU và không chạy PPO.

**Tham số và giả định**
- CPU demand: median có trọng số core-seconds/request-count trong D1 TRAIN.
- Effective capacity: nominal 80% CPU limit; CPU limit không là hard throughput limit.
- Startup: nominal 25s; sensitivity 15/25/35s.
- Drain: nominal 5s; sensitivity 2/5/10s.
- RPC/network: nominal 0ms; sensitivity 0/5/10ms.
- D1 validation/control, D2 và v5 chỉ là development/sensitivity reference, không dùng fit và không phải confirmation độc lập.
- Latency chỉ so sánh được khi start/completion cohort và clock alignment tương thích.

**Package Kaggle**
- Tệp: [thesis_calibration_v1.zip](./kaggle_packages/thesis_calibration_v1.zip)
- SHA-256: `ae645dfdbf788a7d8ff1ab0839d9cd206958eebb310ed6458c17592071b93b9c`

**Run All Kaggle**
1. Attach ZIP làm input hoặc upload vào Dataset `thesis-kienle`.
2. Mở notebook canonical, đặt `THESIS_MODE=CALIBRATION_ONLY`, Run All một lần.
3. Tải `/kaggle/working/thesis_calibration_results_v1.zip`.

ZIP kết quả gồm `calibration_parameters.json`, `measured_vs_simulated.json`, `provenance.json`, `input_package_manifest.json`. Chưa kết luận empirical PASS; một bước tiếp theo duy nhất là chạy Kaggle và xét output thực.

## Mốc Simulation Core — ĐẠT

Trạng thái: **SIMULATION_CORE_PASS**. Mốc này chỉ xác nhận cấu trúc phần mềm có thể chạy mô phỏng, chưa phải calibration, Digital Twin, đánh giá PPO hoặc ủy quyền train PPO.

**Thay đổi thực tế**
- Cập nhật [request_queue_simulator.py](../modeling-common/request_queue_simulator.py): tách offered/admitted/completed/rejected/cancelled/unfinished; bổ sung queue limit có cấu hình; giữ 11 service, Redis cố định một replica; hỗ trợ 10 action độc lập và scale đồng thời; duy trì desired/starting/ready/terminating/physical, startup, drain và accounting.
- Cập nhật [test_simulation_core_acceptance.py](../tests/test_simulation_core_acceptance.py): suite chấp nhận nhỏ cho action 10 chiều, phụ thuộc tuần tự/parallel và join, conservation accounting, queue, lifecycle, bottleneck có cấu hình, bốn workload family, seeded reproducibility và throughput.
- Giữ GAT–GRU, dữ liệu D0/D1/D2, dữ liệu continuous v5, reward và forecast khỏi milestone này; không có calibration, fitting, live cluster, mở TEST hoặc data collection.

**Kết quả kiểm thử**
- Suite chấp nhận Simulation Core: 5/5 pass.
- Regressions hẹp của request queue/Gym: 12/12 pass.
- Cảnh báo không chặn: một warning pytest/anyio về tên lớp `pytest.CallSpec`; môi trường Gym cảnh báo Box có upper bound vô hạn.
- Doanh thông mô phỏng đo lần chạy trên máy phát triển: khoảng 78.489 environment-equivalent steps/second với 300 tick/step, demand và arrivals fixture. Đây là chỉ số phần mềm, không phải số calibration hay benchmark cluster.

**Giả định mô hình còn mở, chưa calibration**
- `demand_core_seconds`, `effective_capacity_cores`, startup/drain, tick và queue limit là tham số giả lập có cấu hình; chưa được fit.
- Capacity là hiệu dụng ước lượng per service/replica; không suy ra latency hoặc CPU cluster theo counterfactual.
- Network/RPC, ingress, timeout, retry, throttling, batching và routing side-effects chưa mô hình.
- Dữ liệu hiện có không được dùng để khai báo action response đã calibration; mọi bottleneck trong acceptance suite do capacity/workload/config sinh ra tự nhiên.

**Dữ liệu và tham số cho Calibration & Validation tiếp theo**
- D0: 32 forecasting runs.
- D1: 30 calibration/intervention runs, gồm sealed TEST; chỉ được sử dụng sau khi milestone calibration được mở.
- D2: 6 diagnostic intervention runs.
- Continuous pilot v5: 4 arm hoàn tất, 13.712 client operations và 743 inventory observations.
- Profile/manifest/predictor GAT–GRU hiện có, application source v0.10.7, Kubernetes manifests và measurement utilities được giữ nguyên; không thu thêm dữ liệu.

## Mục tiêu và trạng thái

Nghiên cứu autoscaling Online Boutique trên K3s/OpenStack, với dự báo Edge-aware GAT–GRU và điều khiển PPO so với HPA. Giả thuyết cần kiểm định, không phải kết quả đã chứng minh: dự báo 30/60 giây giúp quyết định sớm hơn reactive PPO và HPA, cải thiện QoS client và/hoặc chi phí tài nguyên trong các workload có hỗ trợ bằng chứng. Đóng góp dự kiến là tích hợp dự báo quan hệ dịch vụ với điều khiển autoscaling có ràng buộc; runner can thiệp chỉ là công cụ đo lường.

Giai đoạn hiện tại là **thử nghiệm cơ chế hàng đợi theo yêu cầu mới**, chưa phải training PPO. QoS profile v2 cũ vẫn được giữ nguyên; simulator hàng đợi mới chưa được calibration hoặc kiểm định thực nghiệm. Sealed TEST không được mở.

## Mô phỏng request-stage mới — chưa hoàn thành handoff PPO

Đã thêm [đường gọi ứng dụng](../modeling-common/boutique_request_paths.py), [lõi hàng đợi](../modeling-common/request_queue_simulator.py), [session workload](../modeling-common/session_workload.py), [Gym wrapper](../modeling-common/request_queue_gym.py), [reference forecast](../modeling-common/reference_forecasts.py) và [baseline mô phỏng](../modeling-common/request_queue_baselines.py). Đây là code mới theo yêu cầu kiến trúc hiện tại; không sửa profile v2 hay simulator cũ.

Đường gọi dựa trên source Online Boutique `v0.10.7`: frontend handlers và `rpc.go`, `checkoutservice/main.go`, `recommendation_server.py`, `RedisCartStore.cs`, cùng [driver](../load-testing/locustfile.py). Có browse, product, view cart, add, currency và checkout; redirect được tính trong cùng top-level operation. Cart có số sản phẩm phân biệt 0–9; GET/SET Redis là stage riêng. Các handler được mô hình tuần tự theo source; core hỗ trợ nhóm parallel với join nhưng không tự bịa parallelism. Bỏ qua network/RPC overhead và lỗi ứng dụng; frontend CPU trước các RPC là một stage xấp xỉ, không tính CPU caller trong thời gian chờ. Không tính p95 bằng tổng p95 dịch vụ.

Core FIFO theo service, tính công việc CPU theo core-seconds, tách CPU request, limit và effective capacity nhập tường minh. Mỗi service stateless có action DOWN/HOLD/UP đồng thời; Redis cố định một. Replica mới chỉ phục vụ sau startup; terminating không nhận việc mới, hoàn tất việc đang làm trong drain hoặc hủy request và ghi counter khi drain hết. Không có budget vật lý 17 trong simulator này. Tick lượng tử hóa admission, completion và stage dependencies: ở tick 1s, mỗi nhóm tuần tự mất ít nhất một tick, vì vậy **latency số không phải ước lượng hợp lệ ở độ phân giải đó**. Công việc nhiều invocation có thể dùng hết capacity trong một tick. Pod-seconds tính cả starting/terminating. Lifecycle dùng cùng `ServiceSpec` và thứ tự service của core cũ, nhưng **không tái sử dụng state machine cũ** vì code cũ chặn downscale và khóa năm service; cần hòa giải/test thêm trước khi coi integration hoàn tất.

Session NHPP/MMPP/Pareto chờ response và think time trước action tiếp; ON/OFF dùng client state theo source. Các kết quả request được giả định thành công trừ cancellation khi drain; chưa mô hình đầy đủ race cookie/cart, timeout, network, ingress hay retries. Reward nhận trọng số khai báo, dùng active-request-seconds, Pod-seconds, thay đổi replica, cancellation và unfinished cuối episode; chưa có cấu hình reward chính đã phê duyệt. Observation reactive gồm CPU trung bình 30s và desired/ready/physical; predictive thêm forecast CPU và sampled RPS +30/+60 cho 10 service. Forecast factual giữ cấu hình/policy gốc, không phụ thuộc action và không phải future truth; còn phải xác minh trace và clock origin trước khi replay tương ứng. Chưa có closed-loop synthetic graph history.

Kiểm thử dùng 51 arrival đầu 30s trong v5 và parameter **giả định**, không phải fit hay validation; hai boundary D1 factual đã chạy checkpoint gốc đủ 10 service. D1 TRAIN profile có 2.092 bin, 11 executions, 4 trace groups; CPU có mặt 2.092/2.092 bin ở mọi service, nhưng sampled server-span RPS của checkout/email/payment chỉ lần lượt 1.158/1.172/1.186 bin, Redis 0. Median CPU cores lần lượt frontend 0,45342, ad 0,02730, cart 0,10234, checkout 0,01324, currency 0,43943, email 0,00716, payment 0,00361, productcatalog 0,15393, recommendation 0,14555, Redis 0,01589, shipping 0,01265. Đây là quan sát mô tả phụ thuộc workload/replica, **không phải CPU demand mỗi invocation hay capacity đã fit**.

**Chưa hoàn thành:** chưa xây calibration Kaggle và sensitivity có provenance cho demand/capacity/lifecycle, chưa đồng bộ event trace với factual reference theo driver clock, chưa so sánh throughput/CPU/latency với measurement compatible; policy PPO và evaluation/training/export chưa được tích hợp. HPA-like và heuristic mới chỉ có test software, không tương đương native HPA. Do đó [notebook canonical](../notebooks/rl/train_ppo_kaggle.ipynb) vẫn là phiên bản cũ, không tạo ZIP mới hoặc hướng dẫn Run All sai lệch. Chưa có căn cứ gọi môi trường là calibrated hoặc sẵn sàng train. Không fit/train local, không truy cập cluster hoặc TEST.

Kiểm thử mục tiêu: 29 pass; cảnh báo pytest dependency và Box observation không có upper bound. Không có bằng chứng PPO convergence hoặc ưu thế. Bước tiếp theo là hoàn thiện calibration, trace alignment và Kaggle workflow trước khi xin duyệt giả định và train.

## Brief quyết định CPU/resource trước đó — lịch sử

**Đã hoàn thành:** checkpoint Edge-aware GAT–GRU và serving factual giữ nguyên; preprocessing predictor, profile thực và mô phỏng lifecycle/resource đã được kiểm tra; có đặc tả HPA, heuristic reactive/predictive, shadow chỉ đọc và phân tích offline bằng chứng controller. Đây là đóng góp về dữ liệu, hợp đồng inference và công cụ; chưa có bằng chứng PPO tốt hơn HPA trên cluster.

**Đóng băng QoS Twin:** chưa có telemetry/reward phản thực, physical inventory và non-hold reversible đồng bộ đủ tin cậy; không suy chất lượng simulator từ factual inference. Không đổi store profile v2, simulator hoặc notebook và không tìm thêm mô hình QoS.

**CPU-response tập trung:** [script tái lập](./analyze_v5_cpu_response.py) kiểm tra SHA archive, trace, journal, driver, sampled Pod UIDs và Prometheus; [kết quả](./thesis_dynamics_development_v1/v5_cpu_response_check.json) dùng bốn arm v5 một trace MMPP, thứ tự cố định. Hai cửa sổ trước action (30–90s) và năm cửa sổ sau (240–390s), mỗi cửa sổ 30s; tất cả có inventory bao quanh ổn định, cấu hình nền thực khớp trong các phép so sánh và physical không quá 17. Clock controller→loadgen có offset và uncertainty đo được nhưng clock Prometheus chưa có bound: so khớp CPU theo thời gian chỉ là **nominal**, không khẳng định alignment chính xác hoặc hiệu ứng nhân quả.

| Arm, 240–390s | Frontend ready | CPU app trung bình (cores) | CPU sidecar trung bình | HTTP starts / completions |
|---|---:|---:|---:|---:|
| HOLD_1 | 1 | 0,12042 | 0,22158 | 1.173 / 1.174 |
| UP_1_TO_2 | 2 | 0,12489 | 0,18751 | 1.174 / 1.176 |
| HOLD_2 | 2 | 0,06072 | 0,14021 | 1.172 / 1.172 |
| DOWN_2_TO_1 | 1 | 0,08906 | 0,14719 | 1.173 / 1.172 |

Mỗi arm có cùng 207 scheduled **sessions**, không đồng nhất session với HTTP operation; throughput completions khoảng 7,81–7,84/s, start-cohort errors trong đoạn này đều 0. Đây không loại trừ lỗi chuyển tiếp bên ngoài đoạn. CPU là Prometheus `rate` app-container 30s, loại proxy; raw counter frontend xác định `container=server`, nhưng chưa xác nhận đầy đủ population HPA live. Counter 10s có ba mẫu/Pod/cửa sổ; sau downscale vẫn tồn tại series Pod đã dừng với counter phẳng, không được đếm thành capacity. Không có query failure 30s được báo; app throttling cao nhất trong đoạn 0,008475 ở HOLD_1, các arm khác 0, không chứng minh mọi thời điểm đều không throttled.

Trung vị chênh CPU theo năm cửa sổ tương quan: UP_2 − HOLD_2 = **+0,035637** cores (range +0,019614 đến +0,133959); DOWN_1 − HOLD_1 = **−0,033287** (−0,068486 đến +0,012016); HOLD_2 − HOLD_1 = **−0,058267** (−0,117027 đến −0,006394). Hai cửa sổ trước action cho UP_1 − HOLD_1 +0,000791 và DOWN_2 − HOLD_2 +0,0012435 cores. Các cửa sổ không phải replicate độc lập; không ước lượng CI từ chúng. D1 có hai so sánh currency Pareto cùng trace với median aggregate 2 replicas khoảng 1,39× và 1,43× 1 replica, frontend không có cặp execution phù hợp. Cả hai nguồn không đủ biện minh mô hình đơn giản coi aggregate CPU demand bất biến khi scale; khác biệt UP_2 và HOLD_2 dù cùng ready cũng không cho phép quy toàn bộ sai khác cho action.

**Formulation đề xuất, chưa được phê duyệt hoặc implement/train:** scope khởi đầu frontend desired 1–2, background nguyên vector, một action hold/up/down mỗi 30s; down chỉ được mở sau khi có bằng chứng drain và resource an toàn. Observation as-of gồm CPU `server` hiện tại/request, desired/ready/pending/terminating/physical, cooldown, và predictive variant thêm dự báo CPU/RPS +30/+60; reactive variant không có forecast, các thành phần khác và action/reward giữ nguyên. Với population hợp lệ, \(u_s=CPU_{server,s}/request_{server,s,ready}\), đề xuất \(r_t=-\alpha\sum_s\max(0,u_s-\tau_s)^2-\beta\int_t^{t+30}P(x)dx/30-\gamma|\Delta replicas_t|\). P tính physical Pod kể cả pending, terminating và Redis; mask transition, cooldown, giới hạn 1–2 và 17 Pod; missing inventory/CPU không biến thành reward thuận lợi. Supervisor cần chọn target \(\tau\), hệ số \(\alpha,\beta,\gamma\), xử lý saturation/throttle và chấp thuận thay đổi mục tiêu từ QoS trực tiếp sang CPU/resource. CPU đo được dưới saturation không phải latent demand; bất kỳ model action-dependent nào phải được kiểm tra theo workload, throughput, lifecycle và config trong vùng support, không giả định invariance hay extrapolate.

**Forecast-history blocker:** predictor vẫn cần 18×10s, đủ thứ tự 11 nodes/15 edges và preprocessing frozen; zero-fill sampled span hợp lệ không tạo counterfactual telemetry. Một policy training hợp lệ cần từng tick telemetry joint mô phỏng theo action, workload và lifecycle, rồi chạy preprocessing/serving gốc; replay tương lai factual hoặc chỉ giảm dimension PPO không giải quyết closure. Dữ liệu hiện tại chưa chứng minh cách sinh history đó, nên chưa có môi trường CPU predictive PPO hay quyền train.

**Controller và evaluation:** [baseline](../modeling-common/comparison_baselines.py) nhận giới hạn HPA 1–2 cùng giới hạn heuristic; [shadow](../load-testing/shadow_controller.py) có lựa chọn scope frontend hoặc restricted multi-service, chọn tối đa một up và giữ kiểm tra fresh inventory, checkpoint, throttle và budget. Đây chỉ là đề xuất read-only; downscale chưa được phép. HPA native không tự enforce global physical cap hay action đơn lẻ. [harness](./controller_evaluation.py) là phân tích offline, không phải live controller runner; cần thiết kế/approval runner có guard server-side và recovery trước khi đánh giá thực. So sánh thực phải ghép trace/workload, replica bounds, budget, phục hồi original state và báo client latency, errors, SLO, throughput cùng Pod-seconds; không khẳng định live readiness.

**Phép đo có điều kiện:** một block v5 bốn arm HOLD_1/UP_1→2/HOLD_2/DOWN_2→1 trên một trace MMPP độc lập, cùng config nền thực, tối thiểu **2.580s/43 phút** cộng startup, collection, timeout, restore và overhead. Mục đích là kiểm tra lặp lại frontend CPU/throughput/lifecycle, population từng Pod và bound clock Prometheus–loadgen; nếu không đủ inventory, counter/clock, trace hoặc có safety abort thì dừng. Một block chỉ có thể bác bỏ hoặc củng cố có giới hạn giả thuyết CPU trong vùng đó, không tự xác nhận tổng quát, predictor history phản thực hay PPO; không tự đăng ký/chạy. Nếu không có phương án closure dự báo trong ngân sách luận văn, không tuyên bố predictive PPO đã hoàn tất.

**Kiểm thử phiên này:** 21 test mục tiêu pass; một warning dependency pytest. Không fit/train local, không truy cập cluster, không thu dữ liệu, không mở TEST. Notebook canonical và profile v2 được giữ nguyên.

**Quyết định cần phê duyệt:** chấp thuận hoặc bác bỏ scope frontend 1–2 và reward CPU/resource trên, đồng thời giữ QoS làm kết quả đánh giá thực bắt buộc; quyết định phép đo có điều kiện sau khi làm rõ feasibility forecast-history. Không hiểu approval scope là approval train hay chạy cluster.

## Quyết định profile trước đó — lịch sử

Đã sửa [builder](./build_empirical_profiles.py), [môi trường](../modeling-common/empirical_profile_env.py) và tạo [store v2](./empirical_profiles_v2/), giữ nguyên store v1. Builder gọi trực tiếp `forecast_data.prepare_runs`/`build_run_arrays` với `correct_coverage=False`, đúng thứ tự checkpoint, sampled units, warmup và scaler frozen. Zero-fill span/edge vắng và forward-fill gauge là **mã hóa lịch sử**, không phải khẳng định phép đo bằng zero. Provenance tách Redis không quan sát được, sampled rows vắng, missing gauges và query/truncation failure; collector failure không được coi là valid empty window. Bốn lịch sử D1 thực thuộc NHPP/MMPP/ONOFF/Pareto đã đối chiếu toàn bộ raw encoded arrays với preprocessing gốc và output thực checkpoint ở +30/+60 cho cả CPU và RPS của năm service.

| Thước đo D1 | Trước v1 | Sau v2 |
|---|---:|---:|
| Bin sau chọn lọc | 2.114 | 2.092, do áp warmup gốc |
| Đủ raw telemetry predictor | 0 | 0 |
| Input predictor mã hóa theo preprocessing gốc, collector không báo failure | không có | 2.092 |
| Start cohort hoàn tất trong 10s | 104 | 104, chỉ dùng diagnostic cũ |
| Completion cohort quan sát được trong bin | chưa hỗ trợ | 2.092 |
| Physical inventory D1 được xác minh | 0 | 0 |

Có 1.344 history 18 bin liên tục; 36.600 completion trong các bin này xuất phát từ request bắt đầu ở bin trước. Completion cohort dùng `t_end` trong bin, gồm lỗi/timeout có kết quả, không loại request dài; start cohort và censoring vẫn giữ riêng. Completion cohort không giống start cohort và không bao gồm request còn in-flight. Future outcome của donor không vào policy observation.

D1 `state_vector` giữ desired/available và **null** cho pending/terminating/physical chưa đo; lifecycle và action context được ghi rõ là steady theo desired/available và 30s washout screen, không chứng minh physical stable. Đã khôi phục 743 inventory observations v5 với timestamp và Pod UIDs riêng; physical tổng 14–15, frontend có quan sát startup desired=2/ready=1/physical=2. Không chuyển inventory v5 sang D1: hai cấu hình đầy đủ frontend 1 và 2 của v5 đều khớp **0** profile D1. D1 có bốn trace group nhưng mỗi scenario chỉ một group; hold-out execution cùng trace được phép và gắn nhãn dependent, không gọi là independent trace validation.

Môi trường giữ tick telemetry 10s, một quyết định mỗi 30s, donor block liên tục, finite transition context và recovery screen 30s; mask không đọc workload as-of tương lai. Khi diễn biến thực ra khỏi support, run abort ngoài reward, không tạo terminal có lợi. Cooldown, startup và physical cost dùng structural simulator; downscale vẫn bị chặn vì drain chưa được xác nhận. Reset factual D1, inference checkpoint và kiểm tra mask đã chạy thực; physical được mã hóa kèm cờ unknown và `step` từ chối tính reward vì không có inventory thật. Đây không phải rollout action-dependent đã được xác nhận. Simulator fixture đi qua startup và 30s chỉ xác minh phần mềm. Recovered v5 journal không tự cung cấp 10s edge client-span p95: collector v5 ghi 5s quantiles, không thể tính chính xác p95 của hai bin 5s. Chưa có non-hold reversible với telemetry/reward/inventory đồng bộ và independent validation; không authorize PPO.

**Quyết định:** chưa đủ cơ sở cho bounded QoS-oriented RL; dừng mở rộng QoS dynamics, không tạo candidate hay notebook mới. Notebook và ZIP v1 bên dưới là handoff diagnostic lịch sử, không chứa store v2; không yêu cầu chạy lại vì chỉ lặp thống kê local.

### Phương án CPU/resource cần supervisor chấp thuận

State dự kiến: CPU cores thực đo và utilization = CPU cores / (ready replicas × CPU request), desired/ready/pending/terminating/physical khi có inventory, cooldown và forecast CPU/RPS +30/+60 của checkpoint. Hai PPO reactive/predictive dùng cùng state, actions, mask, budget và reward; reactive không nhận forecast, predictive nhận forecast frozen. Giữ 10s telemetry, quyết định 30s và physical Pod budget 17.

Reward đề xuất, **chưa phê duyệt và chưa implement/train**: với \(u_s\) là CPU/request của service ready, \(\tau_s\) là target supervisor chọn, \(P(t)\) là physical Pods, \(a\) là số replica thay đổi, \(r=-\alpha\sum_s\max(0,u_s-\tau_s)^2-\beta\int P(t)dt/30-\gamma|a|\). Pod-seconds tính cả pending/terminating; không áp dụng reward khi số liệu hoặc inventory không xác minh. QoS client không còn là thành phần reward; latency, error, SLO và Pod-seconds phải đo độc lập trên Kubernetes thực với workload/budget/restoration giống nhau. Thay đổi reward và giảm claim tối ưu QoS sang CPU/resource là thay đổi scope cần supervisor phê duyệt.

Không giả định tổng CPU demand bất biến khi scale: kiểm tra theo workload ngoại sinh, full background vector, lifecycle và action timing; CPU bị ảnh hưởng routing, sidecar, batching, saturation, retries và throughput. Kiểm tra mô tả D1 cùng scenario/rate/config nền, khác execution: frontend không có cặp 1→2 phù hợp; currency có cặp nhưng cùng trace phụ thuộc. Riêng hai cặp Pareto có median CPU aggregate ở 2 replicas khoảng 1,39× và 1,43× ở 1 replica; đây là association theo các cửa sổ tương quan, không phải causal effect hay bằng chứng bất biến. V5 bốn arm có thể đối chiếu CPU aggregate và lifecycle theo cùng trace, nhưng một trace không chứng minh khả năng tổng quát. Nếu sau đo mà invariance chỉ đúng trong một vùng, giả định đó chỉ dùng trong vùng với uncertainty, không extrapolate.

Một block v5 bốn arm trên một trace độc lập có giá tối thiểu 2.580s/43 phút trước overhead và có thể thay đổi quyết định về tính lặp lại frontend CPU/lifecycle; nó **không** tự giải quyết missing 10s edge quantile, matching đầy đủ D1-v5 hoặc independent QoS dynamics. Không tự đăng ký hay chạy block. Chỉ xem xét phép đo sau khi supervisor chọn scope và xác định chính xác dữ liệu nào làm thay đổi quyết định.

Kiểm thử thực: 61 pass, một cảnh báo dependency pytest; bốn scenario D1 chạy inference checkpoint, v5 journal được xác minh, 30s decision và completion cohort có long request được test. Không fitting/training local, không truy cập cluster hoặc TEST. **Bước tiếp theo duy nhất:** trình supervisor phê duyệt hoặc bác bỏ scope/reward CPU/resource trước bất kỳ PPO training hay thu thập mới.

## Cập nhật profile-driven ban đầu — lịch sử

Không tiếp tục tìm kiếm regression action-stratified.  Washout 30 giây chỉ là bộ lọc; 319 bin có ready >17 và bị loại khỏi phân tích budget. Tất cả bin đều thiếu bằng chứng inventory vật lý đầy đủ; ready ≤17 không chứng minh physical ≤17. Scheduled rate là trung bình lịch sử trước bin, không phải HTTP starts. State giữ đủ 11 service; client rows giữ start/end, lỗi và censoring. Không đọc TEST.

Có 104/2.114 cohort start hoàn tất trước cuối bin, trong đó 91 bin có ready ≤17. Việc chỉ lấy các cohort này thiên lệch chống request dài; không dùng làm reward huấn luyện. Raw đối chiếu start cohort được test; missing span không đổi thành zero. Không bin nào có đủ input predictor, đặc biệt Redis thiếu server-span `rps_in`, delta/per-replica và p50/p95; cạnh `cartservice→redis-cart` thiếu call rate, ratio và client-span p95. Các cạnh/service thưa khác cũng thiếu. Không có telemetry phản thực đầy đủ 18×10s. Việc preprocessing lịch sử điền zero không xác nhận zero là phép đo.

[Báo cáo thực](./empirical_profiles_v1/diagnostic_evidence.json) và [predictions](./empirical_profiles_v1/diagnostic_matched_predictions.json) là thống kê mô tả, không fitting. Có 15 cạnh kề cấu hình theo scenario và khoảng workload, không phải matched causal effect hay reversible graph. Mỗi scenario chỉ có một trace group; **0** hàng có donor độc lập cùng scenario. So sánh hold-out execution cùng trace, cùng scenario/config và rate chính xác chỉ có 4 hàng cùng population: MAE p95 donor 101,42ms, persistence 38,59ms, tính theo execution; dữ liệu bị chọn theo completion và không độc lập. Không đủ evidence cho up/down matched hay conditional rollout thực. Grey-box v2 cũ cũng chỉ có 4/22 upscale so sánh được và persistence tốt hơn; các kết luận đó không chuyển thành xác nhận profile backend.

[EmpiricalProfileEnv](../modeling-common/empirical_profile_env.py) là Gymnasium **diagnostic**, không phải simulator được xác nhận: 56-D = 35 current + 20 forecast + physical Pods; reactive/predictive chỉ khác forecast. Mỗi bước tối đa một service; match chính xác scenario, ready/desired/pending/terminating/physical vector, lifecycle, toàn action history và elapsed, rate trong tolerance được khai báo, donor khác evaluation trace. Donor là observation đồng bộ; delta RPS tính lại từ history mô phỏng. Nếu không đủ donor, raise ngoài reward/terminal; không fill thiếu hoặc dùng future factual evaluation. Structural simulator đếm physical Pods và startup theo bound quan sát, vẫn từ chối downscale vì chưa có drain. Reward dùng cohort client đầy đủ và trừ cả Pod chưa ready; completion-window selection chưa đủ cho training. Predictive chỉ gọi serving frozen nếu đủ 18 bin; profile thật không reset được. Fixture synthetic chỉ test phần mềm. `autonomous_training_eligible` luôn false; không có non-hold action thực được phê duyệt. V5/D2 là development diagnostics, không bị đổi thành validation; 6/95 lỗi v5 không là xác suất phổ quát.

Baseline HPA/heuristic dùng [comparison_baselines.py](../modeling-common/comparison_baselines.py); [controller_evaluation.py](./controller_evaluation.py) là **offline analysis**, chưa phải runner đánh giá controller live. Không tuyên bố đã đánh giá HPA hoặc PPO trên cluster.

### Profiling có điều kiện, chưa đăng ký hoặc chạy

Thiết kế nhỏ nhất đáng xem xét là một campaign dùng cấu trúc bốn arm của v5, mỗi block gồm HOLD_1, UP_1→2, HOLD_2, DOWN_2→1 cùng trace, workload, background vector và budget ≤17 physical Pods. Hai service frontend/currencyservice thay phiên; nút chung là `(frontend=1,currency=1)`, lá là `(2,1)` và `(1,2)`, tất cả service còn lại giữ 1. Hai vùng workload chọn trước từ D1: vùng ổn định và vùng gần SLO nếu thực sự quan sát được, không tự giả định một RPS sát SLO. Mỗi cặp service/vùng có một block development và một block validation với seed/trace độc lập: 8 block × 2.580s = **20.640s / 5 giờ 44 phút tối thiểu**, chưa gồm overhead, lỗi, kiểm định collector, ready timeout hay recovery bổ sung. Đây là ngân sách thiết kế ban đầu, không phải cỡ mẫu đủ chứng minh hiệu ứng.

| Điều kiện | Evidence hiện có | Đo còn thiếu / quyết định |
|---|---|---|
| Hai vùng workload, ba cấu hình chung | D1 có config kề, không có trace độc lập cùng scenario | Joint telemetry, cohort client, inventory UIDs và desired/ready/pending/terminating; quyết định support profile và budget. |
| Frontend 1↔2, matched hold | D1 upscale; v5 một downscale đã xem | Transient theo action epoch, retry/error/censoring, lifecycle và drain; quyết định mask và reward, không suy xác suất từ 6/95. |
| Currency 1↔2, matched hold | D1 upscale; D2 diagnostic không đủ trace identity | Cùng phép đo và độc lập; quyết định có hỗ trợ multi-service thay vì frontend-only. |
| Predictor 18×10s | Redis server-span và cạnh Redis thiếu trong D1/D2/v5 | Chứng minh measurement thực của các feature thiếu tương thích checkpoint, không bịa zero; nếu v5 tooling hiện hữu không thu được thì campaign lặp lại không đóng blocker này. |

Chỉ xem xét chạy sau khi chứng minh collector hiện có thu được các trường predictor và cohort/recovery hợp lệ, có thiết kế và safety approval riêng. Dừng/không mở rộng nếu có safety abort, thiếu inventory/trace, hoặc không thể quan sát feature bắt buộc. Chỉ xem xét training sau kết quả validation trace độc lập cho cả hai hướng, telemetry/reward đầy đủ và sai số/bất định đủ nhỏ theo ngưỡng được xác định trước; không lấy 8 block hay số test làm gate khoa học. Nếu telemetry đó không khả thi trong ngân sách luận văn, dừng mở rộng simulator và trình supervisor phương án RL CPU/resource-oriented: đổi reward sang CPU/requested Pod cost, giảm hoặc bỏ QoS/client-latency claim và đánh giá so sánh theo scope mới; không tự đổi mục tiêu.

### Bàn giao Kaggle profile v1 — lịch sử

Notebook duy nhất [train_ppo_kaggle.ipynb](../notebooks/rl/train_ppo_kaggle.ipynb), SHA-256 `1ae05fc432a09e66c287eb14da0443adf5be89ce5e70955ac728fab8d7f867c1`; input [thesis_empirical_profiles_v1.zip](./kaggle_packages/thesis_empirical_profiles_v1.zip), SHA-256 `df804bebec15b29fefed3ae976975a10de1f0be632eea5589f6675ddae94826f`. ZIP chứa 14 source/data/checkpoint paths và manifest SHA từng file; checkpoint và preprocessing gốc không bị thay. Upload ZIP vào dataset `thesis-kienle`, mở notebook `thesis` bằng notebook trên, attach dataset, chọn CPU và Run All; không sửa code/path. Python ≥3.10, chế độ mặc định chỉ cần standard library; môi trường inference còn cần NumPy, pandas, PyTorch và Gymnasium. Notebook tự tìm đúng ZIP trong `/kaggle/input`, xác minh toàn bộ, xuất đúng `/kaggle/working/thesis_profile_results_v1.zip`. Download ZIP này và import `profile_evidence.json`, `matched_predictions.json` cùng `input_package_manifest.json` để đối chiếu. `calibration` chỉ là phân tích mô tả, `validation` là mặc định; `ppo_training` và `evaluation` bị chặn, không train. Những phiên bản notebook cũ được giữ như raw cells và artifact v2 giữ nguyên.

Kiểm thử thực: 37 test môi trường/lifecycle/serving và 20 test baseline/harness/interface pass, cảnh báo pytest dependency; chạy thử toàn bộ cell notebook trên filesystem giả lập và xác nhận một ZIP, mode PPO bị chặn. Không fit hay train local; chưa chạy Kaggle, cluster hoặc TEST. Bước vận hành duy nhất trước profiling: xác nhận cách thu **thực** Redis node/edge predictor bằng tooling được phép; nếu không khả thi, đưa thay đổi scope CPU/resource cho supervisor, không thu thêm block không giải quyết blocker.

## Tài sản và hợp đồng chuẩn

| Thành phần | Nguồn và ý nghĩa |
|---|---|
| D0 | Dữ liệu lịch sử dự báo; không huấn luyện lại trong giai đoạn này. |
| D1 | [Expanded development panel](./fixed_step_expanded_dev_v1/) là nguồn cho dataset mới: 11 TRAIN, 8 VALIDATION lịch sử, 3 CONTROL. TRAIN mới là population fit; VALIDATION lịch sử đã tham gia phát triển, không phải kiểm định độc lập; CONTROL loại khỏi fit. TEST giữ sealed. |
| D2 | [Gói expanded v2](./kaggle_packages/thesis_kienle_expanded_dynamics_v2.zip), 252 cửa sổ development; cohort completion, trace identity chưa được xác minh. Chỉ dùng đối chiếu diagnostic. |
| v5 | [Archive r3](../dataset/continuous-intervention-v1/frontend-pilot-20261120-r3.zip), 114 file, bốn arm hoàn thành, mỗi arm 3.428 request bao gồm cả drain; SHA-256 `f536a5a6ef58ebe55b633e381e0a3d24270f4e95842f5be54958dbe538ac8951`. Một trace MMPP, thứ tự cố định; dữ liệu diagnostic đã xem, không phải independent validation. |
| Dataset chuẩn | [thesis_dynamics_development_v1](./thesis_dynamics_development_v1/) và [provenance](./thesis_dynamics_development_v1/provenance.json), tạo bởi [builder](./build_thesis_dynamics_dataset.py). Output hash trong provenance; D1 manifest sao chép chỉ mô tả nguồn, không phải hash panel sau chuẩn hóa. Không sửa input lịch sử. |
| Predictor | [Checkpoint GAT–GRU](../artifacts/gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt), SHA-256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`; node `[1,18,11,10]`, edge `[1,18,15,3]`, output `[1,6,11,2]`, +30s index 2, +60s index 5. [Serving readiness](./gatgru_serving_readiness_v1.json) chỉ xác minh inference/shadow; parity telemetry runtime còn thiếu. |
| Lifecycle/resource | [ControlOrientedSimulator](../modeling-common/control_oriented_simulator.py): graph 11 service/15 edge, desired/ready/lifecycle và resource ledger; không tự suy ra client QoS, CPU phản thực hoặc drain. |
| Quan sát và reward | [PPO interface](../modeling-common/ppo_training_interface.py), [observation](../modeling-common/twin_observation.py) và [reward](../modeling-common/twin_reward.py): vector 100 chiều = 35 current + 20 forecast + 45 graph; reward giữ latency, lỗi và resource riêng. Client latency không mặc nhiên đồng nhất với service-span p95 trong observation. |

D1 sử dụng state/action 10s và client performance 30s; v5 có 56 transition 30s, planned/action/first-observed-ready windows tách riêng. Panel D1 có cả cột p95 start cohort và completion cohort; v5 dùng start cohort; D2 dùng completion cohort. Phải chọn cột tường minh, không gộp target nếu chưa reconcile raw. Thời điểm action v5 được đổi sang clock loadgen với offset và uncertainty đo được; clock Prometheus chưa có bound xác minh. As-of state không được dùng outcome tương lai; action xảy ra *bên trong* cửa sổ phải giữ timestamp, không giả là biết từ đầu cửa sổ. Physical Pod-seconds chỉ tích phân trên khoảng inventory quan sát đủ dày, kèm coverage. Thiếu dữ liệu giữ là thiếu, không nội suy vô điều kiện.

Workload ngoại sinh là trace rate/session đã đăng ký, không phải CPU, độ trễ, in-flight hay client starts chịu ảnh hưởng policy. Không coi session arrival là HTTP operation start.

## Những gì đã thử

* D1 can thiệp lịch sử cung cấp sự kiện và outcome có ích nhưng thiếu physical inventory hoàn chỉnh và nhiều action đồng thời; dữ liệu VALIDATION lịch sử đã dùng khi phát triển.
* D2 so sánh MMPP hữu ích cho diagnostic, không có trace identity đủ xác minh hoặc hold-B độc lập cho downscale.
* Các candidate phase-based [run_001–run_007](./action_dynamics_candidate_v1/) và các thử nghiệm fixed-step/expanded không đóng được gate: sparse error không fit đáng tin; rollout theo phase phải dùng boundary quan sát thực, sai số và/hoặc bất định lớn; exact-state matched action support hạn chế. [Expanded results](./expanded_dynamics_results_v2_analysis_results11/analysis_report.json) báo factual one-step OOF, **không** cấp conditional/autonomous rollout hay PPO. OOF có population D1 TRAIN + historical VALIDATION, không thể trình bày như independent validation.
* [Replay diagnostic v2](./simulator_replay_diagnostic_v2/diagnostic_report.json): 8/11 execution lệch final state sau action/reset không hỗ trợ, có 7 quan sát vượt budget 17 Pod trong dữ liệu thực. Không sửa dữ liệu hoặc bỏ budget để làm replay có vẻ tốt.
* Pilot r2 đã fail online health sau khoảng 234/420s nhưng được restore; không biến run lỗi thành bằng chứng outcome hoàn chỉnh. Pilot v5 r3 hoàn tất và restore; các registration và run lỗi được giữ nguyên.
* Raw v5 `DOWN_2_TO_1`: trong 10s sau action request thực đã hiệu chỉnh clock, 6 lỗi/95 operation starts, so với planned-boundary 6/112. Năm ConnectionError, một HTTP 503; start cách action 0,333–0,942s, một lỗi kéo dài 67,259s. [Chi tiết](./thesis_dynamics_development_v1/v5_action_alignment.json). Không kết luận nguyên nhân Pod hay per-Pod drain từ các dấu thời gian này. Một trace và thứ tự cố định không chứng minh nhân quả, không cho thấy hành vi vùng sát SLO 500ms.

## Ma trận bằng chứng action

Số dưới đây là **event cô lập D1 TRAIN 1→2 / verified trace groups**, không phải quyền train; D1 dùng desired. D2 dùng ready, không được trộn không phân biệt.

| Service | D1 1→2 | Bằng chứng 2→1 bổ sung | Eligibility |
|---|---:|---|---|
| frontend | 4 / 4 | v5 một desired event; D2 hai ready event, trace chưa xác minh | Chưa |
| currencyservice | 4 / 4 | D2 hai ready event, trace chưa xác minh | Chưa |
| cartservice | 1 / 1 | Chỉ historical joint validation | Chưa |
| productcatalogservice | 1 / 1 | Chỉ historical joint validation | Chưa |
| recommendationservice | 1 / 1 | Chỉ historical joint validation; CONTROL không dùng fit | Chưa |

[Ma trận đầy đủ](./thesis_dynamics_development_v1/action_evidence.json) giữ các transition khác và phân biệt basis. D1 TRAIN không có isolated desired 2→1 cho năm service này. Một command hoặc một pilot không định danh counterfactual, lifecycle/drain và reward.

## Thiết kế Digital Twin tối thiểu và giới hạn

[Performance contract](../modeling-common/performance_dynamics.py) nối workload trace ngoại sinh, structural lifecycle/budget với backend [greybox_performance.py](../modeling-common/greybox_performance.py). Backend nạp artifact tham số, kiểm tra support và dự báo completion-cohort client p95, start-cohort error/SLO risk và CPU khi target có support. SLO không suy ra từ p95. Stratum action thưa chỉ cho phép diagnostic; hold là cửa sổ không có command, **không nhất thiết đã hết transient**. Pending trước cửa sổ và thời gian từ command log trong cửa sổ là feature, không phải per-Pod drain. Đây là conditional association Ridge, không phải causal effect.

[Dữ liệu 30s v2](./performance_development_v2/d1_aligned_30s_v2.jsonl), [manifest](./performance_development_v2/manifest.json): 1.540 cửa sổ D1, 770 TRAIN; 748 hàng TRAIN đủ feature ban đầu trên bốn trace group. Tập giữ scheduled rate trước boundary, desired/ready/pending, CPU, timestamps của command, completion/start p95, error và censoring. Từ raw TRAIN có hash xác minh đã phục hồi SLO 500ms: 770/770 start cohorts, 810.788 operation starts, 257.069 latency >500ms, không unfinished; completion cohort lưu riêng. Ngưỡng 500ms là ngưỡng phân tích của luận văn, không mặc nhận được đăng ký trong metadata D1. Physical inventory vẫn null; VALIDATION/CONTROL không được enrich bằng raw TRAIN.

Audit không fitting tại [action_audit.json](./performance_development_v2/action_audit.json): 726 cửa sổ hold, 22 cửa sổ chứa 22 command upscale; không có downscale TRAIN. Frontend và currency mỗi nhóm có 8 event, 4 execution, 4 trace, rank 8/19; cart, productcatalog và recommendation mỗi nhóm có 2 event, 1 execution, 1 trace, rank 2/19. Hold có 11 execution, 4 trace, rank 16/19. Cả p95, error, SLO và 5 target CPU đều có các số window/rank này; 7 error operation đều ở hold. Bậc tự do unregularized cho từng action là 0. Ridge effective df alpha=10 của frontend/currency khoảng 2,97/2,90, ba nhóm còn lại khoảng 1,62–1,64; đó là độ phức tạp smoother, **không phải số mẫu độc lập hay bằng chứng causal**.

D2 raw [cohorts](./performance_development_v2/d2_raw_cohorts.json) có completion count khớp panel 250/252 cửa sổ, error count 252/252; hai cửa sổ lệch một completion tại boundary, một request kết thúc khoảng 0,15ms trước boundary được xuất. Chưa xác minh nguyên nhân lệch; không gộp D2 vào D1. V5 vẫn development diagnostic: 6/95 start-cohort errors trong 10s sau action thực; không phải independent validation.

Feature support yêu cầu ready vector đã quan sát và từng feature trong min/max của action stratum. Đây chỉ là marginal support, không chứng minh joint support; backend từ chối scenario chưa quan sát. Với trace-held-out development, code cho phép riêng phép kiểm tra cross-scenario có nhãn `DEVELOPMENT_EXTRAPOLATION`; bốn trace TRAIN tương ứng bốn scenario, nên đây không phải validation nội-scenario độc lập. Ước lượng parameter covariance của Ridge và residual observation noise được xuất riêng, nhưng không điều chỉnh tương quan trong trace. Sai số và support thực chỉ biết sau khi chạy Kaggle.

Exposure huấn luyện lấy từ logged command epoch trong cửa sổ, không phải exact API acceptance, và chỉ được biết hồi cứu. Backend yêu cầu exposure và nguồn timing tường minh, không tự mặc định 1. Simulator chỉ áp action tại đầu bước; conditional rollout có action phải khai báo giả định boundary acceptance, không giả là timing thật. Feature model dùng lifecycle *trước* bước; simulator tính physical accounting nhưng state sau action chưa có measurement contract tương thích để đưa vào regression. Các cửa sổ action hồi cứu được score một bước; multi-step có action chưa thể xác nhận khi physical inventory/lifecycle D1 thiếu. Không gọi đó là full simulator validation. Backend development từ chối autonomous rollout. Test fixture không chứng minh fidelity.

## Hợp đồng PPO và baseline được chuẩn bị, chưa thực thi

* **Full five-service:** mục tiêu gốc, action đồng thời bị chặn bởi guard budget/support; thiếu response/coverage cho toàn bộ năm service.
* **Restricted multi-service:** hold hoặc đúng một service scale mỗi quyết định; kiểm state replica, workload, physical budget và drain theo evidence. Chỉ là interface, hiện chưa có non-hold action được phê duyệt.
* **Frontend-only:** dễ định danh hơn nhưng vẫn thiếu risk/drain và validation độc lập; một pilot không cho phép training. Không tự động thay thế mục tiêu multi-service.
* Reactive/predictive dùng cùng quan sát và constraint, khác phần forecast: reactive zero forecast; VecNormalize phải fit riêng trên TRAIN rồi đóng băng, không tồn tại artifact training đã được xác minh. HPA và predictive heuristic là baseline đề xuất theo cùng workload, budget, outcome và cost; chưa có kết quả so sánh.
* Gate yêu cầu measurement contract hợp lệ, sealed TEST chưa mở, counterfactual reward và independent action-response evidence, ít nhất một non-hold action có hỗ trợ toàn cục. Một state bị cooldown hoặc hết budget vẫn được phép hold; không được nới action mask. Backend development không được tự cấp quyền autonomous. Reward không được tính nếu error/p95 cần thiết chưa được định danh.
* Chưa đóng observation 100-D: backend chưa sinh service request rate, memory, service-span p95 và edge telemetry cho 11 service; vì vậy không thể tạo lịch sử đầu vào GAT–GRU hoặc observation predictive hợp lệ từ rollout. Chưa chọn một reduced observation thay mục tiêu gốc và chưa có PPO environment end-to-end.

## Audit telemetry và công việc độc lập với calibration v2

Checkpoint cần **18 bin 10 giây** liên tiếp, mỗi bin 11×10 node + 15×3 edge = 2.790 giá trị cho toàn history; timestamps serving là **cuối bin đã hoàn tất**, không phải timestamp đầu bucket trong CSV. Observation PPO gồm 35 current + 20 forecast + 45 edge; cần telemetry policy-dependent, không được thay bằng future factual data. Audit tái lập [observation_telemetry_development_audit.json](./observation_telemetry_development_audit.json) từ raw D1 TRAIN, D2 và v5 qua [audit_observation_telemetry.py](./audit_observation_telemetry.py); xác minh hash archive/member, không đọc TEST. D1 có 2.321 timestamp trên 11 execution; v5 341 timestamp/4 arm ở bước 5s:

| Trường cần thiết | Khôi phục từ raw development | Còn thiếu để rollout/serving |
|---|---|---|
| Node `cpu_cores`, `mem_mib`, `net_rx_kBps`, `net_tx_kBps`, `replicas` cho 11 service; current CPU/memory/ready cho 5 service | D1 25.531/25.531 và v5 3.751/3.751 service×timestamp có số hữu hạn cho từng cột; memory bytes chia 2^20, network bytes/s chia 1024, replicas là available. Đây là số ô CSV, không bảo đảm population/độ mới. | Backend v2 chỉ có candidate CPU cho 5 service, chưa fit; chưa sinh memory/network và CPU sáu service khác. Mapping CPU app-container sang container `server` của HPA chưa xác minh. Structural lifecycle sinh ready/pending/cooldown theo giả định, không xác nhận transient thực. |
| Node `rps_in`, `rps_in_delta`, `rps_per_replica`, `latency_p50_ms`, `latency_p95_ms`; current RPS/p95 | D1 có 19.992/25.531 service×timestamp có sampled server-span count/p50/p95; v5 2.103/3.751. Count chia độ dài bin; delta cần bin trước, per-replica cần ready tương ứng. D2 chứa 137.626 raw server spans trên sáu run, gồm 10.879 frontend; có thể tái tính các thống kê sampled theo bucket, chưa chứng minh clock/trace identity. | Redis không phát Envoy server span: 0 bucket D1/v5 và 0 span D2. Bucket trống không chứng minh request rate hoặc latency bằng 0; sampled p95 cần đủ sample. Client p95 của grey-box không thay thế service server-span p95. |
| Edge `call_rate`, `call_ratio`, `edge_latency_p95_ms` 15 cạnh; 45 chiều PPO | D1 26.335/34.815 và v5 2.126/5.115 edge×timestamp có p95 hữu hạn. Call rate từ count/bin; ratio cần sampled request count của service nguồn cùng bin và mẫu số >0. D2 có 6.015 edge rows p95. Collector đo **client span tới upstream**; mô tả observation đã được sửa, không phải server-span p95. | `cartservice→redis-cart` không có row D1/v5; các cạnh thưa khác không được tự biến thành zero. Raw v5 có server spans nhưng edge CSV 5s chỉ lưu quantile: không thể lấy p95 10s chính xác từ hai p95 5s. Chưa có backend counterfactual sinh edge. |
| Forecast 20 chiều +30s/+60s | Checkpoint/scaler hiện có; có thể suy luận nếu 18 history bins thực sự đầy đủ, đúng thứ tự, đơn vị và as-of. D1 training pipeline cũ từng zero-fill span/edge thiếu và forward-fill một số gauge; đó là quy ước preprocessing lịch sử, **không phải** bằng chứng quan sát thật. | Chưa có history phản thực cho 11 service/15 edge; sampling bridge 0,1/0,12527599 và clock runtime cần kiểm định parity, không coi hệ số là observed coverage từng bin. |
| PPO pending/cooldown, identity và budget | Inventory/lifecycle v5 và command log D1 có một phần thông tin; simulator đã giữ pending/cooldown. | Không khôi phục được cooldown controller không được ghi chỉ từ telemetry; D1 thiếu physical/terminating đầy đủ. Không suy ra per-Pod drain. |

Jaeger reports D1/v5 không ghi failed/truncated query trong audit này; điều đó không chứng minh sample adequacy. Không pool D2/v5 vào TRAIN hay coi chúng là independent validation. Không tạo history bằng cách đưa các quan sát tương lai đã ghi vào simulator.

### Baseline và harness đã chuẩn bị

* [comparison_baselines.py](../modeling-common/comparison_baselines.py) dùng chung sizing/guard hiện hữu cho reactive CPU hiện tại và predictive CPU +60s; hỗ trợ `full-five-service`, `restricted-multi-service` (hold hoặc một thay đổi, ưu tiên overload) và `frontend-only`, luôn read-only. Population CPU, throttle, cooldown, physical budget và drain vẫn fail-closed. Đây là heuristic, không phải HPA thật.
* Cùng module sinh HPA `autoscaling/v2` ContainerResource `server`, 70%, min 1/max 3 và down stabilization 300s. Native HPA **không** bảo đảm cap vật lý 17 Pod, one-service-per-step hay cùng cooldown; cần guard server-side và chứng minh hành vi trước khi gọi là scope/budget matched. Không apply spec.
* [controller_evaluation.py](./controller_evaluation.py) là harness **phân tích offline**, tái sử dụng kiểm trace/event/rate serialization, session conservation và parser start-cohort; kiểm identity, inventory ban đầu/restore, background, budget mẫu và clock bounds được cung cấp. Xuất period p95, error, timeout, censored/SLO bounds, từng window và 15 window đầu khi đủ, số session và operation riêng, matched differences; Pod-seconds và CPU request-core-seconds là ước lượng left-step có coverage/gap và clock, thiếu chứng cứ thì unavailable. Harness không điều phối cluster, không cung cấp online abort, không tự chứng minh controller/lock/workload-stop hay admission enforcement; chưa thể dùng làm live runner an toàn.
* Protocol HPA lịch sử mô tả reactive PPO dùng persistence ở forecast block, trong khi [ppo_training_interface.py](../modeling-common/ppo_training_interface.py) hiện zero block. Chưa có quyết định đã đăng ký để chọn một quy ước; không coi hai variant đó là tương đương và không train.
* Test mục tiêu: `python -m pytest -q tests\test_controller_evaluation.py tests\test_comparison_baselines.py tests\test_predictive_sizing.py tests\test_observation_telemetry_audit.py tests\test_continuous_request_analysis.py tests\test_gatgru_serving.py tests\test_gatgru_measurement_adapter.py tests\test_ppo_training_interface.py load-testing\test_twin_observation.py` — 50 passed, một warning plugin. Một kiểm tra bổ sung `tests\pre_kaggle\test_observation_contract.py` có 1 pass/1 fail: assertion tìm inline code training cũ không có trong notebook PPO hiện đã thay đổi lớn; đây là mismatch tồn tại trước lượt này, chưa sửa notebook hay đổi test để che blocker. Không suy ra PPO end-to-end từ các test pass.

Calibration v2 đã đóng băng: source [calibrate_greybox_v2.py](./calibrate_greybox_v2.py) `939f3b0daef466551eb52a77dcbc6cfcd7c662f9872312dc707880b1a33147d0`; [calibrate_greybox_kaggle.py](./calibrate_greybox_kaggle.py) `fd49a957e933146b94a0588c6b2f55f12eede8c699a095cb773e58d0396b0d41`; [greybox_performance.py](../modeling-common/greybox_performance.py) `7d143cc51656cf28b3ada3ceaa9d4bf0fffe4e76e7a58878fc3eeb23617e10be`. Notebook và ZIP giữ SHA bên dưới. Chưa sửa nguồn calibration, chưa fitting hoặc mở TEST.

**Phụ thuộc kết quả Kaggle:** residual/coverage và uncertainty theo action/trace, vùng support và quyết định liệu backend có cung cấp CPU/p95/error đủ tin cậy; chưa thể xác nhận action policy, reward phản thực hoặc PPO. Các khối memory/network/span/edge và guard HPA vẫn là blocker riêng, không được giả là tự khép lại nhờ calibration.

## Calibration Kaggle thực tế

Workflow grey-box v2 lịch sử gồm [notebook](../notebooks/dynamics/greybox_calibration_v2.ipynb) và [gói input](./kaggle_packages/thesis_greybox_development_v2.zip); không còn là workflow hiện hành. Các version cũ được giữ lại.

SHA-256 notebook: `b6e662bd37c7f3010b19e70674586e0f0a4ce445e72af984afb53d4d7f076d87`; ZIP: `97ad31c8509fd6ed498e859624fa6357c9254ef9fe6b3b3eb0d8b82f7962b8f6`. `greybox_package_manifest_v2.json` trong ZIP ánh xạ path repository và SHA-256 từng source/data. Checkpoint GAT–GRU gốc SHA-256 `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c`, không retrain.

Output gồm `greybox_parameters.json`, `shared_candidate.json`, `heldout_predictions.jsonl`, `conditional_action_windows.jsonl`, `metrics.json`, `result_manifest.json`. Trên cùng hàng có prediction, so sánh p95 của persistence, pooled Ridge **không dùng exposure**, shared-upscale Ridge ít tham số và stratified Ridge; báo MAE trace-weighted/execution-weighted, residual, interval coverage, extrapolation riêng và sparse diagnostic. SLO/error và CPU có residual, grouped MAE, interval coverage riêng nếu target được dự báo, so với tỷ lệ raw chưa smoothing; bốn baseline chỉ so sánh p95. Shared candidate giả định một response exposure chung giữa service; giả định này chưa được xác minh. Uncertainty Ridge giả định windows độc lập, nên không đại diện đầy đủ uncertainty theo trace hoặc action hiếm. Không có dự báo nào là independent validation hay tự cấp quyền PPO.

Để import sau khi tải artifact về Windows, dùng đường dẫn thực của file tải xuống và thư mục mới:

```powershell
Expand-Archive -LiteralPath 'C:\PATH\greybox_calibration_v2_results.zip' -DestinationPath 'research\greybox_results_kaggle_v2'
python -c "import sys,json,hashlib,pathlib; p=pathlib.Path(r'research\greybox_results_kaggle_v2'); m=json.loads((p/'result_manifest.json').read_text(encoding='utf-8')); assert all(hashlib.sha256((p/n).read_bytes()).hexdigest()==h for n,h in m['files_sha256'].items()); sys.path.insert(0,r'modeling-common'); from greybox_performance import GreyboxPerformance; model=GreyboxPerformance.load(p/'greybox_parameters.json'); print(model.artifact['schema'],len(model.artifact['strata']))"
```

Sau import, kiểm tra coverage, residual theo trace/scenario/action, rank và uncertainty trước khi thiết kế validation; không dùng artifact này để train PPO. Chưa chạy notebook trên Kaggle, nên chưa có model đã fit hoặc kết quả accuracy.

Kiểm thử phần mềm local, không fitting: `python -m pytest -q tests\test_greybox_performance.py tests\test_thesis_dynamics_closure.py tests\test_ppo_training_interface.py tests\test_control_oriented_simulator.py tests\pre_kaggle\test_reward_mechanics.py tests\test_gatgru_serving.py` — 54 passed, một warning tương thích plugin anyio/pytest. Notebook được validate/compile, cell verify được chạy với ZIP và input đã giải nén; payload bị sửa bị từ chối theo hash. Chưa thực thi cell calibration và chưa có kết quả Kaggle.

### Workflow matched-pair cũ

Workflow [paired contrasts](./paired_trace_calibration.py) trước đây chỉ là descriptive, không phải sequential performance model. Source đã cho phép cùng hai execution ở các horizon khác nhau, nhưng [package cũ](./kaggle_packages/thesis_paired_trace_calibration_v1.zip) là artifact lịch sử, không chứa sửa đổi đó. Gate cũ tối thiểu hai calibration trace và một validation trace chỉ là lựa chọn phần mềm, không bảo đảm statistical power; chưa có adapter kiểm artifact pairs. Không dùng workflow cũ làm bước tiếp theo.

## Ma trận validation có mục tiêu

| Context | Evidence hiện có | Thiếu và quyết định | Thiết kế dự kiến, chưa đăng ký |
|---|---|---|---|
| frontend/currency upscale, workload D1 | D1 TRAIN 4 trace group nhưng mỗi group một scenario; observational action, thiếu physical đầy đủ | Residual/action response ngoài trace, lifecycle/CPU; có thể dùng action nào trong restricted multi-service | Trace block mới, hold và up matched, giữ nguyên measurement contract; chỉ chọn context sau khi xem coverage/residual Kaggle. |
| frontend downscale MMPP | D2 diagnostic; v5 một trace 6/95 lỗi sau action | Risk lỗi và latency so với HOLD_2, drain chưa định danh; quyết định có cho downscale | Block trace mới có HOLD_2 và DOWN, với cả hướng up nếu khả thi; không suy ra per-Pod drain. |
| workload quanh SLO 500ms | v5 MMPP 0,5 dưới SLO; D1 có workload latency cao | Response và lợi ích dự báo quanh ranh giới; quyết định reward/policy robustness | Chọn vùng từ residual và profile thực, có hold matched, không mặc định mức multiplier. |
| các service khác | mỗi action upscale chỉ 2 cửa sổ D1 TRAIN | Không chắc coverage/action response; quyết định giữ restricted multi-service hay thu hẹp phạm vi | Chỉ đo service ảnh hưởng quyết định sau khi xem residual, không mở campaign rộng mặc định. |

Một campaign prospective theo trace block độc lập và cả hai hướng có thể hữu ích hơn một repeat downscale, nhưng tổng số block và thứ tự phải dựa trên precision/decision margin, safety và residual Kaggle, không dựa trên gate số lượng cũ. Runner v5 four-arm tốn ít nhất 28 phút workload mỗi block cộng readiness/drain/recovery; dừng theo safety guard và tiêu chí uncertainty/decision được prespecify. Chưa đăng ký hay thực hiện campaign.

**Bước vận hành duy nhất: chạy calibration grey-box trên Kaggle.** Không tiến hành repeat live được đề xuất trước đó cho đến khi có residual và coverage thực.
