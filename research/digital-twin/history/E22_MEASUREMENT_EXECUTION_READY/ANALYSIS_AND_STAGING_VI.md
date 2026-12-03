# E22 — phân tích fail-closed và campaign theo giai đoạn

Đã đọc CURRENT STATE Master R7 và reconciliation ngày 27/11/2026. Không dùng E21 reconstructed registry thay E19. Không đổi ensemble, reward, action, observation hoặc PPO; E20 exact quadrature giữ nguyên. Không truy cập live trong tác vụ này.

## Schema và custody

`SOURCE/factorial_analysis.py` nhận JSON list mỗi attempt. Các trường bắt buộc: block_id, family, seed, load_level, arm_id, attempt_id, retry_of, selected, status, authorized, quality_pass, trace_hash, initial_state_hash, frontend, currencyservice, censored_count, failed_count, metrics. Metrics gồm throughput, p95_ms, error_fraction. `failed_count` là lỗi acquisition/execution, **không phải số HTTP errors**; HTTP error vẫn được ghi error_fraction, không xóa request lỗi khỏi population. Initial_state_hash là fingerprint baseline **ngoài frontend/currency** cộng cấu hình resource/placement cần giữ cố định, không hash hai replica treatment.

Duplicate attempt_id hoặc hai arm cùng cấu hình bị từ chối. Retry cần chuỗi tuyến tính, root duy nhất, predecessor tồn tại đúng arm, selected là terminal duy nhất. Mỗi attempt bị loại cần exclusion_reason và retry_authorization_id. Không được bỏ một attempt COMPLETED/quality_pass để chọn lần có kết quả đẹp hơn. Mọi attempt giữ lại trong input custody; không silent overwrite. Selected unauthorized/failed/incomplete, nonfinite, thiếu arm, hash mismatch, initial mismatch, censored hoặc acquisition failed đều fail closed. Censoring phải phân tích riêng, không nhập cùng complete-case factorial và giả định không bias.

API `analyze(rows)` trả effects theo block, main effects conditional và interaction y22-y21-y12+y11. Uncertainty bootstrap theo seed trong từng family/load; các block cùng seed được gộp trước, không coi load levels là replicate. Với dưới ba seed chỉ báo mean/range và CI=null, không tuyên bố population CI. Ba seed trở lên CI bootstrap vẫn là exploratory và có giới hạn sample nhỏ. Test synthetic không phải evidence thật.

## Staging và điều kiện mở rộng

`prepare_registration.py` đăng ký tối đa 32 arm, nhưng không mở tất cả để chạy tự động. QUALIFICATION: mỗi family seed đầu tại multiplier .5, đủ bốn cấu hình; BRACKET_QUALIFICATION: cùng seed tại 1.0 chỉ sau quality/safety pass và phê duyệt phù hợp; REPLICATION: seed thứ hai trên các mức đã qualification. 32×900s=8h chỉ là ceiling trước overhead, không ngân sách đã phê duyệt. Chưa đủ CI độc lập; thêm seed được đăng ký trước nếu interaction bất ổn hoặc gần ngưỡng thực tiễn. Giữ mọi arm thất bại/censored trong registry.

Designed mean RPS NHPP 21/42, Pareto 10.1422/20.2845 của trace E21 là thông số thiết kế, không actual offered HTTP operations hay client-equivalent capacity. Native open session arrivals dẫn đến causal request progression; đo riêng scheduled/started/dropped sessions, lag, HTTP starts/completions/inflight và end-window censoring. Không tự nâng multiplier để cố đạt plateau. Qualification chỉ thành công khi không miss arrivals, lag≤100ms, không client concurrency cap bind, clocks≤100ms, trace hash matching và telemetry complete. Nếu không đạt, loại khỏi factorial causal inference và sửa measurement path trước.

Plateau chỉ là candidate khi offered tăng≥20% còn completions tăng≤5% kèm queue/inflight/latency tăng, lặp lại across seeds; CPU/throttling và endpoint composition đối chiếu để loại client bottleneck. Nếu cả hai mức dưới tải, kết luận NOT_BRACKETED, không estimate saturation. Nếu safety dừng, báo censored upper operating envelope, không dùng như steady capacity. Tăng mức ngoài envelope cần manifest mới và explicit authorization.

Manifest sinh offline cố ý để context/namespace/server/baseline/capacity proof/workload command=null và live_authorized=false. Vì vậy không thể xem registration là authorization. Khi operator điền cấu hình đã xác minh, fingerprint/manifest hash phải tính lại và approval phải ràng buộc hash mới. Random arm order cố định trong từng block; không reorder theo observed return.

## Lệnh offline

```text
python SOURCE/prepare_registration.py --out REGISTRATION
python -m unittest discover -s TESTS -p test_analysis.py -v
python SOURCE/factorial_analysis.py --input arm_attempts.json --manifest REGISTRATION/manifest.json --out factorial_effects.json
```

Protocol live và rollback do campaign executor cung cấp: preserve baseline UID/resources, stop exact workload process, restore guarded replicas, verify no pending/terminating and readiness; trạng thái unknown khóa campaign. Không chạy lệnh live trong E22 offline.

CLI bắt buộc manifest đã khóa baseline; đối chiếu từng arm với registered hash/family/seed/load/config. API cho synthetic tests có thể bỏ manifest nhưng output registry_bound=false, không dùng như kết quả scientific ingestion. Trace hash cùng sai ở bốn arm vẫn bị chặn khi đối chiếu registry.
