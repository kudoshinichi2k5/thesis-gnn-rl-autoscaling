# R30 Q0.25 HOLD: safety-censored single attempt

**Decision: NO GO for environment qualification.** The owner approved one exact
`Q-NHPP-220100-0.25-HOLD-ONE` run under manifest file SHA-256
`7925391bd49635fa051af9217aa98abfa8797ed0871eb940daf4049201b5122b`
and canonical authorization digest
`25b7ba334edf0e45eb3ac288e10e1970dcf3e22767adc91183bbb5e55a5d0d3f`.
The fresh preflight passed baseline, node usage, resource version, remote source,
loadgen idle, and telemetry checks. The single authorized attempt began and
stopped on `remote_safety_lag` after 296.83 seconds of the planned 900-second
arrival horizon. There was no retry or replica mutation.

## Observed exposure

- Native trace identity `5f8294c9b776867c3badaf3a76064484571fc281d477f232edc156d4e8be9a6d`, seed 220100, multiplier 0.25; planned event hash `cfd5d22ff50f5ef370f798a561136b03b3043cf762e2ed3e4ff8feaf53287f33` and 1,565 planned sessions.
- 698 sessions started, 683 completed, 15 unfinished at the safety stop. The driver recorded 4,408 client operations, all completed, with zero HTTP errors, transport errors, and dropped sessions.
- The final controller poll reported **maximum** scheduler lag 135.81 ms against its registered 100 ms `max_scheduler_lag_ms` guard. The driver report's overall p99 lag was 6.04 ms. The stop was caused by the controller's maximum-lag rule; the native p99 rule did not trip. This difference must be resolved in a separately reviewed registration before another qualification. No ceiling was changed during this attempt.
- The last polled client p95 was 207.93 ms and error fraction 0.0. These are partial-exposure observations, not a 900-second qualification result.
- Raw evidence contains 4,408 operation rows, 698 session rows, 21 Pod state samples, 23 node metric samples and raw prechecks, and 21 remote status samples. The 10 aligned 30-second bins include full-Pod and app-only request occupancy bounds and separate app/sidecar CPU telemetry. Native sidecars are accounted in the full-Pod requests.
- The owned process stop was confirmed at 2026-12-01 00:53:26 UTC. The baseline was verified at 00:53:32 UTC. Independent reconciliation subsequently found the owner process absent and a final remote receipt present.

## Limits

The arrival horizon and planned drain were not completed. `partial_aligned`
describes only the observed interval and cannot establish stable capacity,
steady-state service demand, or Q progression. Prometheus node CPU and memory
series were unavailable in the partial export; the controller's raw
metrics-server node samples and guard checks are preserved separately.
No Q0.5, Q1.0, scaling intervention, I/V, sealed TEST access, or PPO training
was performed.

See `q025_execution/result_summary.json`, `attempt_1/journal.jsonl`,
`remote_raw_copy`, `partial_aligned`, `termination_reconciliation.json`,
the registered manifest, and `q025_execution/prelaunch` for the underlying
observations and provenance.
