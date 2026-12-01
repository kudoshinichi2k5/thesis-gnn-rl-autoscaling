# E44 — Audit SLO action-response offline trên intervention/control hiện hữu

## Quyết định

**NO_ACTIONABLE_CORRECTION** đối với phản ứng SLO của E26. E44 đã tính lại operation-start cohort ở ngưỡng 500 ms, lỗi, unresolved operations và chi phí tài nguyên mô tả cho các arm hiện có; kết quả không đủ nhận diện một correction môi trường cụ thể. Không fit capacity, risk regression, GAT–GRU/PPO hay truy cập live/sealed TEST.

## Phạm vi và chỉ số

Nguồn là D2 pilot development, continuous intervention pilot v5 và D3 intervention/matched-HOLD raw. Mỗi operation được gán theo `t_start`; latency chỉ được tính khi `t_end` hữu hạn và không censored. `slo_violations_500ms` là số latency >500 ms; `errors` là HTTP status >=400 hoặc trường error có giá trị; `unresolved_operations` là censored/missing end. Continuous v5 có thêm CPU core-seconds và replica-seconds từ node samples, tính left-step giữa các sample; đây là proxy resource cost, không phải exact Pod-seconds.

## Continuous v5

Bốn arm dùng cùng trace identity và đăng ký cùng workload: `HOLD_1`, `UP_1_TO_2`, `HOLD_2`, `DOWN_2_TO_1`. Ledger gồm full-period, 60 s trước action-accepted và 120 s sau first-observed-ready khi readiness có mặt. Action accepted và readiness lấy từ execution validation; readiness vẫn là first observed state, không phải thời điểm attainment chính xác. Các cặp UP/HOLD-1 và DOWN/HOLD-2 cho phép so sánh mô tả cùng trace/initial configuration; chúng chưa đủ causal power vì chỉ một repeat mỗi arm, một block workload và timing/readiness interval-censored.

`DOWN_2_TO_1` có lỗi/error và violation trong các cửa sổ đầu, nhưng đây không chứng minh scale-down gây lỗi: action timestamp, request drain per Pod và exact API-to-ready lineage không nối tới từng operation. UP/HOLD khác biệt p95/violation cũng không ổn định xuyên cửa sổ. Vì vậy không promote một hướng correction.

Toàn kỳ 420 s: HOLD-1 có 26/3316 violation, 0 lỗi, 0 unresolved và 49.9925 CPU core-seconds; UP-1→2 có 29/3315, 0, 0 và 54.2074; HOLD-2 có 11/3317, 0, 0 và 42.5511; DOWN-2→1 có 1/3316, 6 lỗi, 0 unresolved và 38.1088. Trong matched post-ready 120 s, UP so với HOLD-1 có SLO fraction 0.1695% so với 0% (chênh +0.1695 điểm %), còn DOWN so với HOLD-2 là 0% so với 0.1486% (chênh -0.1486 điểm %). Đây chỉ là descriptive matched-arm contrasts; không phải treatment estimate.

## D2

D2 action events và readiness/lifecycle được reuse nguyên trạng. Bảng ledger tính full run, 60 s trước action accepted và 60 s sau first converged snapshot cho cả sáu development runs. D2 không có matched independent control giữ nguyên workload/configuration đủ để ước lượng treatment effect; các action sequences AAA/BAB/ABA có repeated transitions và traffic draining chưa được chứng minh. CPU/resource cost operation-level không có cùng timestamp semantics nên để `None` thay vì nội suy.

Full-run 500 ms violations lần lượt là 252/16175 (pilot_01), 141/16175 (pilot_02), 106/16175 (pilot_03), 242/16175 (pilot_04), 85/16175 với 1 lỗi (pilot_05), và 416/16175 với 5 lỗi (pilot_06); không run nào có unresolved operation. Focus-service resource proxy được lấy từ các cửa sổ D2 đã lưu (không fit lại): 153.4248, 155.8557, 163.5883, 169.0846, 150.7974 và 181.3091 CPU core-seconds tương ứng. Các con số này mô tả exposure/action sequence, không xác định correction.

## D3

E44 tính full-period start-cohort cho `INTERVENTION` và `MATCHED_HOLD` từ raw client requests, đồng thời reuse D3 lifecycle/DiD tables. Existing D3 result là một matched pair: observed Ready=312.953232 s, previous snapshot=309.780392 s, post-ready p95 DiD +1.918722 ms. D3 telemetry không lưu riêng API-write/action timestamp và không có per-operation drain attribution. Do đó không tạo pre/post treatment estimate mới từ action timestamp giả định; lifecycle/action reconciliation được đánh dấu thiếu trong evidence.

Raw full-period accounting: intervention có 87/11964 violation, 0 lỗi, 0 unresolved và 307.1056 CPU core-seconds/599.0 replica-seconds từ telemetry; matched-HOLD có 77/11964, 0 lỗi, 0 unresolved nhưng không có resource stream tương đương (`None`).

## Identification gap và correction

Các dữ liệu hiện có chứng minh rằng operation-start accounting 500 ms có thể thực hiện và cho thấy khác biệt mô tả giữa arm, nhưng chưa chứng minh:

1. API write → observed ready → request routing/drain theo cùng clock;
2. operation/client request → trace/service instance → CPU/throttle/replica sample;
3. một workload/configuration pair độc lập đủ lặp để tách action effect khỏi session concurrency, request mix, scheduler và latent state.

Vì vậy correction được hỗ trợ duy nhất là correction measurement contract cho campaign được phê duyệt sau này: giữ identity chung của operation/trace, action API ACK, readiness transition, available replicas và complete post-drain cohort. Đây không phải correction E26 và không cấp phép đo mới.

## Reproduction

```powershell
python research/e44_existing_intervention_slo/audit_e44.py --out research/e44_existing_intervention_slo/results
python research/e44_existing_intervention_slo/test_e44.py
```

`reproducibility_manifest.json` chứa SHA-256 của raw inputs. `operation_start_slo_resource_ledger.csv` là bảng dẫn xuất chính.
