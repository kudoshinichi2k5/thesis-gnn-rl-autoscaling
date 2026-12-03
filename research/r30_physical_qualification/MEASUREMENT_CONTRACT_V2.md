# R30 workload measurement contract v2

This source revision is local only. `remote_bundle/r30-q-v2` is a new dependency
closure; it has not been staged or executed on the cluster. The Q0.25 attempt
remains `SAFETY_CENSORED / NO-GO` under its original v1 source, manifest,
thresholds, and evidence. See `Q025_CLOSURE_EVIDENCE.json` for its raw trigger
row and source hashes. No historical result is recomputed with v2 semantics.

## Lag and stop rules

At each native trace event, the driver records the dispatch decision before
spawning a worker. `dispatch_events.csv` is flushed immediately and contains
the session ID, scheduled epoch, dispatch epoch, dispatch lag in milliseconds,
and dropped flag. `sessions.csv` keeps `lag_ms` as the same dispatch lag and
adds `worker_start_lag_ms` as a separate diagnostic. The lag uses the monotonic
clock: `max(0, dispatch_monotonic - origin_monotonic - event_offset) * 1000`.

The native trace-fidelity guard uses dispatch events in the trailing 30 seconds,
requires at least 20 non-dropped samples, and checks p99 against the registered
100 ms ceiling. Percentiles use the sorted value at `floor(q*(n-1))`. The remote
runner reports that rolling count/p99 and, separately, the cumulative maximum
over non-dropped dispatch events. It includes the exact row producing the
maximum. The controller retains its registered hard stop when **cumulative
maximum** lag exceeds 100 ms. This is classified as trace fidelity, while
loadgen memory, node resource usage, telemetry freshness, progress, and client
SLO guards remain infrastructure/client safety checks. Both lag checks stop
the attempt; neither threshold has changed.

`remote_status.jsonl` retains each polled status. The controller writes
`safety_trigger.json` before raising a p95, error, or maximum-lag stop, with
observed value, ceiling, status sequence, lag statistics, and the maximum row.
The native driver includes a rolling-p99 trigger sample in its health record.
Raw operation/session rows and receipts remain the accounting authority.

## Full-Pod resource interface

`full_pod_accounting.py` provides two independent inputs:

1. `integrate_physical_request_cost(intervals, requests)` integrates an
   explicitly known physical Pod count trajectory with per-service app and
   full-Pod request vectors. It includes startup and drain overlap when those
   intervals are supplied.
2. `occupancy_from_state_journal(path, start, end)` reads controller Pod UID
   state samples and returns lower/upper CPU core-seconds, memory
   byte-seconds, and physical replica-seconds for **observed UIDs**. A Pod present at both sample
   ends contributes to the lower bound; a Pod at either end contributes to the
   upper bound. Unobserved window edges only enlarge the upper bound. A Pod
   created and deleted entirely between samples is invisible, so this upper
   bound is not a guaranteed cluster-total upper bound without continuous
   lifecycle evidence.

`from_kubernetes_spec()` uses the existing Kubernetes native-sidecar effective
request calculation. Full-Pod requests include Istio native sidecars and Pod
overhead; app-only requests remain separate. `aligned_export.request_bounds()`
now calls the same observed-UID interface. Missing requests or inconsistent
Pod UID requests fail closed. Neither interface changes simulator dynamics,
policy, or sealed data.

Before any future physical registration, stage and hash the v2 bundle under a
new path, verify source/trace parity, and obtain a new exact owner approval.
The historical Q0.25 authorization cannot be reused.
