# GD073 — Bằng chứng action-response

## D1 TRAIN

Đã xác minh từ `capacity_events.jsonl` trong ZIP v6:

- 11 runs TRAIN, 33 joint intervention events.
- Component-level planned support: 22 tăng replica, 11 giảm replica, 297 HOLD components.
- Các event có thể dùng để ghép timestamp với CPU 40s, replica/ready và request/latency windows.

Đây mới là action schedule/intervention support. Report không gọi các thay đổi trước/sau là causal effect; chưa fit surrogate vì môi trường Python hiện tại thiếu `numpy` và việc fit phải thực hiện trong Kaggle/verified runtime với tensors/masks đã xây dựng.

## D1 VALID

Run `2d98c92cf406e07a4533` có `meta.json` ghi `split=validation`, node grid đầy đủ và edge coverage 0.921327. Raw VALID evidence hiện không có `capacity_events.jsonl`, vì vậy không thể xác định action timestamp/support cho VALID. Không được dùng nó để đánh giá action-conditioned response.

## Quyết định

`ACTION_RESPONSE_GO = false`.

Artifact tối thiểu còn thiếu: action schedule/events có source hash trên VALID và một runtime có `numpy` để fit TRAIN-only surrogate, sau đó đánh giá đúng action support trên VALID. Với MultiDiscrete 10 service, phải log proposed/applied joint action và kiểm tra aggregate capacity; per-component mask không đủ.
