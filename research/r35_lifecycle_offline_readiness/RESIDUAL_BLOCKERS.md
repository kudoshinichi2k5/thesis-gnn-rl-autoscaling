# R35-3 residual blockers — NO-GO

R31 HOLD remains FAILED/NO-GO; UP remains FAILED/SAFETY_CENSORED. No historical attempt is reclassified. This patch only changes an offline reducer. Unit fixtures do not establish live watch ordering, Kubernetes API coverage, EndpointSlice freshness, time synchronization, sidecar terminal observability, safe admission or rollback.

The original four attached counterexamples are now covered by adapted tests. API contract change: `endpoints` is derived coverage keyed by `(service, target_uid)`; raw current slices are in `slices` keyed by slice UID. The attached script's UID-only membership assertion is therefore checked against the documented tuple key. The audit script also writes to `/mnt/data`; it was inspected, not executed in this Windows checkout. Historical source and guard thresholds were untouched.

On incomplete Pod or EndpointSlice resync, the watch gap remains censored until both complete inventories are observed. Missing source timestamps, conditions or endpoint target identity remain unknown. Disappearance and API deletion never prove container termination, request drain or resource release. No live adapter or run is authorized.

Test history: the first combined post-change run had 1 failure because snapshot resourceVersions had not initialized watch dedup state; fixed in reducer. Later runs pass. The earlier R35-B3 test history remains in its own package.
