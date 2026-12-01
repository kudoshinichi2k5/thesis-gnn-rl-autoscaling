# Measurement Required — một campaign tối thiểu để mở scientific PPO

Đây là blocker vật lý duy nhất còn lại; không giải quyết bằng JSON attestation hay tensor shape.

## Thiết kế một campaign

- Workload: một seed cố định, HPA disabled, một cặp matched `+1` và `HOLD`, sau đó một cặp `-1` nếu trạng thái có ít nhất 2 available replicas.
- Service: chọn `productcatalogservice` cho `+1/-1`; giữ các service khác không đổi.
- Action: ghi `proposed_action`, `translated_delta`, API request/response, Kubernetes desired/available và controller timestamp với uncertainty.
- Jaeger: trace sampling cố định; lưu sampled server spans và dynamic caller/callee identity cho 15 edge; query source và sampling config phải hash.
- Prometheus: lưu query text/hash cho CPU 40s rate, working-set memory gauge, network RX/TX 40s rate, request/error/latency series.
- Client: cùng seed/load trace, request IDs và client-facing p50/p95/error/completion; không dùng stage counter thay cho client request.
- Time: đồng bộ controller/loadgen/Prometheus/Jaeger; báo clock error bound. Bin right-aligned 10s, history 18 bins; action interval và interval-censored readiness giữ nguyên, không tạo exact ACK từ sampled bin.

## Artifact bắt buộc

`campaign_manifest.json`, `action_api_events.jsonl`, `k8s_replica_events.jsonl`, `prometheus_query_manifest.json`, `jaeger_spans.jsonl`, `client_requests.csv`, `node_metrics.csv`, `edge_metrics.csv`, `source_hashes.json`.

## Acceptance trước scientific gate

1. D1 TRAIN fit only; untouched D1 VALID evaluation.
2. Complete provenance/coverage for `18×11×10` and `18×15×3`; missingness retained, no unobserved zero.
3. Dynamic caller/callee identity, memory/network and edge latency are present for the declared action domain.
4. Desired→available trajectory, client p95/error and resource response are numerically aligned with action timestamps.
5. Forecast shift, uncertainty and out-of-support actions are computed from raw source-hashed paired data; no attestation-only PASS.

Không chạy campaign này trong session hiện tại vì live workload/replica/infrastructure mutation cần operator approval.

