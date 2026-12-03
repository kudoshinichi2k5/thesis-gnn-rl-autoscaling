# E23 - Supervisor regression handoff

Nguon: E22_MEASUREMENT_EXECUTION_READY.zip. ZIP CRC PASS; 100/100 SHA256 trong manifest khop archive goc. 36/36 unittest goc PASS trong container, khong live. Bo test goc co ghi lai TEST_RESULTS/mock_pipeline.json trong ban giai nen; archive goc khong doi.

## Cach tai hien
Giai nen E22 vao mot thu muc rieng. Chay `E22_ROOT=/path/to/extracted/e22 python test_supervisor_regressions.py -v` tren POSIX. Ba test nay la acceptance regressions, du kien FAIL tren E22. Xem regression_results.txt. Chi su dung mock backend va synthetic CSV, khong network, khong cluster mutation, khong PPO.

## Ba blocker da tai hien
1. ResourceVersion: arm dau COMPLETED, rollback tang version, arm thu hai bi tu choi `deployment_resourceVersion_frontend`. Dung version hien tai cho CAS, giu invariant baseline/UID/template/ownership va receipt custody; khong tat check concurrency.
2. Stage/order: REPLICATION order=3 duoc mock chap nhan khi chua co qualification. Can bind authorized arm IDs, gates, ordering va persistent history truoc moi mutation.
3. Raw population: request thuoc session khong ton tai, session driver_exception va counters 999 trong khi chi co 1 request van quality_pass=True. Can join planned events, session/request IDs, driver report, monotonic counters, terminal accounting va phan loai censoring.

## Source-review gaps chua test end-to-end
- Registration ghi steady_start_seconds=300 nhung receipt/ingest dung full trace window; phan biet throughput completion window, request-start cohort va drain. Khong loai cac arm chi vi request hoan tat sau measurement window neu co the follow-up trong drain; ghi nhan right censoring that va dung phuong phap phu hop.
- Prometheus collection hien chi kiem tra nonempty series va timestamp o endpoint; chua chung minh coverage per pod/time-window, missing series, clock offset, reset va duplicate reporter. Can qualification truoc load.
- Read-only preflight hien dung authorize() bat allow_workload va allow_rollback, can tach quyen doc. Kiem tra live host, controller inventory, resource/placement constraints va process ownership voi repo that.
- RUNBOOK lenh prepare_registration.py thieu --out bat buoc.

## Notebook custody
E19 va E20 trong E22 co byte hashes khac file goc, nhung json.loads() cua toan bo notebook bang nhau (16 cells moi file). E20 upload (2) byte-identical voi E20 goc. Khong thay doi source hay rerun E20 vi ly do nay. Giu ca byte hash va canonical content identity.

## Quyet dinh
Engineering: CONDITIONAL (offline); live mutation: NO_GO; read-only preflight: can nguoi van hanh phe duyet rieng; physical validity: INCONCLUSIVE; fresh PPO: NO_GO. Chi sua blocker cu the, khong doi scientific gates hay physical environment de cai thien PPO. Khong train/load PPO checkpoint, khong doc D1 TEST.
