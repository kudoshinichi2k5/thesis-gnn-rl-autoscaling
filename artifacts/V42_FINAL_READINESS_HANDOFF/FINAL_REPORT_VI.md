# Báo cáo bàn giao mức sẵn sàng cuối V4.2

**Ngày:** 25/11/2026  
**Nguồn chính:** `GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb`, `V42_SHADOW_HANDOFF/AGENT_TASK.md`, toàn bộ package `V42_SHADOW_HANDOFF/` và phần cập nhật hiện hành của `BAO_CAO_TONG_HOP_KLTN_25-11-2026_SAU_PERSISTENCE.md`. Phần archive cũ trong báo cáo được coi là lịch sử khi mâu thuẫn với phần cập nhật ngày 25/11.

## Quyết định

| Hạng mục | Quyết định | Căn cứ |
|---|---|---|
| 1. Freeze Environment V4.2 | **PARTIAL** | Source Mixed Initial và checkpoint đã được nhận diện, giữ nguyên semantics. Có invariant phần mềm và numerical replay. Mô hình capacity/QoS/action-response chưa đủ bằng chứng nhân quả; Discrete(21) chỉ cho một service mỗi 30 giây và phạm vi so với yêu cầu đa dịch vụ ban đầu chưa được chốt rõ. |
| 2. Thực nghiệm mô phỏng cuối | **PARTIAL** | Có thể tiến hành sau khi đóng băng protocol và tuyên bố rõ scope Discrete(21). Chưa có multi-seed final experiment; không mở TEST cho đến khi kiến trúc, checkpoint rule, metrics và protocol được freeze. |
| 3. Tương thích quan sát live | **BLOCKED** | Hai endpoint read-only Prometheus/Jaeger trong cấu hình repo không truy cập được từ môi trường này; kubeconfig bị từ chối truy cập/không có kubectl khả dụng. Không thu được 18 bin live, CPU history, inventory, cooldown hay quyết định live nào. |
| 4. Pilot Kubernetes chủ động | **NO-GO** | Không có live observation parity, official MaskablePPO runtime pass, chứng nhận resource placement/schedulability hoặc quy trình can thiệp/rollback đã được thực thi. Không thực hiện bất kỳ thay đổi cụm nào. |

Không phát hiện defect đã được chứng minh trong transition semantics cần sửa. Vì vậy không sửa Environment, reward, action space, observation contract hoặc checkpoint. Adapter shadow mới chỉ bổ sung ranh giới GET-only, fail-closed và kiểm thử offline; không đổi model hay kết quả thực nghiệm.

## Task A — Audit đúng Environment V4.2 Mixed Initial

### Transition và accounting

- Notebook dùng `ReducedCore` một hàng đợi fluid client-equivalent, không phải RequestQueue v6 hay Digital Twin lịch sử. `advance_bin()` cộng workload được ước tính từ các sự kiện arrival trễ theo lag matrix; cập nhật backlog bằng `offered - completed`; assert `total_arrived - total_done == backlog` mỗi bin. Đây là conservation của trạng thái mô phỏng theo rate được ước lượng, không chứng minh arrival-to-request fidelity trên Kubernetes.
- Mỗi thao tác tăng replica làm `desired` và `physical` tăng ngay; `ready` tăng khi startup timer hết. Giảm replica làm `desired` và `ready` giảm ngay, `physical` giảm sau drain 5 giây. Các invariant `ready <= desired <= physical`, budget, Redis cố định một replica được assert sau mỗi bin. Thời gian 5 giây được lượng tử hóa trong tick 10 giây nên onset drain không được phân giải dưới một bin.
- Checkpoint V4.2 được huấn luyện với `Discrete(21)`: 0 HOLD; số lẻ DOWN; số chẵn UP; một service cho mỗi quyết định 30 giây. Mask chỉ mở scale khi desired=ready=physical, cooldown kết thúc và budget simulator cho phép. Đây là giới hạn controller có thật: nhiều service cần scale đồng thời phải xếp hàng qua các chu kỳ. Giữ nguyên action space; chưa chứng nhận đây là thay thế tương đương yêu cầu joint action ban đầu.
- Warm-up 180 giây tạo 18 bin 10 giây trước quyết định đầu tiên. Mixed reset đổi duy nhất initial replicas giữa recorded/minimum; minimum-start được báo cáo đúng là stress test mô phỏng, không phải trạng thái can thiệp Kubernetes độc lập đã xác nhận.

### Capacity, queue và latency

- Throughput giới hạn bởi service có `(LIMIT-IDLE)*ready/WORK` nhỏ nhất. Đây là một bottleneck fluid queue dùng CPU demand/capacity hiệu dụng được fit/giả định, không có queue riêng từng service, request fan-out/join, tài nguyên node, scheduler, placement, memory pressure hay admission thật.
- `pod_budget=18` lấy từ cực đại tổng desired trong fit grid, không phải giới hạn schedulability của cluster. Hành động thỏa budget mô phỏng không đảm bảo Kubernetes có CPU/RAM/node capacity.
- Latency dùng surrogate p95 fit trên telemetry/queue features; reward deadline mặc định là percentile 95 của TRAIN (~1623.16 ms), không phải SLO do service owner xác nhận. Notebook đã hiệu chỉnh hệ số queue trên TRAIN replay để tránh mặc định cộng toàn bộ `queue_wait` vào latency fit vốn đã chứa queue effect. Khả năng double-count đã được giảm về mặt công thức, nhưng chưa có causal decomposition độc lập chứng minh loại bỏ hoàn toàn.
- Reward có QoS (`offered-weighted latency exceedance + time-averaged backlog`, chia BASE_OPS), CPU request cost đã chuẩn hóa và churn, trọng số 0.8/0.2/0.02. Đây là trade-off nội tại của objective nghiên cứu; không phải HTTP SLO/error fraction. HTTP error modeling không tồn tại (`http_error_rate=None`).

### Action response và quan sát

- Notebook chạy behavioral check cùng workload cho HOLD/UP, kiểm tra direction/completion khi scale qua bottleneck trong một fixture tải tổng hợp, cùng startup timeline; đây là kiểm tra implementation, không phải bằng chứng nhân quả ngoài môi trường.
- D1/D3 evidence được tái sử dụng theo báo cáo hiện hành. D3 là một cặp matched duy nhất cho `recommendationservice` UP 1→2 so với HOLD. API request→ACK khoảng 0.324 s; ACK→Pod Ready quan sát khoảng 65.4 s, anchor→Ready khoảng 69.2 s; khác biệt client p95 không chỉ ra cải thiện rõ trong cặp đó. Bằng chứng này chỉ hỗ trợ một service/action/context, không xác nhận độ lớn latency của simulator. D1 action support thưa và sub-splits có trace dùng chung. Không dùng RequestQueue v6 replay làm validation V4.2.
- Frozen predictor contract: node tensor `[18,11,10]`, edge `[18,15,3]`, output `[6,11,2]`; 65D reactive / 105D predictive. Causal input dùng 18 bin 10 giây; CPU là app-container CPU trailing 40 giây. Rate/edge là Jaeger sampled spans theo semantics acquisition D1, không nhân ngược thành total request rate. Tiền xử lý gốc có zero-fill cho một số kênh không có span; điều đó là quy ước training, không phải chứng cứ measured zero. Memory/network, Jaeger sampling, timestamp/coverage và replica/request denominator cần xác nhận tại live.
- Handoff có numerical replay khớp return, latency proxy, CPU cost, UP/DOWN counts ở 24 episode/policy với sai số return tối đa dưới 9e-15. Đây là aggregate replay, không phải action-by-action parity, live compatibility hay causal validation.

### Kết quả development giữ nguyên

Seed 2026, 32,768 steps mỗi policy. Return trung bình trên matched development: GAT–GRU PPO −1.9281; Persistence PPO −2.2761; Reactive PPO −3.1675. Báo cáo hiện hành ghi GAT–GRU có bin p95 proxy trung bình 802.747 ms, persistence 849.116 ms, reactive 864.105 ms; CPU-request core-seconds lần lượt 2912.156, 2845.031, 2882.438; backlog trung bình 24.836, 39.562, 56.187. Predictive dùng CPU nhiều hơn persistence, có nhiều hành động hơn. Chỉ có một seed, trace phát triển tái sử dụng; các proxy này không phải client p95 hay native HPA result. Không khẳng định predictive thắng mọi family hay có giá trị nhân quả của GAT–GRU.

## Task B — Shadow read-only

Đã thêm `V42_SHADOW_HANDOFF/live_read_only_collector.py`. Script tái sử dụng `load-testing/collect_metrics.py` cho Prometheus/Jaeger và `modeling-common/forecast_data.py` cho chính preprocessing D1 (cùng Jaeger sampled-span population, edge extraction, thứ tự feature, zero conventions và warm-up 6 bin). Nó yêu cầu 24 bin nguồn để giữ 18 bin sau warm-up, query CPU cửa sổ 40 giây, kiểm tra tensor/timestamp/missingness; inventory Kubernetes chỉ dùng `kubectl get deployments|pods|hpa|events`, đối chiếu per-pod CPU requests, Redis và cooldown từ events. Thiếu event/cooldown, sai request, sai shape, stale bins hay dữ liệu thiếu đều dừng. Mặc định có giới hạn 20 chu kỳ bóng cách nhau 30 giây, ghi JSONL cho mỗi chu kỳ hợp lệ; không có executor hay lệnh scale. Do endpoint không truy cập được, chu kỳ chạy thực tế bằng 0.

**Giới hạn đã xác nhận:** script và adapter đã compile, nhưng tích hợp API live chưa được chạy thành công. Prometheus `http://192.168.120.137:9090` và Jaeger `http://192.168.120.137:16686` không truy cập được trong lần kiểm tra GET; kubeconfig ngoài vùng quyền đọc, kubectl không được tìm thấy. Không có snapshot live/telemetry giả lập thay thế. Số quyết định live hợp lệ: **0**.

**Inference:** `shadow_policy.py` Torch reference đã chạy trên `reference/synthetic_snapshot.json`, trả action/mask cho cả ba checkpoint và mọi quyết định đều `executed=false`. Fixture được gắn nhãn tổng hợp, không tính là live. Official backend bị chặn: `ModuleNotFoundError: No module named 'sb3_contrib'`; SB3 trong Python hiện tại cũng không import được do thiếu Pillow (`PIL`). Do đó chưa kiểm chứng `MaskablePPO.load/predict` chính thức trên target runtime. Không cài package hay thay version trong phiên này.

Lineage preprocessing đã đối chiếu byte: `forecast_data.py` và `gatgru_measurement_adapter.py` trong handoff trùng repo; `forecast_torch.py` và `gatgru_inference.py` trong handoff khác các file cùng tên tại `modeling-common/`. Inference hiện dùng các bản trong chính V42 handoff và SHA manifest của chúng, không thay bằng hai file repo không khớp. Đây là lý do không được đổi import path tùy tiện.

**Tính sẵn sàng tài nguyên:** kiểm tra CPU requests và số pod trong adapter không phải phép chứng nhận node schedulability. HPA hiện hữu được inventory nhưng cần xác định ownership trước pilot để tránh hai autoscaler cùng ghi một Deployment. Cooldown cần event history đầy đủ; nếu event TTL làm mất lịch sử, adapter fail-closed, không giả định cooldown bằng 0.

## Task C — Protocol cuối được đề xuất

1. Trước TEST: freeze commit/source hash, action scope Discrete(21), preprocessing, reward, checkpoint policy (latest fixed-budget là primary; best-dev chỉ secondary), số seed/budget, workload trace IDs, initial states, điều kiện loại episode, metrics và phân tích paired. D1 VALID đã dùng cho development; không gọi là holdout độc lập.
2. Thực nghiệm simulation: cùng initial state/trace/resource budget cho predictive, persistence, reactive; thêm HOLD, reactive/predictive heuristic và native-HPA-like chỉ như baseline mô phỏng riêng. Báo cáo từng seed, workload family, initial mode; mean/uncertainty và paired deltas. Không tune trên sealed TEST. Multi-seed chỉ bắt đầu sau freeze.
3. Workload traces: khóa cùng recorded workload traces cho tất cả arm, gồm workload family/seed/arrival trace hash và duration. Main result dùng initial state có evidence recorded; minimum-start stress test báo riêng. Independent/sealed traces chỉ mở sau protocol freeze và đúng quyền sử dụng.
4. Constraints: giữ Redis=1; cùng image/config/CPU requests/resources; xác định giới hạn CPU/RAM/node placement từ cluster inventory thật, không dùng budget simulator=18 làm giới hạn thật. Đặt HPA parameters trước, tránh HPA và PPO đồng thời điều khiển cùng Deployment.
5. QoS: client-side request latency p50/p95/p99 theo request-start cohort và cửa sổ; successful throughput, HTTP/gRPC errors/timeouts, dropped load, CPU/memory request core-seconds, replica churn, desired/ready/physical và action→Ready timing. Tách sampled Jaeger p95 và simulator proxy khỏi client QoS.
6. Active benchmark chỉ sau read-only parity pass và phê duyệt riêng: ghi baseline; dừng workload; sao lưu HPA/config/replicas; randomize/balance thứ tự arm; restore baseline giữa arms; xác minh rollout Ready/Available và HPA ownership sau mỗi lần; rollback chỉ sau khi load đã dừng. Không có bước nào trong protocol này được thực hiện trong lượt hiện tại.

## Blocker còn lại — bằng chứng, tác động, hành động ngắn nhất

| Blocker | Bằng chứng / tác động thật | Hành động ngắn nhất |
|---|---|---|
| Official MaskablePPO runtime | Thiếu `sb3_contrib`; SB3 import thiếu PIL. Torch reference không thay thế kiểm tra package chính thức. | Cài đúng lock/runtime SB3-Contrib 2.9.2 + dependency tương thích trong máy inference mục tiêu; chạy load/predict+mask trên fixture, không training. |
| Live Prometheus/Jaeger | Hai endpoint GET không kết nối; không có live bins, trace coverage hoặc timing. | Từ node/VM có route và quyền đọc, chạy collector 24-bin rồi audit 18 tensor bins; lưu lỗi/coverage nguyên gốc. |
| K8s inventory/cooldown | kubeconfig bị từ chối/không tìm thấy kubectl; desired/ready/physical, per-pod requests, event history và HPA chưa xác minh live. | Trên host đã cấu hình quyền đọc, chạy `kubectl get deployments,pods,hpa,events -n online-boutique -o json`; kiểm tra CPU requests và event TTL. |
| Capacity/action-response fidelity | Một fluid bottleneck, capacity ứng viên, simulator budget 18; D3 chỉ một matched pair, không cải thiện p95 rõ. | Không sửa simulator. Diễn giải simulation là reduced-order; nếu cần claim causal/deployment thì thiết kế matched UP/HOLD measurements sau phê duyệt. |
| Reward/QoS semantics và HTTP errors | Deadline ~1623 ms từ TRAIN; latency proxy; không có HTTP error penalty. | Freeze như research objective, gọi đúng là proxy; chọn client SLO/error metrics độc lập trong protocol. Không tune lại reward. |
| Action scope và multi-seed final | Discrete(21) chỉ một service/action/30s; khác scope joint action ban đầu; chỉ single-seed development. | Giữ nguyên candidate; ghi rõ phạm vi hoặc chốt với supervisor trước final protocol. Sau đó mới chạy multi-seed và TEST theo protocol đã khóa. |

## Kiểm tra và tái lập

- 11 test offline mới: `python -m pytest V42_SHADOW_HANDOFF/tests/test_live_read_only_collector.py -q` — **11 passed**. Kiểm tra fail-closed, shape, 10s timestamps, tuổi dữ liệu, lệnh GET-only, CPU quantity, event/cooldown clock, fixture masked inference cho ba policies, và resource admission.
- Compile: `python -m py_compile V42_SHADOW_HANDOFF/live_read_only_collector.py V42_SHADOW_HANDOFF/tests/test_live_read_only_collector.py V42_SHADOW_HANDOFF/shadow_policy.py V42_SHADOW_HANDOFF/shared_observation_functions.py` — PASS.
- Hash: mở rộng manifest handoff để bao gồm adapter và test mới; 21/21 mục hiện khớp. Bốn model files khớp manifest (predictive `181eee…79dc`, reactive `84db2a…593`, persistence `d6d221…9bfb`, GAT–GRU `7ea7ca…ac5c`).
- Kiểm tra endpoint: GET Prometheus `/api/v1/query?query=up` cổng 9090 và Jaeger `/api/services` cổng 16686 — không kết nối. Không có cluster mutation, load generation, training, sealed TEST access hay thay đổi checkpoint.
- Tái lập read-only (trên host được phép truy cập endpoint):

```powershell
python V42_SHADOW_HANDOFF/live_read_only_collector.py `
  --prometheus http://<observability-host>:9090 `
  --jaeger http://<observability-host>:16686 `
  --namespace online-boutique `
  --out artifacts/V42_FINAL_READINESS_HANDOFF/live_shadow_session.json
```

Đây là báo cáo theo bằng chứng hiện có, không phải phê duyệt deployment. Không dùng dữ liệu TEST kín hoặc RequestQueue v6 làm kết quả kiểm chứng V4.2.
