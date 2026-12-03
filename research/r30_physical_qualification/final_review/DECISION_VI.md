# R30: Nhận diện môi trường sau hai lần Q0.5 dừng sớm

## Quyết định

Không có Q sạch. Không chạy thêm Q0.5, Q1.0, I/V, thay đổi replica, thay ngưỡng an toàn, hoặc PPO trong lượt này. Hai lần dừng trước được giữ nguyên là bằng chứng bị kiểm duyệt vì an toàn. Ứng viên thấp hơn trong `Q025_PROPOSED_REGISTRATION.json` là bản đăng ký để nghiên cứu, **chưa được phê duyệt hay thực thi**.

## Mẫu gây dừng

`abort_sample_audit.json` kiểm tra journal của retry, bản sao file workload trên node-loadgen và snapshot metrics-server hiện có. Lỗi `Q_node_usage_ceiling_node-app-worker-2` xảy ra trước lệnh ghi `NODE_METRICS_SAMPLE`; mẫu thô gây lỗi không được lưu. Không có căn cứ xác định chính xác giá trị CPU, memory hoặc chiều nào vượt ngưỡng, vì điều kiện cũ gộp CPU OR memory. Mẫu được chấp nhận trước đó trên worker-2 là 2.269425/4 CPU cores và memory dưới 80%; mẫu sau khi dừng cũng không thể thay cho mẫu gây lỗi. **Giá trị gây abort = unavailable.**

`integrated_pipeline.py` nay ghi `NODE_METRICS_RAW_PRECHECK` bằng journal có fsync ngay sau khi lấy payload metrics-server và trước mọi kiểm tra. Nếu vượt trần, nó ghi `NODE_USAGE_CEILING_ABORT` với node, timestamp/window của nguồn, CPU/memory thô, allocatable, tỷ lệ, chiều vượt và ngưỡng trước khi raise. Mã này không sửa lại bằng chứng cũ và chưa được chạy workload.

## Phân bố tài nguyên đo được

13 Pod ứng dụng có UID ổn định trong các STATE_SAMPLE của từng lần chạy: 8 trên worker-2, 5 trên worker-1. Worker-2 mang frontend, currencyservice, adservice, cartservice, emailservice, paymentservice, productcatalogservice và redis-cart. Mỗi Pod có native Istio proxy 100m CPU, 128Mi memory request. Tổng request CPU ở baseline là 1.82 app-only và 3.12 full Pod; 11 Pod mỗi service một replica là 1.52 và 2.62. Các giá trị này là request, không phải CPU usage.

`node_analysis_summary.json` và `node_category_cpu_bounds.csv` giữ nguồn và cận counter. Prometheus hồi cứu có 32 chuỗi cAdvisor CPU cho mỗi exposure: 13 app, 13 Istio proxy, 6 container Pod khác. Tất cả 32 chuỗi có cận dựa trên timestamp scrape trước/sau cửa sổ exposure; không có counter reset trong bộ đã kiểm. Trên worker-2 của lần đầu, CPU core-seconds cận app là 331.930–340.609 và proxy 462.566–471.426; trong retry là 32.344–42.082 và 48.059–59.554. Đây là tích phân cgroup đo được, không phải tải CPU toàn node theo đúng cửa sổ 10 giây của metrics-server. Hai cgroup Pod khác trên worker-1/2 báo 0 CPU counter delta; điều đó không chứng minh CPU host/system bằng 0. Node-app có 4 cgroup Pod khác, CPU cận 18.966–19.699 core-seconds ở lần đầu và 1.578–2.347 ở retry. Host processes và phần ngoài cgroup không được đo độc lập, nên không tính phần dư `node - app - proxy` thành system CPU.

Metrics-server có 53 mẫu/node được chấp nhận ở lần đầu, 5 ở retry; 49 timestamp nguồn riêng biệt/node ở lần đầu (4 lần đọc lặp lại cùng mẫu). Khoảng cách timestamp nguồn riêng biệt 10–30 giây, median 15.5–20 giây tùy node; retry có 5 timestamp, khoảng cách 10–30 giây. Peak worker-2 **đã lưu** ở lần đầu là 2.697178/4 cores (67.43%) và memory 58.83% allocatable; retry là 2.269425/4 (56.74%) và memory 58.77%. Cả hai đều dưới trần 70% CPU/80% memory; mẫu gây abort chưa lưu không thể nội suy từ các peak này.

`node_category_memory_observed.csv` giữ tổng working set của các cgroup cùng category trên các điểm query-grid có đủ chuỗi và source age <=30 giây. Trên worker-2 ở lần đầu, app là 438.8–444.6 MB và proxy 462.5–468.6 MB trong các điểm được quan sát. Metrics-server đo toàn node khoảng 2.41 GB tại peak đã lưu. Hai nguồn có phạm vi và thời điểm đo khác nhau; không gán chênh lệch cho system/other memory. Số đo memory của từng cgroup nằm trong `first_pod_memory_series.csv` và `retry_pod_memory_series.csv`.

## Sửa export offline

`aligned_export.py` vẫn giữ cột CPU nearest-source cũ để đối chiếu nhưng thêm cận dưới/trên theo counter timestamp thực. Cận dưới dùng mẫu nằm trong cửa sổ, cận trên dùng mẫu bao ngoài cửa sổ; khi không có hai đầu bao thì để thiếu. Trong 264 cặp service-bin của lần đầu, 253 có cận app và proxy; retry 11/22. Các hàng endpoint chỉ chứa số operation của endpoint; session, inflight và chi phí Pod nằm ở hàng `ALL`. Endpoint set là hợp của endpoint có start hoặc completion trong bin. Re-export giữ 12.460/12.460 start và 12.455/12.455 completion giữa tổng và endpoint ở lần đầu; retry 1.734/1.734 và 1.732/1.732. Không cộng hàng `ALL` với hàng endpoint. Full Pod request cost hiện có CPU và memory lower/upper; boundary Pod lifetime không được điền giả.

## Ứng viên qualification tiếp theo

NHPP multiplier 0.25 cùng seed 220100 là một cách giảm một nửa intensity đã thử ở 0.5 mà giữ nguyên generator và hình dạng trace. Đây là lựa chọn vận hành để **đề xuất**, không phải mức đã chứng minh an toàn hay saturation. Trace có 1.565 session events và tổng `size` bản địa 7.781; đó không phải số HTTP operation chắc chắn. Event hash local và node-loadgen đều là `cfd5d22ff50f5ef370f798a561136b03b3043cf762e2ed3e4ff8feaf53287f33`; staged runner trả `TRACE_PASS`. Local trace file SHA-256 `bc1c39a3349bb82c157163e5c938d7d0e19c6383c97f6f89a8b0f282356d9efe`. Full trace identity khác nhau ở metadata rate giữa Python runtimes, vì vậy registration ghi riêng identity của file local và của generator trên node-loadgen. Thời gian đề xuất 900 giây + 120 giây drain, baseline và toàn bộ trần an toàn giữ nguyên, không scaling; authorization còn thiếu. Trước khi có thể chạy cần quyết định nghiên cứu về mức tải, kiểm tra lại môi trường/nguồn/timestamp và owner approval gắn đúng hash đăng ký. Không yêu cầu approval trong lượt này.

Giữ placement hiện tại giúp so sánh cùng miền triển khai nhưng worker-2 vẫn chứa 8 Pod và có nguy cơ đụng trần vận hành. Di chuyển Pod hoặc dùng phần cứng khác cần approval hạ tầng riêng, registration/baseline mới và được coi là miền môi trường khác. Không gộp hai miền thành một cặp causal hoặc suy đoán capacity từ trần 70%.

## Full Pod cho simulator tương lai và E74

`full_pod_accounting.py` nhận vector app/full request và các khoảng số Pod **vật lý**; nó tích phân app-only và full Pod CPU/memory request riêng, kể cả overlap lúc startup/drain. Không sửa biến `REQUEST`, quan sát, CPU demand/limit, reward weights, QoS, action hay training trong simulator lịch sử. Giao diện này là thành phần tái dùng cho một quyết định khoa học sau này, chưa gắn vào một thí nghiệm PPO.

Phép rescore E74 chỉ là counterfactual trên trajectory cố định dưới giả định sidecar 100m giống cấu hình hiện tại: `C_full=C_app+0.1*physical_replica_seconds`. 3.096 hàng review khớp đại số chính xác; 2.520 hàng thuộc các panel nonsealed được đối chiếu với archive E74 gốc, sai khác lớn nhất của CPU request cost 4.55e-13. Không mở source E72 trong archive; 576 hàng E72 được kiểm đại số từ CSV người dùng cung cấp. Trung bình tỷ lệ full/app cost 1.719506, trung bình thay đổi scalar return +0.032887 (range -0.532066 đến +0.288461). Giữ E48 legacy score và full Pod rescore cạnh nhau. Đây không phải đánh giá policy mới, không chứng minh mô hình vật lý tốt hơn và không biện minh long training.

## Giới hạn và bước quyết định

Mẫu abort chính xác và host-process attribution còn thiếu. Không có Q sạch, nên không nhận diện saturation, bottleneck nhân quả, action response hay node contention parameter. Ứng viên 0.25 cần researcher xem xét trước khi lập authorization mới; action-effect I/V vẫn chưa đăng ký. Mọi số liệu ở đây là phân tích evidence cũ và truy vấn Prometheus lịch sử read-only. Workload launches = 0, replica writes = 0 trong lượt này.
