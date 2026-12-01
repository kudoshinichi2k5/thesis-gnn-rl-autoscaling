# GD071 — Báo cáo cuối

## Đã triển khai

- Thêm `REACTIVE_ENGINEERING_SMOKE` vào notebook 105D hiện tại, không tạo policy track mới.
- Smoke dùng chính `BoutiquePPOEnv` 65D, `MaskablePPO`, action mask 30-bit và cùng dynamics/reward hiện có.
- Mode yêu cầu đúng 512 transitions, weight update, finite reward, invalid-action count và ZIP export; artifact mang nhãn `research_only`.
- Primary 105D vẫn giữ các mode `PREFLIGHT/SMOKE/TRAIN/RESUME/EVALUATE` và scientific gate fail-closed.

## Trạng thái khoa học

- `REACTIVE_ENGINEERING_SMOKE_KAGGLE_READY`: **true, chưa thực thi**.
- `PREDICTIVE_105D_SCIENTIFIC_GO`: **false**.
- Lý do cụ thể: chưa có sampled Jaeger-equivalent service/edge observation action-conditioned với dynamic parent/callee identity; memory/network response cũng chưa được định danh. Đây không phải thiếu một scalar sampling factor.

## Blocker vận hành

Notebook hiện yêu cầu package `d1_train_only_v6_replay`, nhưng file này không có trong workspace hiện tại. Không dùng v4/v5 thay thế vì sẽ phá source integrity.
