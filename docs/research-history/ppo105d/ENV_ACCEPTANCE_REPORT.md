# ENV acceptance report — PPO 105D

Ngày 24/11/2026, file train RL chính đã được xác nhận và chỉnh trực tiếp:

`notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb`

Đây là entrypoint duy nhất cho track frozen GAT–GRU 10+3 → MaskablePPO 105D. Notebook hiện có các mode `PREFLIGHT`, `SMOKE`, `TRAIN`, `RESUME`, `EVALUATE`; 89D và reactive 65D vẫn là nhánh phụ/comparator.

## Trạng thái

- Software/notebook readiness: **READY FOR KAGGLE PREFLIGHT**.
- Scientific 105D sensor readiness: **NO_GO**. Chưa có parity độc lập cho sampled Jaeger service/edge spans, dynamic caller-callee edges, memory/network lineage.
- Action-response fidelity: **LIMITED/UNCERTAIN**. Readiness phải theo lifecycle action → container start → probe floor → Ready; 60 giây là lower bound, 69.2 giây không phải fitted delay.
- Local/WSL/Kubernetes PPO training: **NOT RUN**.
- Sealed D1 TEST, checkpoint và evidence cũ: **không sửa**.

## Kiểm tra đã thực hiện

- Kiểm tra tĩnh notebook 105D và contract 105D/89D.
- Regression lifecycle readiness: PASS bằng standard-library direct invocation.
- `pytest`: BLOCKED vì môi trường Python hiện tại chưa có module `pytest`; không ghi nhận là PASS.

## Kaggle handoff

Chạy `RUN_MODE='PREFLIGHT'` trước. Chỉ chạy `SMOKE` 512 bước khi scientific input gate thật sự PASS. Khi có checkpoint PPO hợp lệ, dùng `RUN_MODE='RESUME'` và attach ZIP kết quả trước đó. Không dùng 89D sensor cho notebook 105D và không chạy `.learn()` local.

## Tiến độ GĐ05/GĐ06/GĐ07

- **GĐ05 — PASS có điều kiện:** notebook chính, contract 105D, mode RESUME, fingerprint và source gate tồn tại; Kaggle package v4 chưa được xác nhận live trong workspace.
- **GĐ06 — PASS phần software / NO_GO phần measurement:** 5/5 behavioral fixture tests PASS; observer 13 kênh vẫn không đủ equivalence D1 TRAIN/VALID.
- **GĐ07 — BLOCKED:** chưa có cluster resource snapshot và chưa được phép mở scientific gate; chỉ được làm targeted observer instrumentation.
