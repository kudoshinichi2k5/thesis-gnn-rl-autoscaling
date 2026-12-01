# Bản đồ nguồn và kế hoạch làm gọn research/

**Hiện trạng trước khi thêm bộ tài liệu:** 1,653 file, 988.49 MiB; 135 Markdown, 329 Python, 126 bytecode, 910 JSON/CSV/JSONL, 16 ZIP. Đây là kích thước file hiện diện, không phải dung lượng lịch sử Git.

## Đích: research/ là thư mục tài liệu

| Nhóm | Đích theo chức năng | Điều kiện trước khi dời hoặc bỏ |
| --- | --- | --- |
| Script và package Python đang có consumer | Mã phân tích sang `scripts/`; thư viện đã xác định sang vị trí mã tương ứng, không đổi tên import máy móc | Sửa đường dẫn tương đối, import, notebook và test cùng đợt. So kết quả offline trước/sau. |
| ZIP đầu vào, checkpoint, ledger và báo cáo máy đọc | Phân nhóm dưới `artifacts/` hoặc kho bằng chứng ngoài checkout | Kiểm kê đường dẫn và hash, xác minh lần tái lập còn đọc được. Không chỉnh manifest đã đóng băng. |
| Profile và đầu vào theo phiên bản | Giữ bản gốc tới khi có đường đọc thay thế đã kiểm thử | Hai profile bung sẵn khoảng 352 MiB cộng lại. Có bản trong ZIP, nhưng kiểm tra đường chạy thật còn vướng hệ số lấy mẫu, nên chưa đạt điều kiện bỏ. |
| Gói đã nghỉ, file sinh lại được | Kho phục hồi ngoài repo hoặc bỏ đúng danh sách đã duyệt | Chỉ coi file là bản trùng khi hash khớp nguồn chuẩn; bytecode trong gói bằng chứng đã khóa phải đối chiếu manifest, không xóa theo đuôi toàn bộ. |

Các kiểm tra vị trí đang dùng: [loader profile](profile_evidence.py), [test profile](../tests/test_empirical_profile_env.py), [test replay](../tests/test_factual_replay_validation.py), [test calibration](../tests/test_calibration_pipeline_package.py). Không nhầm bảng tổng hợp với dữ liệu thật; mục tiêu là chuyển nguồn đúng chỗ, không tạo thêm một bộ bản sao lớn trong Git.

## Kiểm kê theo thư mục

| Nhóm hiện tại | Số file | MiB |
| --- | ---: | ---: |
| `(file trực tiếp)` | 87 | 6.76 |
| `__pycache__` | 7 | 0.31 |
| `action_dynamics_candidate_v1` | 97 | 19.34 |
| `d3` | 14 | 0.68 |
| `development_intervention_analysis_v3` | 6 | 0.31 |
| `digital-twin` | 552 | 152.17 |
| `e42_offline_root_cause` | 10 | 0.50 |
| `e44_existing_intervention_slo` | 12 | 0.04 |
| `e46_calibration_ready` | 33 | 0.30 |
| `e46_r1_correction` | 27 | 0.07 |
| `e46_r1_final_package` | 42 | 0.36 |
| `empirical_profiles_v1` | 4 | 110.47 |
| `empirical_profiles_v2` | 3 | 242.98 |
| `expanded_dynamics_results_v2_analysis_results11` | 4 | 0.80 |
| `fixed_step_d1_train_v1` | 5 | 10.96 |
| `fixed_step_d1_train_v2` | 5 | 10.97 |
| `fixed_step_d1_train_v3` | 5 | 10.98 |
| `fixed_step_expanded_dev_v1` | 6 | 37.95 |
| `forecast_headroom_benchmark_v1` | 4 | 0.06 |
| `gatgru` | 7 | 0.02 |
| `gatgru_d1_candidate_training_v1` | 48 | 25.08 |
| `gatgru_d1_extended_horizon_v1` | 22 | 13.83 |
| `kaggle_packages` | 9 | 230.21 |
| `local-tools` | 4 | 0.02 |
| `m7-3` | 5 | 0.05 |
| `p2` | 23 | 0.16 |
| `p2b` | 2 | 0.02 |
| `performance_development_v1` | 2 | 2.09 |
| `performance_development_v2` | 4 | 2.40 |
| `ppo105d` | 3 | 0.02 |
| `ppo105d_gd068` | 1 | 0.01 |
| `ppo105d_next` | 1 | 0.00 |
| `ppo105d_v2` | 11 | 0.07 |
| `r30_physical_qualification` | 310 | 27.98 |
| `r31_env_metrics_campaign` | 210 | 40.66 |
| `r31_env_training_handoff` | 5 | 0.07 |
| `r34_observability_contract` | 4 | 0.04 |
| `r35_env_targeted_gap_handoff` | 11 | 0.25 |
| `r35_lifecycle_offline_readiness` | 12 | 0.09 |
| `simulator_replay_diagnostic_v1` | 2 | 0.02 |
| `simulator_replay_diagnostic_v2` | 3 | 0.03 |
| `task2_train_evaluation` | 8 | 0.01 |
| `thesis_dynamics_development_v1` | 13 | 38.39 |
| `transition_inflight_evidence` | 6 | 0.97 |
| `v10_environment_repair` | 4 | 0.01 |

## Thứ tự thực hiện

1. Tách các thư mục đã xác minh là dữ liệu đầu ra lịch sử khỏi script đang chạy; lập bảng nguồn → đích và phương án phục hồi.
2. Làm một thay đổi nhỏ cho mỗi nhóm có consumer. So hash đối với bằng chứng và so kết quả/fixture đối với pipeline.
3. Chỉ bỏ bản dư sau khi xác minh và duyệt phạm vi. Không stage, rewrite lịch sử Git hay coi việc dọn này là cơ sở chạy live.
