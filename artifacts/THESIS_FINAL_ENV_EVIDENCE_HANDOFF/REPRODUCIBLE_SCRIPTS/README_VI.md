# Scripts tái lập

Các script trong thư mục này phục vụ kiểm tra độc lập, kiểm tra hash notebook, diagnostic reward/action và sinh trace/protocol. Chạy từ repository root bằng Python môi trường hiện hành.

Kiểm tra cú pháp:

`python -m py_compile artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/REPRODUCIBLE_SCRIPTS/*.py`

Kiểm tra protocol lock và trace manifest:

`python artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/REPRODUCIBLE_SCRIPTS/evaluate_independent.py --help`

Không script nào trong handoff được phép load sealed TEST, train PPO/GAT-GRU, tạo workload hoặc mutate Kubernetes. Nếu một script yêu cầu các quyền đó, phải dừng ở preflight.
