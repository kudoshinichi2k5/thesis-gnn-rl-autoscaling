# P2 — Sửa Grey-box Twin có kiểm chứng: lộ trình đóng và thao tác cụ thể

**Ngày:** 13/11/2026.  
**Nguồn được đọc:** P1 ZIP (11 D1 TRAIN, 12 D2 development events), source notebook v11.9, P1 scientific findings.  
**Nguyên tắc:** không thu thêm, không mở TEST, không dùng VALIDATION để chọn cấu trúc hay tham số; D2 development không trở thành independent randomized holdout.

## A. Kết quả đã hoàn thành trong P2, không cần Codex

Chạy `p2_train_only_diagnostics.py` trên `p1_action_evidence.zip`:

```bash
cd /mnt/d/School/HK7/thesis-gnn-rl-autoscaling
python3 p2_train_only_diagnostics.py \
  --p1 p1_action_evidence.zip \
  --out outputs/p2_train_only_review
```

Nếu bạn đã tải ZIP toolkit P2 ở đây, các CSV mẫu P2 đã được tạo sẵn bằng dữ liệu bạn gửi và không cần chạy lại. Script đọc **chỉ các file đầu ra P1**, không tự mở D1 raw/validation/test. Nó chặn thực thi nếu P1 không phải 11 TRAIN, nếu có TEST/VALIDATION access, hoặc nếu model fit bị ghi nhận. Nó không huấn luyện model.

Kết quả ON/OFF: run-wise median Spearman giữa thiết kế RPS(t-lag) và Jaeger frontend server-p95(t) khoảng 0.294, 0.115, -0.010, 0.028, 0.038 cho lag 0, 10, 20, 30, 60 s. Chỉ 3 runs có seed giống nhau 7600; **không dùng p-values như 3 independent seeds, không gán tính nhân quả**. RPS Pareto gần hằng, nên correlation không xác định.

## B. Vấn đề gốc đã xác định trong v11.9

### B1. ON/OFF frontend latency không điều kiện đủ theo danh tính backend

Trong `SurrogateObservationModel.build()` (cell chứa `class DigitalTwin`, `_v119_cell_43.py` của notebook đã kiểm tra):

```python
feat = np.c_[np.log1p(rps), ready / CFG.max_replicas,
             dyn['rho'], dyn['overflow'],
             np.full(len(SERVICES), ready.sum() / CFG.max_total_app_pods)]
draws = sample_mdn(np.arange(len(SERVICES)), feat, 512, self.rng)
```

Trường hợp ON/OFF bị từ chối `window`/`v119` head, nhánh MDN fallback dự báo frontend p95 từ feature hàng frontend, không chứa danh tính/backend-pressure cụ thể. Các backend +1 có thể trở nên không phân biệt, dù client p95 thật phụ thuộc vào nhiều backend.

**Cần sửa:** xây cùng một hàm `build_frontend_action_features()` sử dụng cả lúc TRAIN và lúc simulate. Trong đó chỉ dùng feature triển khai/ước lượng được (RPS từng service + độ trễ quan sát nếu sẵn có, READY từng service, thay đổi READY, CPU/queue proxy, phân phối tải đồ thị, history, downstream pressure). Hạn chế leakage: history chỉ từ thời điểm <=t và feature mô phỏng phải tính được từ state đang có. Không đưa `actual_future_p95`, READY từ tập validation hay hidden generator state vào policy.

Không được lấy direct p95 callee cộng thành p95 frontend một cách cơ học vì p95 của một tổng/max không bằng tổng/max của các marginal p95. Có thể dùng graph message-passing/critical-path **như đặc trưng**, và học calibration từ TRAIN, rồi kiểm tra grouped OOF.

### B2. Throughput observed != physical capacity

`InfrastructureDynamics.step()` đang gọi `capacity = mu_rps_per_replica * ready`. Nguồn mu là q99 observed throughput support, không chứng minh mức saturation. Cần giữ riêng:

- `mu_observed_support`: vùng được quan sát từ D1 (không giả định physical capacity).
- `latency_onset`: vùng RPS/READY nơi p95 bắt đầu tăng theo TRAIN; đánh giá không chắc chắn theo run.
- `queue_mass_balance`: tiếp tục đúng về số request ở toàn bộ ticks, không tự xóa backlog hay tùy ý hạ mu.

Không được ép onset hay mu để đạt VAL thresholds. Với chỉ 1 TRAIN run trên cart/productcatalog/recommendation trong mỗi scenario, không đủ để nhận dạng mọi tổ hợp action.

### B3. Scale-down: READY giảm không đồng nghĩa in-flight requests đã drain

`ReplicaLifecycle.apply()` hiện giảm `ready` tức thời; trong Kubernetes terminating endpoints có ready=false cho **routing request mới** trong khi existing connections vẫn có thể đang hoàn tất. Không gán một drain time cố định nếu D1/D2 không có in-flight/EndpointSlice event tương ứng. Đặt riêng hai trạng thái `ready_for_new_traffic` và `terminating_or_draining` nếu dữ liệu hỗ trợ, nếu không ghi rõ unobserved/nuisance uncertainty và không quảng cáo chính sách an toàn với scale-down. Tham khảo: https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/

### B4. PPO có 243 joint options nhưng TRAIN không có joint interventions

`MultiDiscrete([3]*5)` = 3^5 = 243 vector hành động, gồm HOLD, scale-up/down từng service và thay đổi đồng thời. D1 TRAIN chỉ single focus (22 +1, 11 -2); D2 2 services MMPP có +1/-1/HOLD. **Không được coi mọi action trong 243 options đã được hỗ trợ.**

Với study mô phỏng giới hạn có thể thiết kế `Discrete(11)`: HOLD + (service, ±1) cho 5 services, một service mỗi decision. Nhưng scale-down −1 ở 3 service còn lại vẫn extrapolated; phải đánh dấu OOD, có thể dùng action mask hoặc limit từng service và ghi rõ policy scope. Không có bằng chứng cho phép gọi action mask là causal validation. Không bật PPO chính thức trước khi hoàn thành phép thử fidelity.

## C. Quy trình kỹ thuật cố định: ba công đoạn còn lại

### P2.1 — Đăng ký frozen TRAIN selection protocol (bắt buộc trước sửa)

1. Giữ nguyên `train_ppo_v11_9_GREYBOX_ONOFF_REPAIR.ipynb` và SHA-256 để truy nguyên.
2. Giữ D1 TRAIN=11, VAL=8, TEST=8 sealed, CONTROL không dùng để fit; D2 là development diagnostic, không fit hồi tố nếu chưa tuyên bố.
3. Xác định **một** candidate grey-box frontend-latency model, so sánh với fallback hiện tại. Đừng chạy grid-search trên VAL.
4. Grouped validation theo execution ID (không shuffle windows trong cùng run). Nếu một service/scenario chỉ có một TRAIN execution thì đánh dấu unidentifiable, không chế tạo OOF.
5. Chốt metrics: MAE p95, signed bias, rate error p95>SLO, probabilistic SLO calibration, 90% coverage, action contrast. Quy định so sánh TRAIN-inner trước khi fit lại TRAIN chính thức. Đừng hạ các official scientific gates.

**File đầu ra:** `P2_FROZEN_PROTOCOL.json`, `p2_train_inner_by_run.csv`.

### P2.2 — Thay phần mô tả vật lý/empirical có nguồn chứng cứ

1. **Measurement contract:** tách planned, started, completed và Jaeger head-sampled estimates; không thay input bằng một multiplier tùy ý. ON/OFF frontend rate ≈ 1.875 × mean ON sources với cấu hình đã biết; thêm mean ON sources đơn lẻ là feature trùng lặp.
2. **Action-conditioned features:** frontend pressure vector từng backend (`rps_s / max(ready_s,1)` và `downstream_p95` chỉ khi có quan sát hỗ trợ), READY transitions, pending age, load trajectory; kiểm tra train/serve parity.
3. **Congestion & memory:** nếu dùng queue proxy, chỉ dùng latent queue như internal state và kiểm tra queue mass balance, không để PPO nhìn privileged backlog. Không đồng nhất q99 observed mu với physical capacity.
4. **Lifecycle:** giữ interval-censored startup 1→2; chuyển đổi scale-down cần phân biệt route readiness và in-flight drain; nếu không có evidence thì giới hạn claim.
5. **OOF diagnostics:** dùng 11 TRAIN executions; chỉ nhận candidate nếu nó không làm suy giảm hỗ trợ và metrics đã đăng ký. Nếu không cải thiện, giữ legacy + công bố giới hạn; **dừng thử thêm model không có giả thuyết mới**.

**File đầu ra:** `train_oof_candidate_vs_baseline.csv`, `replica_lifecycle_unit_tests.csv`, `train_serve_feature_parity.json`, `p2_model_frozen.json`.

### P2.3 — Đánh giá DEV có điều kiện, không mở sealed TEST

1. Trước hết kiểm tra: mọi observation finite, action constraints, startup seed reproducibility, queue mass balance, interval readiness, frontend action fingerprints, train/serve parity.
2. Nếu candidate đạt TRAIN grouped OOF, mới đánh giá VAL một lần (vì các version cũ đã dùng VAL nhiều lần để phát triển, phải ghi VAL là **development validation**, không là independent holdout mới).
3. Chạy **2 kiểu replay**: (a) `observed-READY conditional` đo phần observation; (b) `autonomous READY` để đo lỗi dynamics + observation. Không lấy metric (a) đại diện cho (b).
4. Giữ nguyên 17 gates chính thức. Báo cáo pass/fail thực tế, không tuyên bố 17/17 nếu thiếu randomized intervention evidence.

**File đầu ra:** `p2_validation_decision.csv`, `autonomous_vs_conditional.csv`, `out_of_support_actions.csv`.

## D. Điều kiện kết thúc P2 và cách đi đến RQ3

| Kết quả P2 | Hành động kế tiếp | Kết luận hợp lệ |
|---|---|---|
| Candidate tốt hơn TRAIN OOF, VAL đủ fidelity cho declared scope | Khóa Twin / checkpoint → PPO study với action constraints; baseline HPA/static → sealed TEST sau khi đóng băng | Hiệu quả simulation policy trong phạm vi kiểm chứng; K3s chỉ khi có independent evidence |
| Candidate không tốt hơn OOF hoặc VAL vẫn fail | Giữ Twin legacy, không chạy tự động lên K3s. Có thể PPO exploratory simulation với uncertainty/mask, ghi rõ chưa xác thực | Chỉ kết quả simulation exploratory, không tuyên bố production fidelity |
| Không nhận dạng được action-effect do thiếu independent interventions | Phân loại bằng chứng và đưa làm hạn chế; nếu bắt buộc khẳng định causal K3s effect, thiết kế thử nghiệm nhỏ **pre-registered** sau khi rà D0/D1/D2 | Không sửa gate để biến mô tả thành causal proof |

Cả ba kết quả đều có thể viết thành một **kết luận nghiên cứu hợp lệ**. Không thể cam kết một thuật toán bất kỳ làm 17/17 PASS khi dữ liệu không hỗ trợ; có thể cam kết quy trình trả lời trung thực RQ1–RQ3.

## E. Thực hiện ngay trên Ubuntu/WSL

```bash
cd /mnt/d/School/HK7/thesis-gnn-rl-autoscaling
# Đặt p2_train_only_diagnostics.py và p1_action_evidence.zip tại root.
# Không cần venv; numpy/pandas đã có từ P1.
python3 p2_train_only_diagnostics.py \
  --p1 p1_action_evidence.zip \
  --out outputs/p2_train_only_review

cat outputs/p2_train_only_review/P2_READ_ME_FIRST.md
cat outputs/p2_train_only_review/p2_action_support_verified.csv
```

Bước này đã được thực hiện trên bản P1 bạn gửi; các báo cáo mẫu nằm trong ZIP đính kèm. **Không cần thu dữ liệu mới.** Bước có giá trị tiếp theo là làm P2.1–P2.2 trên **bản sao notebook**, không chạy Kaggle hàng loạt, không mở PPO chính thức cho đến khi có chứng cứ fidelity.

## F. Nguồn nghiên cứu để đặt vấn đề đúng

- Janner et al., *When to Trust Your Model: Model-Based Policy Optimization*, NeurIPS 2019: https://papers.nips.cc/paper/2019/hash/5faf461eff3099671ad63c6f3f094f7f-Abstract.html — error compounding và short rollouts.
- Yu et al., *MOPO: Model-based Offline Policy Optimization*, NeurIPS 2020: https://proceedings.nips.cc/paper/2020/hash/a322852ce0df73e204b7e67cbbef0d0a-Abstract.html — distribution shift và uncertainty penalty; không đồng nhất với PPO.
- Kubernetes official pod lifecycle/endpoint termination: https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ — route eligibility vs draining.
