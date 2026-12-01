# Phương trình và tham số môi trường V4.2 Mixed Initial

## Định danh nguồn

- Notebook hiện hành: `notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`
- SHA-256: `86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec`
- Mã lõi: cell 13, `ReducedCore`; wrapper/evaluation: cell 15.
- Phạm vi: mô phỏng reduced-order phục vụ RL; không phải Digital Twin đã được xác nhận.

## Động lực học workload và backlog

Với bin thời gian `dt`, demand work là `arrival_rate * base_ops * dt`. Công suất tức thời được lấy từ nút nghẽn:

`mu = min_i(((LIMIT_i - IDLE_i) * ready_i) / WORK_i)`

`completed = min(backlog + arrival_rate * base_ops * dt, mu * dt)`

`backlog_next = max(0, backlog + arrival_rate * base_ops * dt - completed)`

Do đó, conservation là bất biến nội tại của mô hình. Đây là work-equivalent fluid approximation, không phải request-level queue, fan-out hay HTTP error model.

## Lifecycle và action

- Action space: `Discrete(21)`: HOLD, UP/DOWN một service trong 10 service.
- Mỗi decision window dài 30 giây; cooldown và ngân sách được kiểm tra bằng mask.
- UP: physical replica tăng trước, ready tăng sau startup delay.
- DOWN: ready giảm trước, physical replica giảm sau drain delay.
- Initial state có các chế độ recorded, minimum và mixed; minimum là chẩn đoán tổng hợp.

## Observation, reward và calibration

- Reactive observation: 65 chiều.
- Predictive observation: 105 chiều, gồm telemetry tổng hợp và forecast; backlog/capacity lõi không phải feature quan sát trực tiếp.
- `PersistencePPOEnv` hiện hành là wrapper đối chứng riêng trong cell 15.
- Reward gồm QoS proxy, backlog penalty, CPU/request cost và churn; `http_error_rate` hiện không có dữ liệu nên không được coi là metric đã đo.
- Deadline calibration trong notebook là `1623.1597898351897 ms`; phải coi là tham số calibration-domain, không phải SLO Kubernetes phổ quát.
- Các tham số capacity, startup, drain, queue/latency và `base_ops` được lấy từ calibration lưu trong frozen inputs. Không tự ý thay đổi trong handoff.

## Diễn giải hợp lệ

Các assert conservation, mask, lifecycle và reward residual hỗ trợ verification của implementation. Chúng không tự chứng minh causal action fidelity, request-level latency, HTTP errors, hay khả năng triển khai cluster. Những điểm chưa được đo phải giữ là `PARTIAL`, `UNIDENTIFIABLE` hoặc `EXTERNALLY BLOCKED`.
