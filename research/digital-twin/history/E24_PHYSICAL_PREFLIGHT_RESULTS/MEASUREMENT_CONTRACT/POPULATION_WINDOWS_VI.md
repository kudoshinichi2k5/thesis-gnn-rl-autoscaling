# E23-M01 — population và window đã sửa

`measurement.py ingest` nhận `measurement_start`, `measurement_end`, `arrival_stop`, `drain_end`. Request-start cohort là `measurement_start <= t_start < arrival_stop`. Completion throughput dùng successful HTTP completions với thời điểm kết thúc trong measurement interval; delayed completions của cohort được theo dõi tới drain-end. `censored_count` chỉ đếm request cohort chưa kết thúc hoặc có censor marker khi drain kết thúc. Request ngoài cohort không bị trộn vào latency/error cohort.

Cross-source checks: request/session IDs unique; request session tồn tại khi trường `session_id` có mặt; t_end không trước t_start; latency không âm; driver exception/recorder error; terminal `requests_started` bằng số raw request rows và terminal `requests_completed` bằng số rows có t_end; từng in-flight sample thỏa starts-completed=inflight; dropped sessions, scheduler lag, concurrency cap, stale/absent telemetry được ghi violations. HTTP responses 4xx/5xx và transport errors vẫn là scientific outcome; `failed_count` của analyzer là acquisition/execution failure sau quality gate.

Các bin không phải replicate độc lập. `throughput` có đơn vị HTTP operations/s; không quy đổi sang `client-equivalent/s` nếu thiếu conversion factor có hash, uncertainty và cùng trace/window/config. Missing không thay bằng zero.
