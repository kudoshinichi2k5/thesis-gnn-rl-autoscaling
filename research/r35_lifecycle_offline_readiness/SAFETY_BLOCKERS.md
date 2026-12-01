# Safety blocker register — live NO-GO

1. R31 HOLD remains **FAILED/NO-GO** after `STOPPED_VERIFIED` ingestion failure. The prospective backend branch is not retroactive.
2. R31 UP remains **FAILED/SAFETY_CENSORED** for the 100 ms cumulative maximum dispatch-lag guard. Raw maximum 108.79178745437912 ms; cause **UNKNOWN**. No threshold change or automatic retry.
3. Current candidate `integrated_pipeline.py` computes effective full-Pod requests including native Istio sidecar, init peak and overhead; admission/headroom reserves the *target* Pod rather than app-only baseline. Offline tests cover this. Exact live source pin differs from the approved R31 manifest, so a new review, hash and owner authorization would be required.
4. No fresh cluster state, source freshness, EndpointSlice coverage, native-sidecar terminal coverage, node headroom, rollback convergence, competing scaler state or collector watch continuity was certified in this offline task.
5. Prior R35 handoff found no isolated cartservice DOWN-1 with complete Pod/EndpointSlice/container end evidence. Deployment Ready/total and client in-flight do not establish Pod termination, drain or scheduler release.
6. The passive reducer is tested offline only. A future live adapter, time synchronization bounds, independent coverage/freshness check, admission and rollback evidence remain prerequisites.

**Stop rule:** unresolved safety or observability failure means NO-GO. No experiment is authorized by this package.
