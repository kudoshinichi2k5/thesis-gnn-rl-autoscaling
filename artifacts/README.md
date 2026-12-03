# Model artifacts

Thư mục này chứa checkpoint, prediction, metrics, tuning history và handoff contract theo model:

```text
artifacts/
├── gatgru/
├── gatlstm/
├── lstm/
├── gru/
└── comparison/
```

Artifact GAT-GRU bàn giao cho RL nằm tại `gatgru/v05_selected_features_final/`. Binary `.pt/.npz` nên được quản lý bằng Git LFS hoặc GitHub Release nếu không commit bằng Git thường; checksum nằm trong `handoff_manifest.json`.

`gatgru/d1_finetuned_candidate/final_gatgru_finetuned.pt` là candidate D1 fine-tuned
được V10 preflight nạp theo SHA-256 cố định. Candidate này chưa có đánh giá độc lập,
không thay thế artifact v05 trong handoff/deployment manifest và chưa được duyệt làm
model chính thức. Xem [báo cáo V10](../docs/V10_ENV_REPAIR_REPORT_VI.md).

Không ghi output training vào `notebooks/` hoặc `dataset/raw/`.

`repo_snapshots/tree.txt` là ảnh chụp cấu trúc thư mục được chuyển khỏi repo root. Đây là file sinh ra, không phải danh mục hiện hành; dùng cây file thực tế để kiểm tra đường dẫn.
