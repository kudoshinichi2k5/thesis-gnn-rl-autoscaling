# E24-PATCH

`campaign_executor.py`: giữ `active_arm` khi workload launch; receipt kiểm tra `end_epoch=start+duration`, drain seconds và gọi ingest với steady/measurement/arrival-stop/drain windows. Không còn truy cập `receipt['failed_count']` trước khi ingestion tạo trường này.

`measurement.py`: throughput dùng completion window `[measurement_start,measurement_end)`, latency/error dùng request-start cohort quan sát tới drain-end; delayed completions không bị đưa vào throughput window; right censoring và missingness vẫn ghi riêng. Window ordering yêu cầu warmup < measurement < arrival-stop <= drain.

Không sửa simulator, reward, PPO, GAT–GRU, action space hay capacity registry.
