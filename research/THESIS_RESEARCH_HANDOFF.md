# Bàn giao nghiên cứu luận văn: GAT–GRU, Digital Twin và PPO autoscaling

**Ngày audit:** 2026-11-14  
**Phạm vi:** audit tĩnh toàn bộ repository; không huấn luyện, không truy cập cluster, không thu dữ liệu, không mở raw TEST niêm phong và không thay đổi tiêu chuẩn gate.  
**Mốc mã nguồn:** nhánh `feat/intervention-data-collection`, HEAD `7438c825e4ffb7943da06a7d733f1fb3436fb1da`; notebook chính trong worktree tự nhận là **v11.9**. `notebooks/rl/train_ppo_v11_9_1_P2B_STRUCTURAL_FIX.ipynb` là bản sửa riêng, chưa được hợp nhất vào notebook chính.

## Quy ước mức độ bằng chứng

- **VERIFIED**: quan sát trực tiếp trong source/artifact hiện có ở worktree này. Đây không đồng nghĩa đã xác minh trên cluster đang chạy.
- **HISTORICAL**: có tài liệu, Git history hoặc biên bản kết quả trước đó, nhưng artifact thực thi tương ứng không còn hoặc không được tái chạy trong audit này.
- **INFERRED**: kết luận logic từ nhiều bằng chứng VERIFIED; cần thử nghiệm riêng nếu muốn nâng thành phát biểu thực nghiệm.
- **UNKNOWN**: repository chưa đủ bằng chứng để kết luận.

Một phân biệt xuyên suốt báo cáo là **cấu hình khai báo** khác **trạng thái runtime**. Terraform, shell setup, notebook và manifest cho biết hệ thống được thiết kế ra sao; chúng không chứng minh cluster, DNS, routing, sampling, phiên bản hay tài nguyên tại thời điểm hiện tại vẫn đúng.

## A. Tổng quan hệ thống và trạng thái bàn giao

**VERIFIED.** Mục tiêu nghiên cứu là autoscaling chủ động cho Online Boutique bằng ba khối: (1) GAT–GRU dự báo `rps_in` và `cpu_cores` trong 60 giây; (2) Digital Twin mô phỏng vòng đời replica, truyền tải trên đồ thị, tài nguyên/queue và telemetry nhiễu; (3) PPO chọn thay đổi replica cho năm service được điều khiển. Nhịp telemetry là 10 giây, lịch sử 18 bước tức 180 giây, quyết định mỗi ba tick tức 30 giây, horizon dự báo sáu bước tức 60 giây. README cũng xác định forecast chỉ là tín hiệu vào cho RL và closed-loop phải được đánh giá riêng (`README.md:228`, `README.md:250-254`).

Năm service điều khiển là `frontend`, `cartservice`, `currencyservice`, `productcatalogservice`, `recommendationservice`; mỗi chiều hành động nhận 0/1/2 tương ứng giảm/giữ/tăng một replica, nên không gian biểu diễn hiện tại có \(3^5=243\) vector. Giới hạn từng service là 1–3 replica, ngân sách ứng dụng dự kiến 17 pod, cooldown 60 giây và SLO 300 ms (notebook chính, cell 10 và 43). Mười một node service, 15 cạnh, 10 node features, ba edge features và hai target tạo thành contract dự báo; scaler chỉ fit trên timestep TRAIN (`modeling-common/forecast_data.py:60`, `modeling-common/forecast_data.py:658-684`).

**VERIFIED.** Trạng thái khoa học hiện tại là **chưa được phép train PPO chính thức**. Artifact gate mới nhất trong `results (8).zip` đạt 14/17; ba gate thất bại là `conditional_rollout_skill`, `conditional_rollout_slo_calibration` và `randomized_intervention_evidence`. Notebook khóa `TWIN_APPROVED=False`, `PPO_TRAINING_EXECUTED=False`, yêu cầu chế độ audit và từ chối overnight training nếu chưa có chủ sở hữu phê duyệt (notebook chính, cell 10, 64–69). Không có checkpoint PPO được bàn giao.

**Kết luận bàn giao:** GAT–GRU có artifact dự báo tương thích inference; Digital Twin là prototype nghiên cứu có nhiều kiểm tra cấu trúc và calibration nhưng chưa đạt fidelity/causal evidence cần thiết; PPO mới ở mức thiết kế và mã huấn luyện bị khóa. Không được mô tả trạng thái này là “hệ thống autoscaler đã hoàn thành” hay “đã an toàn để triển khai K3s”.

## B. Lịch sử phát triển có thể tái dựng

**VERIFIED/HISTORICAL.** Git cho phép tái dựng các mốc có ý nghĩa, nhưng nhiều commit kiểu checkpoint/agent session làm lịch sử không hoàn toàn tuyến tính. Chuỗi chính đáng tin cậy là:

1. `0c70a71`/`f53b7c2`: đưa GAT–GRU và nhánh huấn luyện vào repository.
2. `efbe5dc`: thêm pipeline thu intervention theo fixed sampling.
3. `653cbed`: thêm pipeline calibration Digital Twin.
4. `5f23738`, `f595e86`, `a68e511`, `f7bbf60`: profiling v6, tách analyzer, sửa semantics transport và bảo toàn run v6.
5. `e4eaa2b`, `d8accdd`, `aaec095`, `16c7251`, `152043c`: đưa `twin_env`/PPO, cấu hình notebook, pre-PPO gate và lớp `MicroserviceDigitalTwin` vào quá trình phát triển.
6. HEAD `7438c82`: mốc nền hiện tại. Worktree sau HEAD còn sửa lớn notebook chính; do đó hash HEAD không tự nó định danh đầy đủ nội dung v11.9 đang audit.

**VERIFIED.** Dữ liệu và notebook tiến hóa qua ba tầng. D0 là bộ raw cũ phục vụ forecast. D1 là campaign calibration v6.2 với split được đăng ký trước. D2 là pilot can thiệp phát triển, dùng để hiểu startup/action nhưng không phải holdout độc lập. Notebook v11.9 sau đó thêm gate credibility, action audit, ON/OFF repair và hard lock PPO. Bản v11.9.1/P2B cố sửa initial READY và ngân sách ứng dụng, nhưng vẫn nằm ngoài main notebook.

**HISTORICAL.** Tài liệu P2B ghi kết quả dự kiến/đã từng quan sát “UNIT 5/5, TRAIN 11/11, timing review 0” (`research/p2b/P2B_LOCAL_NEXT_STEPS.md:23-28`). Tuy nhiên artifact `outputs/p2b_local_review/structural_review.json` không tồn tại trong worktree tại thời điểm audit và test không được chạy lại. Vì vậy không được nâng con số này thành VERIFIED hiện tại.

## C. Dữ liệu và cấu hình hạ tầng/cluster

### C.1. D0: dữ liệu forecast kế thừa

**VERIFIED.** `dataset/splits.json` chứa 32 run, bốn workload NHPP/MMPP/ON-OFF/Pareto, mỗi workload tám run với sáu TRAIN, một VAL và một TEST; tổng cộng 24/4/4. Pipeline căn mỗi run về lưới 10 giây, bỏ warmup, tạo cửa sổ theo split và fit clip/transform/z-score chỉ trên TRAIN (`modeling-common/forecast_data.py:327`, `modeling-common/forecast_data.py:594-604`, `modeling-common/forecast_data.py:618-684`). D0 TEST đã được truy cập khi đánh giá GAT–GRU; manifest ghi `test_accessed: true` (`artifacts/gatgru/v05_selected_features_final/manifest.json:127`). Điều này không vi phạm niêm phong D1, nhưng phải ghi đúng khi báo cáo tính độc lập của đánh giá forecast.

### C.2. D1: campaign calibration v6.2

**VERIFIED.** Protocol đăng ký 30 execution: 11 TRAIN, 8 VALIDATION, 8 TEST niêm phong và 3 drift-control; mọi replacement giữ nguyên split (`docs/protocol_v6_2.md:99-103`). Scenario count theo manifest là MMPP 9, NHPP 7, ON/OFF 7, Pareto 7; trong 30 execution có 27 study và ba control. Seed được tái sử dụng theo split/scenario (TRAIN 7600, VAL 7601, TEST 7602), nên hàng nghìn cửa sổ trong một run không phải hàng nghìn mẫu độc lập. Audit này chỉ dùng metadata/summary và không mở D1 raw TEST.

**HISTORICAL.** Biên bản trước ghi campaign đúng có canary `294e916740b8975d3498`, 30 run analyzed, không có conservation/analyzer failure; nhưng chỉ 15/30 observation contract đạt và chỉ 2/8 run nhận dạng TRAIN cho estimate capacity. Do đó “analyzer hoàn tất” không phải bằng chứng “scientifically ready for PPO”. Protocol cũng liệt kê canary và thứ tự 30 execution (`docs/protocol_v6_2.md:140-169`).

### C.3. D2: pilot can thiệp

**VERIFIED.** D2 gồm sáu pilot development MMPP đơn seed: ba cho frontend và ba cho currencyservice, theo thứ tự AAA/ABA/BAB. Có 12 action event, chỉ hai service và một workload. P2 quyết định: READY as-of được hỗ trợ 99,5259%, nhưng randomized holdout evidence bằng 0; D1 không có single-replica downscale hoặc joint-action exposure, D2 chỉ là development, capacity q99 chỉ là observed throughput support và READY bị interval-censored (`research/p2/p2_train_only_review/p2_research_decision.json:8-18`). Vì vậy D2 hữu ích để đặt prior startup/cooldown và lộ ra sai số semantics, không đủ chứng minh causal effect cho năm service.

### C.4. Tổng hợp cấu hình cluster

**VERIFIED AS DECLARED.** Repository mô tả một lab OpenStack gồm năm VM trong private network `10.42.0.0/24`: ba node K3s và hai máy đứng ngoài cluster. Topology khai báo là:

| Node | Vai trò | Cấu hình khai báo |
|---|---|---|
| `node-app` | K3s control-plane non-HA | 2 vCPU, boot 20 GB |
| `node-app-worker-1` | application worker | 4 vCPU/8 GB, boot 40 GB |
| `node-app-worker-2` | application worker | 4 vCPU/8 GB, boot 40 GB |
| `node-observability` | Prometheus/Grafana/Jaeger ngoài cluster | 4 vCPU, boot 50 GB |
| `node-loadgen` | Locust/collector ngoài cluster | 1 vCPU, boot 30 GB |

Tổng khai báo là 15 vCPU và 180 GB boot volume. Pod CIDR là `10.244.0.0/16`, Service CIDR `10.96.0.0/16`, Flannel VXLAN; K3s `v1.34.9+k3s1`, Istio `1.31.0` profile minimal. Prometheus `v2.54.1` scrape cAdvisor/KSM mỗi 10 giây; Jaeger `1.60.0` nhận Zipkin span từ Envoy với sampling cấu hình 10%. Các con số và vai trò được tổng hợp từ `README.md:68-123`; tài liệu cấu hình chi tiết nhấn mạnh observability/loadgen ngoài cluster và tổng tài nguyên (`docs/cluster_configuration.md:24-43`, `docs/cluster_configuration.md:73-96`, `docs/cluster_configuration.md:133-147`).

Control-plane mang label `node-role=control-plane` và taint `dedicated=control-plane:NoSchedule`; worker mang `node-role=app-worker`. Online Boutique dùng preferred anti-affinity trên hai worker; `redis-cart` cố định một replica và không thuộc comparison/controller. Load generator upstream bị gỡ để tránh nhiễu và Locust chạy ngoài cluster. Nếu triển khai controller, thiết kế đề xuất namespace riêng không inject sidecar, đặt controller trên control-plane, và không để HPA cùng ghi replica (`README.md:366-381`).

**UNKNOWN.** Audit không truy cập cloud/K3s nên chưa xác minh VM còn tồn tại, RAM flavor thực tế, IP, K3s/Istio đang chạy, Prometheus target, Jaeger sampling/capture, ServiceLB, sidecar injection, clock sync hay resource pressure. Artifact D1 từng ghi control-plane khoảng 2 GB RAM và mỗi worker khoảng 4 GB tại thời điểm thu, mâu thuẫn với bảng README 8 GB/worker; đây là dấu hiệu phải ưu tiên artifact runtime theo từng campaign, không hòa trộn với cấu hình mong muốn. Timestamp ghép bằng Unix time còn duration/lag dùng monotonic clock; missing không được đổi thành zero (`docs/data_pipeline_spec.md:26-27`).

## D. GAT–GRU: kiến trúc, dữ liệu vào và vai trò thực tế

**VERIFIED.** Tên gọi chính xác của implementation hiện tại là **edge-aware GAT–GRU**, không phải GAT chuẩn chỉ dùng topology. `EdgeGATLayer` chiếu edge feature qua `lin_edge` và cộng trực tiếp vào attention score (`modeling-common/forecast_torch.py:78-105`). Sau hai lớp graph attention, embedding theo service đi qua GRU và linear head (`modeling-common/forecast_torch.py:112-184`). Contract final có window 18, GAT hidden 32, GRU hidden 128, năm seed 0–4, 10 node features, ba edge features, horizon 6 (`artifacts/gatgru/v05_selected_features_final/manifest.json:7-36`, cùng file `:118`). Nếu luận văn gọi đây là “standard GAT” thì phải sửa; notebook cell 44 cũng có runtime audit để phát hiện mâu thuẫn này.

Input có dạng \([B,W,N,F]\) cho node và \([B,W,M,F_e]\) cho cạnh. Đồ thị có 11 service, 15 cạnh; source tạo cả hai hướng cùng cờ direction và self-loop. Hai output trên từng service/horizon là `rps_in` và `cpu_cores`. Summary TEST D0 báo trung bình CPU MAE khoảng 0,01272 core, RMSE 0,03628; RPS MAE khoảng 0,98776 và RMSE 2,97420. Các giá trị này đánh giá forecast trên D0, không đánh giá Digital Twin hoặc chính sách autoscaling.

**VERIFIED.** Handoff manifest xác nhận cả năm checkpoint strict-load và allclose (`artifacts/gatgru/v05_selected_features_final/handoff_manifest.json:59-60`); inference được đánh dấu compatible, dù hash `forecast_torch.py` hiện tại khác source lúc train và không thể tái lập training nguyên trạng (`handoff_manifest.json:117-123`). `deployment_checkpoint` vẫn là `null` (`handoff_manifest.json:6`); notebook có xu hướng chọn seed 4 nhưng repository chưa có quyết định deployment seed/ensemble chính thức.

**VERIFIED.** Trong Digital Twin, GAT–GRU chỉ tạo forecast để xây observation cho PPO. Nó không điều khiển phương trình chuyển trạng thái. Workload thiết kế đi qua `GraphLoadModel`, lifecycle và infrastructure/surrogate; `_forecast()` chỉ được gọi khi đủ 18 tick lịch sử rồi ghép horizon 2 và 5 vào vector state (notebook cell 43). Đây là ranh giới quan trọng: lỗi rollout Twin không thể quy hoàn toàn cho forecast, và forecast tốt không chứng minh transition model tốt.

## E. Digital Twin — audit theo từng lớp

### E.1. Episode/workload source

**VERIFIED.** `episode_rates` gom `expected_rps` về tick 10 giây và episode chứa scenario, key và chuỗi rate. Đây là workload thiết kế, không phải policy-observable traffic tại runtime. Dùng nó làm exogenous driver trong simulator là hợp lý cho replay có kiểm soát, nhưng không được đưa hidden generator state hoặc tương lai quan sát vào policy.

### E.2. `ReplicaLifecycle`

**VERIFIED.** Bản main v11.9 reset cả 11 service về desired=ready=1; action phải có đúng năm phần tử thuộc {0,1,2}; target clip 1–3; cooldown chặn thay đổi trong sáu tick. Scale-up tạo pending và lấy startup delay từ interval pilot khi có bằng chứng 1→2 cho frontend/currency, nếu không fallback khoảng 90 giây. `advance()` giảm pending/cooldown mỗi 10 giây.

Hai lỗi cấu trúc còn trong main: ngân sách dùng tổng desired của cả 11 service, nên tính cả `redis-cart` vào giới hạn 17 application pods; và scale-down đặt READY về target tức thời, xóa pending, không mô hình hóa draining. Action được xử lý tuần tự theo danh sách service, vì vậy joint +/− tại ngưỡng ngân sách có thể phụ thuộc thứ tự: lệnh tăng bị từ chối trước khi lệnh giảm phía sau giải phóng chỗ. Tài liệu P2 xác nhận READY giảm không đồng nghĩa in-flight request đã drain (`research/p2/P2_DEN_CUOI_CUNG_HUONG_DAN_THUC_HIEN.md:51-59`).

**VERIFIED, NOT MERGED.** Bản v11.9.1/P2B định nghĩa 10 application indices loại `redis-cart`, đọc mode READY trong 90 giây đầu TRAIN trước action scheduled ở 300 giây, validate initial state và truyền nó vào reset. Static harness kiểm shape/level/budget và loại redis (`research/p2b/p2b_local_structural_tests.py:121-149`). Nó chưa sửa order sensitivity hay drain; không được xem là main cho tới khi hợp nhất và kiểm tra artifact.

### E.3. `GraphLoadModel`

**VERIFIED.** Lớp này dùng DAG tĩnh và fanout theo scenario fit từ TRAIN; nếu scenario quá thưa thì fallback global TRAIN. Tải bắt đầu từ frontend và lan theo thứ tự topo bằng `rps[j] += rps[i] * fanout[i,j]`. Đây là model truyền tải riêng, không phải GAT. Gate `graph_fanout_support`, `workload_support_identified`, `cluster_interaction_support` và `graph_load_accuracy` đều PASS, nhưng normalized MAE ≤0,50 chỉ chứng minh accuracy trong contract hiện tại, không chứng minh response dưới mọi joint action.

### E.4. `InfrastructureDynamics`

**VERIFIED.** `mu` là q99 throughput quan sát, không phải physical capacity. Capacity tick được tính `mu × max(ready,1)`; demand gồm current RPS cộng backlog/10; completed là min(demand, capacity); backlog kế tiếp bảo toàn work. CPU dựa trên idle-per-replica và completed throughput; error tăng theo overflow; memory đổi byte sang MiB. OOD so với TRAIN q99/support và tổng replica.

Một bất nhất cần công khai: latency feature `rho`/`overflow` dùng offered RPS hiện tại, không dùng demand gồm backlog; queue pressure chỉ là diagnostic khác. Vì backlog không nằm trong observation PPO, hai trạng thái có cùng observed features nhưng backlog khác nhau có thể cho tương lai khác nhau. **INFERRED:** MDP 101 chiều hiện tại có nguy cơ không Markov, đặc biệt sau burst ON/OFF và saturation.

### E.5. `SurrogateObservationModel`

**VERIFIED.** Feature latency gồm `log1p(rps)`, ready/3, rho, overflow và ready-total/17. MDN tạo phân phối latency theo service, còn observed span count lấy binomial từ population `rps×10` với sampling 0,10; không tự tạo span khi count bằng zero. P50 lấy từ sample. P95 dùng window model theo scenario khi nằm trong TRAIN support, nếu không dùng MDN sample. Window model chỉ dùng lịch sử/EMA rate mô phỏng, downstream pressure và READY năm service; không dùng nhãn validation tương lai.

ON/OFF repair v11.9 thử `hgb_log` và `extratrees_log`, nhưng cả hai không đủ điều kiện activate: ExtraTrees cải thiện MAE rất nhỏ nhưng SLO error khoảng 0,20; HGB còn kém baseline. Chỉ có hai development run và một inner run (210 cửa sổ), nên candidate vẫn inactive (notebook cell 60). Đây là quyết định đúng về kiểm soát overfit; không được bật model chỉ vì một metric tốt hơn nhẹ.

### E.6. `DigitalTwin` và `DigitalTwinEnv`

**VERIFIED.** Pipeline mỗi tick là lifecycle → graph → infrastructure → surrogate. LOF được fit trên 18 tick warmup mô phỏng đầu episode, rồi dùng `score_samples` làm phạt epistemic. Vì reference cũng là dữ liệu do cùng Twin sinh ra, LOF chủ yếu đo lệch khỏi warmup của episode, chưa phải uncertainty model độc lập với simulator.

Observation contract v2 có 100 chiều: 35 current fields (7×5 service), 20 forecast fields (hai horizon × hai target × năm service), và 45 edge fields (15×3). Reward EMA đã bị loại khỏi observation vì reward dùng các tín hiệu mô phỏng/LOF chưa có online equivalent đã xác minh. Action là `MultiDiscrete([3]*5)`. Mỗi step quyết định rồi chạy ba tick; reward phạt SLO vượt ngưỡng bình phương, error, pod, scale, reversal, blocked, saturation và LOF/OOD; episode kết thúc khi trace hết, không truncation (notebook cell 43).

**INFERRED.** Pending/cooldown có trong state làm policy dễ triển khai hơn, nhưng deployment contract lấy chúng từ đâu sau restart chưa được chứng minh. Initial READY=1, budget sai phạm vi, joint-action order sensitivity, missing drain, backlog ẩn và LOF nội sinh là các lý do đủ mạnh để chưa coi environment là digital replica của K3s.

## F. Mười bảy gate và kết quả mới nhất

**VERIFIED.** Bảng dưới giữ nguyên tên/tiêu chuẩn notebook; audit không hạ gate:

| # | Gate | Kết quả | Ý nghĩa ngắn |
|---:|---|---|---|
| 1 | `replica_support` | PASS | TRAIN+VAL có mức replica 1–3 cho controlled services |
| 2 | `startup_support` | PASS | Có interval startup cho năm service theo contract |
| 3 | `capacity_onset_observed` | PASS | Có onset saturation theo định nghĩa analyzer |
| 4 | `capacity_support_train` | PASS | Violation TRAIN ≤2%, estimate hữu hạn/dương |
| 5 | `graph_fanout_support` | PASS | Fanout TRAIN dương trên cạnh non-redis |
| 6 | `workload_support_identified` | PASS | q99 workload lớn hơn q01 |
| 7 | `cluster_interaction_support` | PASS | Replica cluster q99 đủ vượt baseline |
| 8 | `graph_load_accuracy` | PASS | Normalized MAE ≤0,50 |
| 9 | `finite_nll` | PASS | MDN NLL hữu hạn |
| 10 | `interval_coverage` | PASS | Coverage interval 90% nằm 0,70–0,99 |
| 11 | `latency_skill` | PASS | Latency model tổng thể cải thiện baseline |
| 12 | `frontend_slo_calibration` | PASS | SLO error frontend tổng thể ≤0,10 |
| 13 | `conditional_rollout_skill` | **FAIL** | Mọi scenario phải improvement >0; ON/OFF âm |
| 14 | `conditional_rollout_slo_calibration` | **FAIL** | Mọi scenario phải SLO error ≤0,15; NHPP/ON-OFF vượt |
| 15 | `autonomous_finite` | PASS | Autonomous rollout hữu hạn |
| 16 | `replica_action_sensitivity` | PASS | Backend fingerprint/action-response không phẳng |
| 17 | `randomized_intervention_evidence` | **FAIL** | Không có independent randomized evidence đủ contract |

Conditional result cho MMPP: n=410, MAE 63,00 so baseline 352,42, improvement 0,821 và SLO error 0,0726. NHPP: n=417, MAE 198,19, improvement 0,464 nhưng SLO error 0,1604. ON/OFF: n=420, MAE 248,26 so baseline 241,78, improvement −0,0268 và SLO error 0,3786. Pareto: n=420, MAE 330,70, improvement 0,318 và SLO error 0,0595. Như vậy lỗi không phải chỉ “thiếu một checkbox”: Twin thực sự kém baseline ở ON/OFF và miscalibrated tail ở ON/OFF/NHPP.

Gate 17 yêu cầu bằng chứng AB/BA đủ cho từng service×workload stratum, tối thiểu bốn pair/stratum, ba execution độc lập và ít nhất hai workload cho mỗi service. Với năm service và hai workload tối thiểu, quy mô lý thuyết là 40 pair trên 10 strata. D2 chỉ có MMPP cho frontend/currency và không phải holdout độc lập, nên không thể suy diễn thành đủ gate.

**Phê bình gate.** Bộ 17 gate hữu ích vì ngăn “metric trung bình đẹp” che lỗi scenario và causal support. Tuy nhiên nó vẫn thô ở ba điểm: PASS action sensitivity không chứng minh đúng joint-action semantics; autonomous finite chỉ chứng minh số không NaN/Inf, không chứng minh fidelity; và nhiều gate dùng lại VALIDATION qua nhiều phiên bản, tạo adaptive bias. P2 đã yêu cầu nếu candidate qua grouped TRAIN OOF thì chỉ đánh giá VAL một lần, đồng thời thừa nhận VAL cũ đã trở thành development validation (`research/p2/P2_DEN_CUOI_CUNG_HUONG_DAN_THUC_HIEN.md:66-88`). Vì vậy 17/17, nếu đạt trong tương lai, vẫn cần kèm provenance/version freeze và không tự động tương đương production safety.

## G. PPO: MDP, mã huấn luyện và trạng thái thực tế

**VERIFIED.** MDP hiện tại:

- **State:** vector v2 100 chiều mô tả current five-service state, GAT–GRU forecast và edge telemetry; reward filter bị loại. Backlog latent không được quan sát.
- **Action:** 243 vector `MultiDiscrete([3]*5)`, trong khi TRAIN intervention support nhỏ hơn rất nhiều. Wrapper mask chỉ cho action có exposure TRAIN; mask không biến observational exposure thành causal validation.
- **Transition:** hoàn toàn do Digital Twin ở mục E; forecast không lái transition.
- **Reward:** âm của tổng cost qua ba tick, gồm SLA, error, pod, scale/reversal/blocked, saturation và LOF uncertainty. Trọng số chính: SLA 5, error 2, pod 0,02, scale 0,10, reversal 0,25, blocked 0,05.
- **Termination:** hết workload trace; `truncated=False`.

Mã dùng Stable-Baselines3 PPO `MlpPolicy`, `DummyVecEnv` và `VecNormalize`; `n_steps=2048`, batch 256, learning rate `3e-4`, gamma 0,99, GAE 0,95, clip 0,2, entropy 0,01, seed 42 và dự kiến 300.000 timestep (notebook cell 69). Dù tiêu đề nhắc multi-seed, code training hiện chỉ cấu hình một seed. Không có evaluation protocol nhiều seed, checkpoint selection hoặc deployment artifact.

**VERIFIED.** Training chưa chạy trong trạng thái bàn giao: `RUN_SEALED_TEST=False`, mode audit bắt buộc, owner authorization false, hard lock đặt `TWIN_APPROVED=False`; cell training skip. Đây là trạng thái đúng với 14/17 gate. Bất kỳ PPO exploratory run lịch sử nào cũng không thay đổi kết luận vì không có checkpoint/provenance đạt gate hiện tại.

**INFERRED.** Nếu train ngay, policy có thể khai thác sai số simulator: instant downscale, order-sensitive budget, hidden backlog, initial state đồng nhất và tail ON/OFF chưa đúng. Kết quả reward cao trong Twin khi đó là bằng chứng tối ưu hóa simulator, không phải hiệu quả hay an toàn trên K3s.

## H. Đánh giá phê bình và giới hạn luận văn

### H.1. Có cần KubeTwin hay simulator khác không?

**UNKNOWN.** Repository không chứa benchmark có kiểm soát giữa implementation này và KubeTwin; do đó không thể khẳng định mô hình tự xây tốt hơn, nhẹ hơn hoặc phù hợp hơn. **INFERRED:** tự xây Twin có lý do hợp lệ vì cần khớp contract riêng của Online Boutique, Jaeger head-sampling 10%, lưới 10 giây, D1 interval-censored lifecycle và GAT–GRU artifact. Nhưng lựa chọn kiến trúc chưa được chứng minh bằng comparative study. Luận văn nên trình bày đây là *custom research surrogate* và giới hạn claim, không gọi là bản sao hoàn chỉnh của Kubernetes.

### H.2. Rủi ro phương pháp luận lớn nhất

1. **Độc lập thống kê:** cửa sổ trong cùng run và seed tái sử dụng không phải replicate độc lập. Báo cáo n hàng trăm phải đi kèm số execution thực.
2. **Validation adaptivity:** nhiều version đọc lại VAL để sửa model/gate, nên VAL là development validation. D1 TEST phải tiếp tục niêm phong cho tới khi pipeline freeze.
3. **Causal identifiability:** observational support, response fingerprint và D2 development không chứng minh action effect cho 243 vector/năm service.
4. **Measurement mismatch:** Jaeger server p95 10 giây và Locust client completion không cùng estimand. ON/OFF lag diagnostic chỉ có ba run cùng seed; Spearman median lần lượt khoảng 0,294; 0,115; −0,010; 0,028; 0,038 ở lag 0/10/20/30/60 giây (`research/p2/P2_DEN_CUOI_CUNG_HUONG_DAN_THUC_HIEN.md:20`).
5. **Simulator semantics:** budget main tính cả redis, initial READY=1, downscale không drain, joint action phụ thuộc thứ tự, backlog ẩn và capacity chỉ là observed support.
6. **Deployment gap:** không có PPO checkpoint, không có live shadow evaluation, không có current cluster verification và không có controller run chứng minh feature parity.

### H.3. Những claim có thể và không thể bảo vệ

**Có thể bảo vệ:** pipeline forecast edge-aware có artifact năm seed và inference parity; campaign v6.2 được thiết kế với split/gate rõ; Twin đã tách lớp và có 14/17 gate; hard lock ngăn huấn luyện sớm; audit chỉ ra chính xác scenario và causal evidence còn thiếu.

**Không thể bảo vệ hiện tại:** PPO cải thiện HPA; controller an toàn trên K3s; Twin tái tạo đúng lifecycle/drain; action vector đầy đủ được support; tất cả workload đạt calibration; GAT–GRU có deployment seed chính thức; cluster đang đúng cấu hình; hoặc 17/17 gate đã đạt.

## I. Tối đa ba bước tiếp theo

1. **Hợp nhất có kiểm soát P2B vào notebook chính và đóng băng semantics.** Chỉ đưa các sửa đã review: application budget loại redis, initial READY từ 90 giây TRAIN trước action, validation đầu vào và reset propagation. Sau đó chạy static harness hiện có trên TRAIN-only để tạo lại artifact; không mở VAL/TEST, không fit model. Điều kiện đạt: 5/5 unit, 11/11 TRAIN, timing review 0; đồng thời phải xử lý hoặc cấm joint action order-sensitive và ghi rõ drain là unknown. Nếu không đạt, dừng và giữ main ở audit-only.

2. **Đánh giá một candidate Twin đã freeze bằng bằng chứng hiện có, không retrain.** Chốt code hash/config/data provenance trước khi chạy; dùng grouped-by-execution TRAIN diagnostics và một lần development-VAL đã định nghĩa trước. Tiêu chí không được hạ: ON/OFF conditional improvement >0, mọi scenario SLO error ≤0,15, autonomous rollout hữu hạn, state/transition không leakage. Nếu vẫn thất bại, giới hạn luận văn thành simulator-only exploratory study; không tiếp tục xoay model trên cùng VAL.

3. **Chỉ sau khi hai bước trên ổn định, quyết định phạm vi causal/PPO.** Nhu cầu dữ liệu mới đã được chứng minh nếu luận văn vẫn muốn claim action effect trên K3s cho năm service: hiện randomized evidence=0 và D2 chỉ phủ hai service/MMPP. Khi đó hoặc (a) pre-register campaign AB/BA tối thiểu đúng gate 17 rồi thu mới, hoặc (b) giảm claim/action space xuống vùng được support và trình bày PPO là exploratory. Không train 300.000 bước, không mở sealed TEST và không triển khai controller trước quyết định này.

---

### Kết luận một câu

Repository đã có nền dự báo tốt và quy trình audit nghiêm túc, nhưng phiên bản chính v11.9 vẫn là **Digital Twin nghiên cứu 14/17 gate với PPO bị khóa**; ưu tiên đúng là sửa/freeze semantics và chứng minh fidelity theo scenario trước, không phải huấn luyện lâu hơn.
