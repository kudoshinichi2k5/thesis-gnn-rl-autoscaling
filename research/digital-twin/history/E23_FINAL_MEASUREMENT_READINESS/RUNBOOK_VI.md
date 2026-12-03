# E23 runbook

Kiểm thử offline:

```text
python -X utf8 -m unittest discover -s E23_FINAL_MEASUREMENT_READINESS/TESTS -v
E22_ROOT=E23_FINAL_MEASUREMENT_READINESS python -X utf8 <path-to-E23_SUPERVISOR_REGRESSION_EVIDENCE>/test_supervisor_regressions.py -v
python SOURCE/prepare_registration.py --out TEST_RESULTS/registration_rebuilt
python SOURCE/campaign_executor.py --manifest REGISTRATION/manifest.json --out TEST_RESULTS/plan_run
```

Lệnh executor không có `--execute` chỉ in `OFFLINE_PLAN_ONLY`. Trình tự live sau này: (1) snapshot read-only theo `PREFLIGHT/README_VI.md`; (2) review context/namespace UID, controller/HPA, resources/placement/metrics; (3) finalize manifest; (4) tạo authorization hash-bound có `permitted_arm_ids` chỉ qualification arm; (5) chạy một arm với `--execute`; (6) phân tích raw output và chỉ mở stage kế tiếp sau gate. E23 không thực hiện bước live nào.
