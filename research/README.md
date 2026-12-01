# Research workspace

Thư mục này chứa mã phân tích, protocol, bằng chứng dẫn xuất và các báo cáo trạng
thái của phần Digital Twin/PPO. Đây không phải nơi lưu raw dataset gốc hay notebook.

## Điểm vào

- [R34 observability contract](r34_observability_contract/MEASUREMENT_CONTRACT.md): nguồn, query, đơn vị, độ trễ và giới hạn đo offered demand, completed throughput, in-flight, lỗi và CPU throttling; [coverage lịch sử](r34_observability_contract/COVERAGE_EVIDENCE.json). Đây là audit offline, không xác nhận trạng thái cluster hiện tại.
- [R35 targeted gap handoff](r35_env_targeted_gap_handoff/SOURCE_MAP.md): source D1 đúng phiên bản đã chạy, [coverage 10 service × UP/DOWN](r35_env_targeted_gap_handoff/COVERAGE.csv), [phần thiếu](r35_env_targeted_gap_handoff/MISSING.md) và [đề xuất đang NO-GO](r35_env_targeted_gap_handoff/PLAN_OR_NO_GO.md). D1 Deployment Ready/total không chứng minh Pod termination; excerpt chỉ lấy sự kiện gốc liên quan, không lặp raw archive.
- [R31 campaign status](r31_env_metrics_campaign/CAMPAIGN_STATUS.md): HOLD giữ FAILED/NO-GO, frontend UP giữ FAILED/SAFETY_CENSORED; không có full-window action effect được chấp nhận.

- `THESIS_STATUS.md`: nhật ký các milestone và gate lịch sử; một số đường dẫn notebook trong đó không còn tồn tại trong worktree.
- `THESIS_RESEARCH_HANDOFF.md`: bàn giao bối cảnh và giới hạn claim.
- `RESEARCH_CONTEXT.md`: bối cảnh tái lập cho các nhánh phân tích.
- `p2/`, `p2b/`: audit TRAIN-only và structural review được giữ tách biệt.
- `d3/`: protocol và phân tích intervention D3.
- `e42_offline_root_cause/`, `e44_existing_intervention_slo/`, `e46_calibration_ready/`, `e46_r1_correction/`, `e46_r1_final_package/`: các nhánh phân tích và evidence theo phiên; đọc README hoặc manifest trong từng gói để xác định phạm vi.
- `kaggle_packages/`: các package đầu vào theo phiên bản; xác minh manifest và hash trước khi sử dụng.
- `d3/backups/`: các bản `.bak` D3 được gom lại; source và test đang dùng vẫn ở vị trí gốc.
- [Kho kết quả E74](../docs/research-history/e74-archive.md): kết quả E74 offline; đọc manifest/ledger trong archive để phân biệt E74 Predictive với E63 Control, vì cả hai dùng label nội bộ `PREDICTIVE_PPO`.

## Quy ước tổ chức

- Script phân tích và đóng gói nghiên cứu đặt trực tiếp trong `research/` hoặc nhóm con
  có protocol riêng.
- Notebook chính nên đặt trong `notebooks/<chức-năng>/`. Một số notebook và gói bằng chứng lịch sử vẫn ở repo root; giữ nguyên đường dẫn đến khi kiểm tra consumer và manifest.
- Raw campaign thuộc `dataset/`; checkpoint và output model thuộc `artifacts/`.
- Tên file, checksum và provenance trong các manifest là bằng chứng. Không di chuyển hay
  đổi tên ZIP đầu vào trước khi cập nhật toàn bộ consumer và kiểm tra lại checksum.
- Output có thể sinh lại không được dùng thay cho raw evidence; sealed TEST vẫn giữ kín.
