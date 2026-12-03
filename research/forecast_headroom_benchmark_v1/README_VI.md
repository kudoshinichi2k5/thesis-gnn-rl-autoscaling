# Benchmark headroom dự báo V1

## Cách chạy

```powershell
python research/forecast_headroom_benchmark.py --horizon 600
```

Benchmark chạy 4 workload (`nhpp`, `mmpp`, `onoff`, `pareto`), 3 seed (`101, 202, 303`) và 4 chiến lược: `HOLD`, `REACTIVE`, `EWMA`, `ORACLE`. Mỗi nhóm dùng cùng `arrival_trace.csv`, cùng simulator parameters, action giới hạn `-1/0/+1`, cooldown 90 giây, tối đa 3 replica/service và ngân sách 17 pod.

`EWMA` chỉ dùng các exogenous event đã nhìn thấy. `ORACLE` chỉ đọc số event exogenous trong 30 giây tương lai. Các operation do `SessionWorkload` phát sinh sau response được dùng để đo client metrics, không được đưa vào forecast.

## Kết quả horizon 600 giây

| Chiến lược | p95 latency mô phỏng (ms) | Tỷ lệ vi phạm 300 ms | Throughput operation/s | Pod trung bình | Request chưa xong |
|---|---:|---:|---:|---:|---:|
| HOLD | 7895.51 | 0.9875 | 21.233 | 11.000 | 265.4 |
| REACTIVE | 4422.19 | 0.9882 | 22.149 | 12.556 | 158.0 |
| EWMA | 7890.35 | 0.9875 | 21.241 | 12.548 | 264.6 |
| ORACLE | 3983.04 | 0.9879 | 22.416 | 12.978 | 124.4 |

Paired difference so với HOLD: REACTIVE p95 `-3473.318 ms`, throughput `+0.9167 operation/s`, pod `+1.5562`; EWMA p95 `-5.1531 ms`, throughput `+0.0088`, pod `+1.5479`; ORACLE p95 `-3912.4686 ms`, throughput `+1.1836`, pod `+1.9785`.

Đây là chẩn đoán trên request-stage simulator, không phải bằng chứng SLO K3s hay lợi ích PPO. Xem `summary.json`, `results.csv` và `paired_differences.csv` để có toàn bộ từng family/seed.
