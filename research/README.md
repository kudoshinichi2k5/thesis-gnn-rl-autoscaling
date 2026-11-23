# Research workspace

Thư mục này chứa mã phân tích, protocol, bằng chứng dẫn xuất và các báo cáo trạng
thái của phần Digital Twin/PPO. Đây không phải nơi lưu raw dataset gốc hay notebook.

## Điểm vào

- `THESIS_STATUS.md`: trạng thái chuẩn hiện tại và các gate còn thiếu.
- `THESIS_RESEARCH_HANDOFF.md`: bàn giao bối cảnh và giới hạn claim.
- `RESEARCH_CONTEXT.md`: bối cảnh tái lập cho các nhánh phân tích.
- `p2/`, `p2b/`: audit TRAIN-only và structural review được giữ tách biệt.

## Quy ước tổ chức

- Script phân tích và đóng gói nghiên cứu đặt trực tiếp trong `research/` hoặc nhóm con
  có protocol riêng.
- Notebook đặt trong `notebooks/<chức-năng>/`; không đặt notebook tại repo root.
- Raw campaign thuộc `dataset/`; checkpoint và output model thuộc `artifacts/`.
- Tên file, checksum và provenance trong các manifest là bằng chứng. Không di chuyển hay
  đổi tên ZIP đầu vào trước khi cập nhật toàn bộ consumer và kiểm tra lại checksum.
- Output có thể sinh lại không được dùng thay cho raw evidence; sealed TEST vẫn giữ kín.
