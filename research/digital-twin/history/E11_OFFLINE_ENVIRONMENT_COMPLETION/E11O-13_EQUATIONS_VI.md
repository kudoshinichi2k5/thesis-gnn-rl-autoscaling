# Phương trình và đặc tả đề xuất
Giữ Discrete(21), dt điều khiển 30s, tích phân core 10s; cooldown 90s; warmup 180s; horizon 60 quyết định; physical pod budget 18 kể cả Redis. Không thay reward, GAT–GRU hoặc hyperparameter. Tham số 11 service nằm đầy đủ trong calibration JSON.
Capacity C=min_i((LIMIT_i-IDLE_i)*ready_i/WORK_i), đơn vị client-equivalent/s. A=rate*dt; completed=min(Q+A,C*dt); Q'=max(0,Q+A-completed). CPU_i=min(IDLE_i*ready_i+WORK_i*served,LIMIT_i*ready_i). Resource cost tích phân REQUEST·physical (core-second). UP tăng desired/physical, ready sau START; DOWN giảm desired/ready ngay, physical sau DRAIN. Redis cố định 1. Không coi timer là đo drain thực.
Latency proxy=qos_features·QCOEF + QUEUE_GAIN*1000*Q/C. Original dùng Q đầu khoảng; prototype dùng diện tích Q chính xác chia dt. Đây là sửa bias số học, không phải mô hình p95 request mới. Hàm positive excess QoS vẫn có xấp xỉ khi vượt deadline trong khoảng; cần giữ limitation này.
Reward chính xác:
```python
slo = (x['qos_loss'] + x['mean_backlog']) / BASE_OPS
cost = max(0.0, (x['cost'] / CONTROL_SECONDS - REQUEST.sum()) / REQUEST.sum())
churn = float(applied != 0) / 10.0
reward = -(SLO_WEIGHT * slo + COST_WEIGHT * cost + CHURN_WEIGHT * churn)
```
Weights: SLO=0.8, COST=0.2, CHURN=0.02; BASE_OPS=1134.0; deadline=1623.1597898351897 ms. Mean backlog (operations) cộng qos_loss (operations có trọng số excess) sau normalization; không phải deadline miss count thực. Discount .99 chỉ là sensitivity chẩn đoán, không tuyên bố gamma E09.
Observation: giữ candidate 225D=65 operational+40 forecast+120 causal history. Không có định nghĩa E09 đầy đủ trong repo để xác nhận từng feature. Không thay bằng checkpoint lịch sử. Completed RPS không đại diện offered load khi saturation; các feature phải có timestamp, metric age và missing handling, không lấy queue ẩn hoặc tương lai.
