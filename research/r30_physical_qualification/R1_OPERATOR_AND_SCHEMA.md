# R30-R1 operator commands and data contract

## Commands (host and cwd)

All commands below run on **Windows PowerShell** from `D:\School\HK7\thesis-gnn-rl-autoscaling`. Read-only SSH uses the **WSL Ubuntu-20.04 root** agent socket `/tmp/kltn-r30-ssh-agent.sock`, strict known-host checking and the owner-confirmed node-app IP. No kubeconfig is copied to Windows.

```powershell
python research/r30_physical_qualification/integrated_pipeline.py read-only-preflight --host 192.168.120.242 --namespace online-boutique --out research/r30_physical_qualification/current_preflight
python research/r30_physical_qualification/telemetry_preflight.py --prometheus http://192.168.120.137:9090 --namespace online-boutique --out research/r30_physical_qualification/current_preflight
python research/r30_physical_qualification/registration.py --preflight research/r30_physical_qualification/current_preflight --out research/r30_physical_qualification/registration
python -m unittest discover -s research/r30_physical_qualification -p test_*.py -v
```

`integrated_pipeline.py dry-run --manifest <registered-manifest> --arm-id <id> --out <directory>` validates a **registered** manifest and exact trace bytes without network. `execute-q`, `execute-i`, `execute-v` require an approved authorization JSON bound to exact manifest hash, cluster/namespace UID, one arm, permitted mutations, expiry and nonce. They must run on POSIX due E24 process-group custody. No executable manifest or authorization is included here. The current Q draft deliberately fails the CLI's registration gate. Do not run execution commands from this package.

## Raw and aligned export contract

`run_id`, `block_id`, `arm_id`, `trace_file_sha256`, `event_hash`, `trace_identity`, `driver_start_epoch`, `clock_domain`, `clock_error_bound_s` identify every window. Never count native session `size` as HTTP operations.

Each client operation row retains unique operation ID, session ID, endpoint/class, scheduled session time, actual operation start/end, status, error, censor flag, unresolved flag and latency when resolved. Keep session planned/started/dropped and operation started/completed separately. The E45 operation-start cohort defines late/error/unknown union by operation ID; `p95_ms` is a distinct statistic over resolved latency, not the count of late operations. Preserve in-flight samples and terminal conservation receipts.

Each service or edge sample retains original source timestamp, collection timestamp, scrape freshness, metric labels, source family and missing reason. CPU usage uses app-container cumulative counter deltas; throttling uses CFS counters. CPU-request occupancy uses effective per-Pod CPU request times observed Pod lifetime, including init/Always-sidecar/overhead, Ready/Available/terminating state and Pod UID. Do not substitute CPU usage for request occupancy, completed work for offered work, or modeled latency for observed latency. Aggregate and endpoint/class views derive from one raw operation table. Missing metrics remain `null` with reason.

Required action receipt fields: intended anchor, actual driver origin, scheduled/actual API request, ACK with deployment UID/resourceVersion, Pod Ready and Deployment Available, observed termination, workload stop/drain, censored operations, guarded restore ACK and final baseline. Failure/uncertain start/stop/restore are durable journal events and require reconciliation. HOLD has no scale API write.

## Proposed stage boundaries

Q: at most two registered HOLD-only candidate blocks, same full allocation and exact native trace identity per block, with below-capacity and informative near-capacity labels assigned **only after measurement**. Owner-set ceilings, source freshness, admission and clock gates precede any launch. I: matched HOLD/UP/DOWN with counterbalanced order after separate approval, cover all ten controlled services only where feasible. V: held-out trace/allocation blocks assigned before fit and excluded from model selection. Optional factorial only when complementarity evidence requires. No automatic stage progression.
