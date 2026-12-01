# Artifact lớn giữ ngoài ZIP

Các file dưới đây không được nhân bản vào handoff để tránh phình repository/ZIP. Chúng vẫn nằm ở đường dẫn canonical trong repository và phải được xác minh bằng SHA256 trước khi tái lập.

| Canonical path | Bytes | SHA256 | Vai trò |
|---|---:|---|---|
| `dataset/` | — | directory; dùng `dataset/splits.json` và raw manifests | D0/D1/D2/D3 raw datasets; không sao chép và không mở sealed TEST |
| `research/kaggle_packages/d1_train_only_v5_replay.zip` | 65517933 | `5752d1a71ff7b5e2c1b62b9f3a27b079e396985b378d7866b3d155d61de08996` | package source replay mới nhất; dùng khi package v5 được chọn rõ ràng |
| `research/kaggle_packages/d1_train_only_v4_replay.zip` | 56839284 | `fbc21aba78acbce82ed130a388d4571a747437cc746032ec8124cd885040ab3e` | package được các handoff/test PPO hiện tại tham chiếu |
| `results (10).zip` | 23211677 | `155fe36bdf49d51161f650becf8eb96492b2cd46e79075ebf0427bdf518a2526` | historical result archive được giữ để provenance |
| `artifacts/d3/B7_11001/B7_11001_EVIDENCE_20261124.tar.gz` | 16006993 | `71091b50a3102723f06a0b59325fa8b548e8863b8b6b2660f12d718da8637a3b` | raw D3 B7_11001 evidence; bản nén tóm tắt đã được đưa vào handoff |
| `GATGRU_10X3_CALIBRATION_EVIDENCE/checkpoint/final_gatgru_finetuned.pt` | 515786 | `7ea7cab1c1634278dd2c1f4cc07985e9e54993231daadf060318ec8c18feac5c` | frozen GAT–GRU checkpoint canonical |

SHA256 và byte size của các file lớn được ghi trong `SOURCE_HASHES.json` của handoff khi file có bản sao trong gói; các file external được kiểm tra lại trong bước audit cuối.
