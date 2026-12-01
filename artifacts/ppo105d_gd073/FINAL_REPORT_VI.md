# GD073 — Báo cáo triển khai

## Đã thực hiện

- Xác minh đúng v6 TRAIN ZIP từ Downloads: SHA `2d7dff...3456b`, schema v6, 11 runs, 234 file hashes, không có sealed TEST.
- Xây coverage/identity reports từ dữ liệu raw v6 và D1 VALID riêng; không fit trên VALID.
- Sửa adapter v2 theo graph metadata thật: service order đặt `redis-cart` ở index 9, 10 controllable services dùng danh sách tên explicit, 15 edge identities versioned.
- Bắt buộc consecutive 10-second bins; cho phép `rps_in_delta` signed; boolean không thể tự cấp calibration approval.
- Thêm action-support report: TRAIN planned-only support và VALID missing action artifact.
- Chuẩn bị Option B contract, Kaggle retraining notebook, source hashes, project state và next action.

## Kết quả dữ liệu

TRAIN: 25,531/25,531 node rows; 26,335/34,815 edge rows; `redis-cart` service spans = 0; `cartservice -> redis-cart` edge rows = 0.

VALID `2d98c92cf406e07a4533`: node coverage 1.0; edge coverage `0.921327`; memory/network/node channels đầy đủ theo raw rows; sampled service rows không đầy đủ; `capacity_events.jsonl` không có.

TRAIN action schedule: 33 joint events, 22 up components, 11 down components. Đây là planned support, chưa phải causal effect.

## Quyết định

`NO_GO_FOR_PPO_105D`.

Option A không identifiable với evidence hiện tại. Chọn Option B ở mức versioned software contract, nhưng chưa đủ để train checkpoint mới hoặc PPO. Neural/PPO training chỉ được chạy Kaggle; không có local training và không mở sealed TEST.

## Blocker chính xác và hành động tiếp theo

1. Cần VALID action schedule/events có source hash để đánh giá action-response độc lập.
2. Cần runtime có `numpy`/PyTorch để tạo tensors có masks, fit TRAIN-only surrogate/scalers và evaluate VALID.
3. Cần dynamic caller-callee identity và calibrated memory/network/latency response; nếu không đạt thì giữ NO_GO và xin targeted measurement có approval.
4. Sau khi gate đạt, tạo checkpoint GAT-GRU v2 mới, cập nhật hash vào consolidated PPO notebook, chạy PREFLIGHT → 512-step Predictive SMOKE → multi-seed TRAIN/RESUME/EVALUATE.
