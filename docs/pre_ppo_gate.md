# Pre-PPO gate và trạng thái nghiên cứu hiện tại

**Cập nhật:** 14/11/2026

**Nguồn thực thi chính:** `notebooks/rl/train_ppo_kaggle.ipynb`

**Trạng thái:** **NO-GO cho huấn luyện PPO chính thức và triển khai K3s**

P2 `new_pilot` mới chỉ là preparation: runner/collector có dry-run, provenance và
budget/HPA preflight, nhưng execution vẫn fail-closed vì snapshot/restore và interrupted-run
recovery chưa hoàn thiện. Không gọi READY hoặc READINESS PASS; không chạy K3s/Locust và không
mở sealed TEST trong bước chuẩn bị này.

Tài liệu này là điểm vào duy nhất để kiểm tra trạng thái trước PPO. Chi tiết về thu thập
dữ liệu và protocol cluster vẫn nằm trong `docs/campaign_readiness.md`. Khi tài liệu cũ,
ZIP kết quả hoặc output notebook mâu thuẫn với mã hiện tại, ưu tiên mã, artifact có hash
và kết quả chạy có provenance rõ ràng; không tự hạ gate để tạo kết quả PASS.

## 1. Kết luận hiện tại

Notebook v11.9 chạy ở chế độ `V11_PPO_MODE='audit'` và khóa cứng đường huấn luyện PPO.
Kết quả gần nhất được ghi trong notebook là **14/17 scientific gates PASS**. Ba gate chưa
đạt là:

1. `conditional_rollout_skill`;
2. `conditional_rollout_slo_calibration`;
3. `randomized_intervention_evidence`.

`AUTO_GATES_PASS` phải là `true` cho toàn bộ gate, sau đó vẫn cần review độ tin cậy của
Grey-box Twin. `TWIN_APPROVED` hiện giữ `false`; sealed TEST chưa được mở. Không diễn giải
conditional replay dùng READY quan sát được như một autonomous rollout hoặc bằng chứng
policy có thể chuyển sang K3s.

## 2. Bằng chứng đã có

### P2 — chẩn đoán TRAIN-only

- 11 TRAIN run / 2320 tick; 33 action D1 và 12 action từ Pilot.
- Snapshot availability 99,5%, nhưng vẫn cần kiểm tra freshness/clock trước triển khai.
- Không đọc raw VALIDATION/TEST và không fit tham số.
- Spearman theo run của ON/OFF server-p95 với RPS hiện tại là 0,294; các lag 10/20/30/60
  giây lần lượt là 0,115 / -0,010 / 0,028 / 0,038. Đây là liên hệ chẩn đoán, không phải
  quan hệ nhân quả hay bằng chứng mô hình mới cải thiện SLO.

Nguồn tái lập: `research/p2/p2_train_only_diagnostics.py` và
`research/p2/p2_train_only_review/P2_READ_ME_FIRST.md`.

### P2B — kiểm tra structural v11.9.1

Kiểm tra cục bộ trên `notebooks/rl/train_ppo_v11_9_1_P2B_STRUCTURAL_FIX.ipynb`
đạt 5/5 unit contract,
tìm đủ 11/11 TRAIN run và không có initial READY state cần review. Kết quả này chỉ xác nhận
contract cấu trúc và temporal initialization; không chứng nhận fidelity của Twin và không
cho phép PPO.

Các rủi ro còn lại:

- joint action có thể phụ thuộc thứ tự khi tổng Pod chạm budget 17;
- scale-down loại READY ngay, trong khi request draining thực chưa được mô hình hóa;
- throughput cao quan sát được chưa chứng minh physical saturation;
- LOF trên synthetic history chưa phải epistemic uncertainty thực.

Nguồn tái lập: `research/p2b/p2b_local_structural_tests.py` và
`research/p2b/P2B_LOCAL_NEXT_STEPS.md`.

## 3. Artifact được giữ

Các raw evidence sau vẫn là đầu vào hoặc provenance được notebook tham chiếu và không phải
file tạm:

- `system_id_pilot_v2_analysis.zip`;
- `pilot_v2_client_raw.zip`;
- `pilot_v2_tracing_raw.zip`;
- `pilot_v2_restore_evidence.zip`;
- `v11_focus_evidence.zip`;
- `results (8).zip`.

Notebook structural-fix trong `notebooks/rl/` được giữ riêng cho tới khi thay đổi của nó
được review và merge có chủ đích vào notebook chính. Không xóa hoặc đổi tên chỉ vì
đây là bản thứ hai.

## 4. Điều kiện trước khi mở PPO

1. Sửa và đánh giá frozen ON/OFF latency candidate theo TRAIN grouped cross-validation,
   giữ nguyên threshold và không dùng VALIDATION để fit/chọn hyperparameter.
2. Thu independent randomized interventions đúng service, action và workload cần suy luận;
   audit support, timing và intervention integrity trước khi gán causal claim.
3. Chạy paired validation một lần với candidate đã freeze; báo cáo cả failure và uncertainty.
4. Chứng minh autonomous rollout không dùng future/observed READY làm oracle input.
5. Sửa hoặc ràng buộc semantics joint action ở budget 17 và mô hình scale-down draining.
6. Chỉ khi 17/17 gate đạt mới thực hiện manual credibility review. Việc sửa một mode flag
   không phải authorization để train PPO, mở sealed TEST hoặc triển khai policy.

## 5. Quy tắc báo cáo

- Pilot là development calibration evidence, không phải independent holdout.
- Grey-box Twin kết hợp cấu trúc có thể diễn giải với tham số học từ dữ liệu; kết quả mô
  phỏng không tự trở thành hiệu quả thật trên K3s.
- Gate PASS cấu trúc, unit test hoặc data integrity không thay thế model-fidelity gate.
- Nếu thiếu dữ liệu, kết luận fail-closed và ghi rõ evidence gap; không điền số giả định để
  hoàn thiện báo cáo.
