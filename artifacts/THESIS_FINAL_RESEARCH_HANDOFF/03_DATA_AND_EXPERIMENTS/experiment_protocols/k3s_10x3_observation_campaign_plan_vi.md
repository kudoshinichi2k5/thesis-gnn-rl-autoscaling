# Kế hoạch bằng chứng K3s tối thiểu cho contract GAT–GRU 10+3

## Mục tiêu

Tạo một campaign D1 TRAIN/VALID có thể chứng minh observation parity cho
`[18,11,10]` và `[18,15,3]`. Không dùng dữ liệu TEST, không fit trên VALID,
không thay đổi simulator, reward hoặc semantics action.

## Instrumentation bắt buộc

1. **Ingress/exogenous counter**: node-loadgen ghi `event_id`, `t_emit`,
   `operation_id` và `trace_id` (nếu có) cho từng request/session được phát ra.
   Counter phải là số event đã phát trong quá khứ; controller không được đọc
   future schedule.
2. **RPC identity**: instrument client call tại caller với
   `rpc_id`, `trace_id`, `caller`, `callee`, `t_start`, `t_end`, `status`.
   Chỉ các bản ghi có đủ caller/callee mới được đưa vào 15 edge counters.
3. **Resource snapshot**: ghi cùng timestamp cho service/pod
   `cpu_cores` (Prometheus 40-second rate), `mem_bytes`, `net_rx_bps`,
   `net_tx_bps`, `ready_replicas`, `desired_replicas` và pod readiness events.
4. **Latency**: ghi service và edge latency từ cùng RPC identity; Jaeger sampled
   spans chỉ là nguồn đối chiếu, không được mở rộng thành full RPS bằng giả định
   sampling fraction.

## Quy tắc cửa sổ

- Chốt bin causal 10 giây theo event timestamp, không theo thời điểm đọc.
- Chỉ phát hành bin khi đã qua right boundary và collection watermark.
- CPU giữ đúng ngữ nghĩa rate 40 giây; READY dùng replica đang available.
- Mỗi row phải có source, unit, timestamp interval, coverage và hash.
- Thiếu bất kỳ kênh nào thì giữ `None` và fail closed; không dùng zero sentinel.

## Acceptance gate

TRAIN dùng để calibrate observation model; VALID độc lập để kiểm tra:

- coverage >= 99% cho node/edge rows và không có caller/callee thiếu;
- timestamp skew <= 1 giây sau khi chuẩn hóa clock;
- CPU/READY parity báo cáo MAE và lỗi theo stable/post-scaling windows;
- edge count/latency chỉ so sánh trên các RPC identity đã quan sát;
- frozen checkpoint inference chạy được trên toàn bộ 18 history rows mà không
  có missing value, leakage hoặc unit conversion không được khai báo;
- output deviation +30/+60 giây được đo trên TRAIN và VALID.

Chỉ khi mọi điều kiện trên đạt mới mở `ppo_105d_training_authorized=true`.
