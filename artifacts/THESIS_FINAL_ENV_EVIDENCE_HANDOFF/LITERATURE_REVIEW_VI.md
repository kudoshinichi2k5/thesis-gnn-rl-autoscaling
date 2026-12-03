# Tổng quan nguồn gốc và đối chiếu môi trường V42

Ngày đọc nguồn: 25/11/2026. Phạm vi: gym-hpa, Gwydion, AWARE, Sinan; tính hợp lệ mô phỏng điều khiển, queue/capacity, scaling có trễ, quan sát không đầy đủ, khai thác reward/model và dự báo có bất định. Đây là nghiên cứu tài liệu và đọc mã tĩnh; không chạy lại training, replay, cluster hay TEST. Không sử dụng Git.

## 1. Kết luận theo phạm vi bằng chứng

V42 có cơ sở để mô tả là **môi trường nghiên cứu điều khiển reduced-order, action-conditioned, có backlog và lifecycle có trễ**. Mã không đủ để gọi nó là digital twin đã được xác nhận về capacity, tail latency hoặc hiệu quả phản thực trên Kubernetes. Đây là kết luận từ cấu trúc và giới hạn được khai báo ngay trong mã, không phải một ngưỡng chất lượng áp đặt từ literature.

Các công trình dưới đây cung cấp thiết kế tham khảo và cách đặt câu hỏi kiểm chứng. Không công trình nào chứng nhận V42, bắt buộc một kiến trúc queue cụ thể, quy định số seed/pair tối thiểu cho đề tài này, hoặc cung cấp ngưỡng MAE/độ trễ dùng được nguyên trạng cho workload hiện tại. Không chuyển các tỷ lệ cải thiện của bài báo thành kết quả hay tiêu chí nghiệm thu của luận văn.

## 2. Định danh mã nguồn được đối chiếu

Nguồn chính: [GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb](../FROZEN_INPUTS/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb).

SHA-256 toàn bộ notebook đọc trong phiên:

`86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec`

Ký hiệu `C13:L202–232` nghĩa là cell có chỉ số **13, đếm từ 0 trong mảng JSON `cells`**, dòng **202–232, đếm từ 1 trong nội dung `source` của cell**. Đây không phải số dòng JSON của file notebook. Dùng tên hàm kèm tọa độ để dễ tìm và tránh nhập nhằng với các phiên bản môi trường khác.

| Điểm đối chiếu | Vị trí mã V42 | Nhận định từ mã |
|---|---|---|
| Lõi thực sự | C13, `ReducedCore`, L171–240 | Single-bottleneck fluid approximation; không phải request-level simulator dù cell nhập liệu còn kiểm tra hash module queue cũ. |
| Capacity | C13:L124–128, L208–211 | CPU idle/work fit và `LIMIT` ứng viên quyết định throughput qua minimum giữa các service. Chú thích nói chưa hiệu chỉnh saturation throughput độc lập. |
| Bảo toàn queue | C13:L211–224 | Work đến, work hoàn thành và backlog được bảo toàn; backlog không âm và được giữ qua bin. Đây là bất biến mô hình, không phải phép đo queue thật. |
| Lifecycle | C13, `apply`, `finish_due`, L184–201 | UP tăng physical trước, ready sau `START`; DOWN giảm ready trước, physical sau `DRAIN_TIME`. |
| Budget/mask | C13:L24–26, `build_action_mask`, L242–250 | Budget là simulation envelope; mask kiểm tra ổn định replica, cooldown, giới hạn và budget, không dùng QoS/forecast để chọn hướng scale. |
| Observation | C13, `build_raw_observation`, L253–277 | Reactive 65D; predictive 105D; có desired/ready/physical/cooldown, telemetry tổng hợp và forecast; không đưa backlog/capacity ẩn vào observation. |
| Reward | C13, `ReducedPPOEnv.step`, L327–338 | Phạt QoS proxy cộng backlog, CPU-request cost và churn; `http_error_rate=None`; hết episode là truncation. |
| Latency | C13:L212–215, L233–236, L418–431 | Proxy từ features và queue wait; hệ số queue được fit lại trên TRAIN replay để giảm nguy cơ cộng trùng queue delay. Không phải quantile request-level. |
| Phạm vi kết quả | C15:L102–110, `MANIFEST` | Primary là latest fixed-budget; traces development được tái dùng; minimum reset là synthetic diagnostic; `scientific_go=False`, `deployable=False`. |

Các báo cáo [control validation](../V42_ENV_CONTROL_VALIDATION/FINAL_REPORT_VI.md) và [readiness](../V42_FINAL_READINESS_HANDOFF/FINAL_REPORT_VI.md) chỉ được dùng làm ngữ cảnh lưu trữ. Không tái xác nhận số liệu thực nghiệm hay trạng thái endpoint của các báo cáo đó trong phiên này. Phân tích dưới đây dựa trực tiếp vào notebook; không dùng replay của RequestQueue v6 thay cho kiểm định V42.

## 3. Bốn công trình autoscaling chính

### 3.1 gym-hpa — Santos, Wauters, Volckaert, De Turck; NOMS 2023

**Nguồn đã mở:** [bài đầy đủ tại imec](https://imec-publications.be/server/api/core/bitstreams/c2d3a71b-09d8-421a-abf6-3090b1676e12/content); [metadata IEEE và DOI](https://ieeexplore.ieee.org/abstract/document/10154298). DOI: `10.1109/NOMS56928.2023.10154298`. Vị trí: §IV–VII.

**Nội dung nguồn:** Framework có chế độ simulation và cluster, đưa scaling microservice vào giao diện Gym; đánh giá Redis Cluster và Online Boutique. Dữ liệu cụm được dùng xây dựng chế độ mô phỏng; các mục tiêu chi phí và latency được xem xét riêng. Bài có đánh giá trên môi trường vận hành, không chỉ báo reward huấn luyện.

**Áp dụng và giới hạn:** Đây là tiền lệ cho workflow simulator → đánh giá thực, không xác nhận công thức fluid của V42. C13:L168 và L172 ghi rõ giới hạn của lõi hiện tại; cùng benchmark Online Boutique không khiến hai mô hình có cùng semantics queue, action hay latency. Không gán kết quả gym-hpa cho V42 hoặc gọi CPU heuristic trong C15 là native HPA.

### 3.2 Gwydion — Santos và cộng sự; JNCA 234 (2025), 104067

**Nguồn đã mở:** [bản tác giả tại Ghent University](https://backoffice.biblio.ugent.be/download/01JFA38QRDQYNTHGYXJ4Z641K1/01JFA3A7FW5NVXTHSKEGFDXVHJ). Tên: *Gwydion: Efficient auto-scaling for complex containerized applications in Kubernetes through Reinforcement Learning*. Vị trí: §4–6, bảng 3–4, phương trình 5–6.

**Nội dung nguồn:** Gwydion kết hợp simulation/cluster và dự báo tài nguyên, có naive forecast làm tham chiếu. Observation có tài nguyên, số Pod và bộ đếm DoNothing. Bài bổ sung penalty cho việc giữ nguyên cấu hình kéo dài khi demand chỉ ra cấu hình chưa phù hợp.

**Áp dụng và giới hạn:** Tiền lệ này hỗ trợ nghiên cứu forecast-assisted scaling; không phải lý do tự động phạt HOLD trong V42. C13:L245 luôn cho phép HOLD; L334–336 đã có QoS/cost/churn. Thêm penalty chỉ để có nhiều UP/DOWN sẽ đổi objective. V42 dùng `Discrete(21)`, khác biểu diễn chọn service và mức scale của bài; không so trực tiếp reward. C15:L110 cũng phân biệt persistence substitution lúc inference với đối chứng huấn luyện độc lập.

### 3.3 AWARE — Qiu và cộng sự; USENIX ATC 2023

**Nguồn đã mở:** [bài gốc USENIX](https://www.usenix.org/system/files/atc23-qiu-haoran.pdf). Tên: *AWARE: Automate Workload Autoscaling with Reinforcement Learning in Production Cloud Systems*. Vị trí: §3.1–3.4 và §7.

**Nội dung nguồn:** AWARE quản lý vòng đời agent, thích nghi bằng meta-learning, giám sát/retraining và bootstrapping từ trajectories của controller dự phòng HPA/VPA. Offline bootstrapping của implementation không đồng nghĩa simulator PPO; phần thảo luận mới nêu simulator như một hướng hỗ trợ on-policy learning.

**Áp dụng và giới hạn:** Liên hệ chính là phân biệt học policy, phục vụ policy và fallback. C13:L242–250 chỉ là feasibility mask; nó không tương đương fallback controller hay bảo đảm SLO. Không suy ra V42 phải triển khai meta-learning/MPA, và không dùng AWARE để tuyên bố masked PPO an toàn trên cluster. Notebook hiện tự gắn nhãn research-only tại C15:L110.

### 3.4 Sinan — Zhang, Hua, Zhou, Suh, Delimitrou; ASPLOS 2021

**Nguồn đã mở:** [bản tác giả Cornell](https://www.csl.cornell.edu/~delimitrou/papers/2021.asplos.sinan.pdf). Tên: *Sinan: ML-Based and QoS-Aware Resource Management for Cloud Microservices*. DOI: `10.1145/3445814.3446693`. Vị trí: §2.3, hình 3, §2.4–3.

**Nội dung nguồn:** Sinan nêu queue tích lũy và xả chậm, khó đo đầy đủ queue trong stack, và nguy cơ dữ liệu vận hành thiếu vùng sát biên QoS. Hệ thống phối hợp dự đoán ngắn hạn bằng CNN với đánh giá vi phạm dài hạn bằng boosted trees.

**Áp dụng và giới hạn:** C13:L177, L211–224 của V42 có backlog memory, phù hợp vấn đề cần khảo sát. Nhưng một queue client-equivalent không chứng minh tái tạo backpressure/fan-out của nhiều tầng. Sinan không cung cấp công thức capacity hoặc hệ số queue cho V42; cũng không chứng minh dự báo CPU/RPS của V42 tương đương dự báo QoS có điều kiện theo resource allocation.

## 4. Nguồn phương pháp bổ sung

| Nguồn gốc đã đọc qua web | Nội dung có căn cứ | Áp dụng và giới hạn với V42 |
|---|---|---|
| R. G. Sargent, *Validation and Verification of Simulation Models*, WSC 2004, [proceedings PDF](https://www.informs-sim.org/wsc04papers/004.pdf), phần mở đầu và khung validation | Phân biệt verification, conceptual/data/operational validity; validity gắn với mục đích và miền áp dụng. | `core_checks`/assert kiểm tra implementation; agreement trên replay là bằng chứng khác. Không có ngưỡng MAE phổ quát suy ra từ bài. |
| Hausknecht & Stone, *Deep Recurrent Q-Learning for Partially Observable MDPs*, 2015, [bản tác giả](https://www.cs.utexas.edu/~pstone/Papers/bib2html-links/SDMIA15-Hausknecht.pdf), abstract/introduction | Recurrence tích hợp lịch sử khi quan sát không đầy đủ; thử nghiệm là Atari. | C13:L253–277 không chứa toàn bộ trạng thái lõi. Frozen GAT–GRU forecast không chứng minh observation là Markov hoặc policy có belief state đầy đủ. Bài không bắt buộc recurrent PPO. |
| Janner, Fu, Zhang & Levine, *When to Trust Your Model: Model-Based Policy Optimization*, NeurIPS 2019, [full text bản arXiv v3](https://arxiv.org/html/1906.08253v3), §1, §4–6 | Model bias ảnh hưởng policy; nghiên cứu short model rollouts và model exploitation. | Dùng để đặt câu hỏi policy có khai thác sai số simulator không. V42 là PPO học trong simulator cố định, không phải MBPO; không chuyển bảo đảm lý thuyết của MBPO sang V42. |
| Amodei và cộng sự, *Concrete Problems in AI Safety*, 2016, [bản tác giả trên arXiv](https://arxiv.org/abs/1606.06565), **chỉ abstract được đọc** | Phân biệt reward hacking do objective sai với distributional shift và safe exploration. | Chỉ dùng làm thuật ngữ phân loại rủi ro; không coi đây là bằng chứng đã xảy ra reward hacking trong V42. |
| Xue và cộng sự, *A Meta Reinforcement Learning Approach for Predictive Autoscaling in the Cloud*, KDD 2022, [full text tác giả](https://arxiv.org/html/2205.15795), §4.1–4.3; [DOI](https://doi.org/10.1145/3534678.3539063) | Kết hợp dự báo workload, ánh xạ workload–CPU bằng Attentive Neural Process và quyết định scaling; representation xác suất mô tả bất định tác vụ. | Là tiền lệ forecast-assisted RL, không xác nhận GAT–GRU hoặc tail-latency control. C13:L273–276 chỉ thêm point forecasts, không có uncertainty interval trong observation. |
| Kubernetes, [Horizontal Pod Autoscaling — tài liệu chính thức](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/), Algorithm details và Pod readiness | Native HPA xử lý missing/not-yet-ready metrics, tolerance và stabilization. | C13:L263 tự ghi CPU metric khác HPA; C15:L60–80 là heuristic một action theo mask. Tài liệu web hiện hành không xác định version/config của cluster đề tài; không lấy defaults làm startup thực đo. |

Các URL trên đã trả nội dung trong phiên đọc; không chỉ chép từ trang kết quả tìm kiếm. Phạm vi đọc của nguồn reward hacking được đánh dấu riêng để không ngụ ý đã kiểm tra toàn văn. Các PDF được đọc dưới dạng text qua web, không dùng số liệu đọc từ biểu đồ ảnh.

## 5. Đối chiếu theo vấn đề điều khiển

### 5.1 Queue và capacity: đúng trong mô hình khác đúng với hệ thống

Diễn giải trực tiếp C13:L208–224: trên đoạn thời gian không có chuyển trạng thái replica, với arrival rate λ, backlog q, thời lượng Δt và capacity μ:

```text
μ = min_service (((LIMIT − IDLE) × ready) / WORK)
completed = min(q + λ × Δt, μ × Δt)
q_next = max(0, q + λ × Δt − completed)
```

Mã xử lý riêng service có `WORK` gần zero. Đây là biểu thức từ V42, không phải công thức trích từ Sinan. C13:L224 assert bảo toàn work; nó không xác nhận `LIMIT`, `WORK` hay tính đúng của giả định bottleneck duy nhất. `POD_BUDGET` cũng không chứng minh placement trên node: C13:L24–25 nói rõ nguồn budget là cấu hình hoặc cực đại desired quan sát.

Một hệ quả cần giữ khi viết kết quả: p95 proxy trung bình theo bin không phải p95 của toàn bộ request trong episode. C13:L235 lấy mean của proxy; `QUEUE_GAIN` được fit cùng QoS features trên TRAIN tại L428–431. Fit tốt không tự tách được causal queue delay khỏi các thành phần latency khác.

### 5.2 Hai loại độ trễ

Từ `apply`/`finish_due`, V42 có **trễ capacity khả dụng** khi UP và trễ giải phóng physical khi DOWN. Từ `backlog`, nó còn có **quán tính queue** sau thay đổi capacity. Hai cơ chế khác nhau: ready đã tăng vẫn có thể cần thời gian xả backlog. Liên hệ Sinan là ở cơ chế queue; tài liệu Kubernetes là ở readiness và xử lý metrics. Không đồng nhất initialization window của HPA với thời gian ACK→Ready.

Giới hạn cụ thể của V42: timer là tham số mô hình; không có Pod ID/scheduler/placement trong `ReducedCore` (C13:L172). C13:L21, L28–29 còn phân biệt available-delay proxy và Ready timestamp thực. Vì vậy mô phỏng có delay không đủ để kết luận delay đã được xác nhận trên mọi service/action/context.

### 5.3 Partial observability và forecast

Từ mã, `backlog` và danh sách thời điểm kết thúc `transitions` thuộc trạng thái lõi; observation chỉ cung cấp các phép tổng hợp, replica counts và cooldown. Đây là căn cứ để đặt vấn đề partial observability, không phải chứng minh hình thức về POMDP. Khác biệt giữa hidden state và observation vẫn tồn tại dù predictor nhận lịch sử node/edge.

V42 thêm forecast CPU/RPS vào observation, không dùng forecast trực tiếp thay physics. Do đó đánh giá nên phân biệt chất lượng forecast, giá trị thông tin bổ sung cho policy và độ tin cậy dynamics. C13:L160–165 đã có diagnostic chênh forecast từ sensor thật/mô phỏng; diagnostic đó không tự chứng minh policy có lợi trong phản thực scale. So reactive/predictive cùng mask, reward và reset như C15:L102 giúp cô lập một phần khác biệt, nhưng shared traces và single-seed development vẫn hạn chế suy rộng.

### 5.4 Reward exploitation: nguy cơ cần phân tích, không phải cáo buộc

Reward V42 cộng latency-excess có trọng số offered load với mean backlog rồi chuẩn hóa, bên cạnh cost và churn (C13:L334–336). Backlog được tính mỗi interval; không chỉ phạt tại terminal. Đây là điểm có thể kiểm tra để tránh diễn giải nhầm rằng agent được lợi đơn thuần bằng việc bỏ qua work chưa hoàn thành.

Tuy vậy, objective vẫn dùng surrogate, deadline nghiên cứu (C13:L137–138) và thiếu HTTP error model. Policy có return cao có thể phản ánh trade-off hợp lệ của objective, sai lệch objective với SLO thật, hoặc model error. Không kết luận exploit chỉ vì policy HOLD, scale-down nhiều, hay predictive không thắng. Gwydion có penalty riêng không khiến penalty đó trở thành yêu cầu cho V42. Việc thay reward để ép hành động sẽ làm thay đổi câu hỏi nghiên cứu và tính tương thích checkpoint.

### 5.5 Bất định: tách nguồn, không tạo khoảng giả

V42 hiện dùng point coefficients và point forecasts. Phân biệt các loại bất định trong diễn giải đề tài:

- **Tham số mô phỏng:** `LIMIT`, `WORK`, `START`, QoS coefficients, `QUEUE_GAIN`.
- **Quan sát:** sampled spans, cửa sổ CPU, available/Ready proxy và sensor model (C13:L141–168).
- **Dự báo:** sai số forecast khi đầu vào thật khác đầu vào mô phỏng (C13:L160–165).
- **Policy/evaluation:** seed, workload trace và phân phối initial replicas (C15:L110).

Script hiện có [run_v42_control_audit.py](../V42_ENV_CONTROL_VALIDATION/run_v42_control_audit.py), dòng 199–309, định nghĩa sensitivity capacity, bootstrap coefficients theo run và startup interval scenarios. Đây là thiết kế audit cục bộ đã đọc, không phải phương pháp bắt buộc từ các bài báo và không được chạy lại trong phiên này. Bootstrap trên các run hiện có không giải quyết thiếu coverage phản thực; sensitivity quanh một mô hình cũng không chứng nhận mô hình đó đúng. Không bổ sung khoảng bất định số học khi thiếu dữ liệu hỗ trợ.

## 6. Cách dùng tài liệu trong luận văn

Có thể dùng đoạn định vị sau:

> Nghiên cứu xây dựng môi trường reduced-order cho so sánh chính sách autoscaling có và không có thông tin dự báo. Môi trường mô hình hóa backlog và chuyển trạng thái replica có trễ; observation được giới hạn theo telemetry có thể triển khai. Kết quả phản ánh hiệu quả dưới dynamics và objective mô phỏng đã khai báo. Chúng chưa xác nhận capacity bão hòa, tail latency phản thực hoặc hiệu quả triển khai trên cụm thật.

Các hướng đánh giá tiếp theo dưới đây là **suy luận cho V42 từ mã và literature**, không phải điều kiện mới được áp đặt hay công việc đã thực hiện:

| Claim dự kiến | Bằng chứng liên quan cần phân biệt |
|---|---|
| Implementation đúng theo mô hình | Bảo toàn work, timeline lifecycle, mask, reward accounting; không đồng nghĩa operational validity. |
| Mô phỏng tái hiện lịch sử | Autonomous replay cùng exogenous inputs/actions, sai số theo đại lượng và workload; không chỉ conditional sensor fit. |
| Scale có hiệu ứng đúng | Quan sát action-response trong miền claim, với clock/ready/capacity được xác định; không suy ra từ unit fixture. |
| Forecast giúp điều khiển | So policy có điều kiện so sánh rõ, tách forecast-only substitution và trained baseline; báo proxy/cost/backlog riêng ngoài return. |
| Kết quả ổn định | Báo sensitivity theo các nguồn bất định được hỗ trợ; nêu thiếu coverage thay vì tự đặt khoảng hoặc số lần chạy bắt buộc. |
| Có thể triển khai | Bằng chứng runtime/telemetry/actuation và QoS thực; literature hoặc shadow inference đơn thuần không đủ. |

Không có sửa đổi environment, reward, checkpoint hay tiêu chí acceptance trong tài liệu này. Các liên hệ phương pháp chỉ giới hạn cách diễn giải bằng chứng và giúp xác định câu hỏi thực nghiệm phù hợp.
