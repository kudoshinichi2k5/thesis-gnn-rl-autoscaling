# session-v1-20261210 — phiên đối chứng cũ với PPO E80 (không còn dùng)

Phiên này so sánh HPA (`hpa/`) với controller GAT-GRU + **PPO E80** (`autoscaler/`, mode `gatgru-ppo`) trên trace `session-v1.json`. Từ 2026-12-11, mô hình triển khai đổi sang **E89** (hai nhánh: GAT-GRU + PPO và PPO reactive), nên kết quả ở đây **không dùng** trong bảng chính của luận văn. Thư mục được giữ lại để đối chiếu.

- `report/` sinh bằng phiên bản `evaluation/evaluate.ipynb` hai bộ điều khiển (commit `4466575`). Notebook hiện tại cần ba thư mục `hpa/`, `gatgru/`, `reactive/` nên không mở được phiên này.
- Hai phiên cách nhau khoảng 26 giờ; bằng chứng (`evidence/`) thu muộn, nên `controller.log` không phủ phiên `autoscaler`. Dùng `evidence/autoscaler/decision-log/`.
- `evidence/*/replica-managers.tsv` không có managedFields (collect-evidence.sh lúc đó thiếu `--show-managed-fields`); số lần controller PATCH lấy từ Decision Log.
