# R30 Q execution decision

Status: **both owner-authorized Q0.5 attempts stopped early under fail-closed gates. Q1.0 is blocked.**

## Exact Q0.5 scope

- Manifest: `registration/Q05_REGISTERED.json`; file SHA-256 `cfad034bfa373a029303e4fca3fa3c027dd6834f72d658c032c35db0fe7e5292`; canonical authorization digest `55e470643cdb78c4f6ed1456c587187d9c9cb8f7f74f0bdd5e7c8a51e32ec8e6`.
- Arm: `Q-NHPP-220100-0.5-HOLD`, seed 220100, NHPP multiplier 0.5, 3,072 planned sessions, 900 seconds plus 120 seconds drain, current 10-service baseline with Redis fixed at 1. No replica writes, I/V, PPO or sealed TEST.
- Q1 at multiplier 1 is a separate candidate and remains unregistered for execution. It requires a clean Q0.5 result and separate owner approval.
- Registration uses a 15-second HOLD anchor observation tolerance and a conservative 2-second cross-host clock bound. Nine SSH clock probes in `current_preflight/clock_probe.json` bound observed offsets by 1.682 seconds; the 2-second bound includes margin.
- Native trace event counts and event-only hashes match the frozen E24 files. Full trace identities differ because the remote generated `rate` metadata hash differs across runtimes; the manifest explicitly records both the frozen trace identity and the verified executing-host identity. The actual driver and D3 receipts are required to match the latter.

## Live read-only gates

`current_preflight/remote_backend_readonly.json` records PASS at capture for cluster/node state, registered resource versions, staged source, and required prelaunch telemetry. Three kube-system Pods lack resource requests, so scaling admission remains blocked. Q adds no Pods and instead uses metrics-server node CPU/memory usage and node pressure with owner-approved ceilings. Istio scrape targets settled to 13/13 after the separately approved token renewal and Prometheus-only restart. No token is included in this package.

The source archive staged on node-loadgen has SHA-256 `81e060137ef611cd8e948f7fe5c538752815a6058f524d73fc346adb95146aa2`, and its 10-file manifest has SHA-256 `e8512882a5efdfb760d41c3919d9aa11ef509314d8a0a407d686f579901ebf98`. Remote `verify-source` and both native `verify-trace` checks pass. `test_integrated_pipeline.py` has 18 passing local tests. Read-only gates are repeated by the execution path before launch.

## First Q0.5 attempt and retry gate

The owner approved the exact Q0.5 file hash above. Attempt `q_execution/q05_attempt_1` launched at 2026-11-30T15:26:02.348Z. It ended early after the node usage gate raised `ValueError` on CPU quantity `476650u` from metrics-server; the preceding metric and node samples were accepted. The loadgen owner received a bounded STOP, `stop_receipt.json` reports `STOPPED`, and the final cluster snapshot passed baseline verification. No scaling write was attempted. The raw remote files were copied to `q_execution/remote_raw_copy` after stop. Its D3 final receipt failed because the forced stop right-censored active operation rows, so the attempt is failed evidence, not a clean Q result.

The local node CPU parser now handles `n`, `u`, and `m` quantities; 18 local tests pass. The owner separately approved retry registration `registration/Q05_RETRY1_REGISTERED.json`, file SHA-256 `070fd0857691d3f214c8314642572ebbb112ddfa74f730ad41b526ae3eed93ee`, canonical digest `8a64ac8ffd7c7fd0fc9dd1249fcc44ca0b85df51870b1c2e2afb93f62cef884a`. It binds the failed result hash, has a fresh one-run campaign budget, and keeps the same workload trace and ceilings. The repeated live read-only checks passed before the retry launch.

The retry began at 2026-11-30T15:43:17.028Z. At 2026-11-30T15:44:06Z the approved node usage gate raised `Q_node_usage_ceiling_node-app-worker-2`. The preceding journaled node usage sample was 2.269 CPU cores on that 4-core node, below the 2.8-core ceiling. The exact triggering sample was not journaled because the gate raised before returning it; its numerical value is therefore unavailable, and no saturation estimate is inferred. The owned workload stopped at 2026-11-30T15:44:13.669Z after 56.6 seconds of exposure. Remote `stop_receipt.json` says `STOPPED`; independent reconciliation says the owner process is not alive. Final cluster snapshot passed baseline verification. No replica write was attempted. The retry is a safety-censored failed arm. No further workload is authorized or planned.

Read-only retrospective Prometheus collection recovered 23 metric families for each observed exposure; node exporter CPU and memory were absent, while the runtime used metrics-server node usage/pressure. The raw CPU family reconciles to all 26 expected application containers: 13 application containers and 13 native Istio proxies. The first attempt has 1,265 true-source samples per audited counter family; the retry has 116. No duplicate series, source timestamp gaps, or counter resets were detected in those families. The partial 30-second aligned panels contain 24 bins and 12,460 operation starts for the first attempt, and 2 bins and 1,734 starts for the retry. These are safety-censored exposures, not 900-second Q results. The first attempt has 12,455 completions within observed bins; the retry has 1,732. Full Pod CPU request occupancy bounds are 2,194.12–2,232.89 core-seconds for the first attempt and 133.84–176.72 for the retry; corresponding legacy app-only bounds are 1,279.90–1,302.52 and 78.07–103.09. Memory request byte-second bounds and per-service app/sidecar CPU are included in the panels. Boundary Pod lifetimes produce bounds rather than invented exact values.

After both stops, the actual remote owner checks reported `owner_alive=false`. A final read-only cluster/backend check again passed baseline state, registered Deployment versions, remote source verification, and prelaunch telemetry. The node gate now includes measured CPU and memory fractions in future failure messages; this improvement cannot reconstruct the missing triggering sample from the retry. No third attempt or Q1.0 was launched.

## Interpretation limits

Q candidate levels do not establish saturation or any action effect. Request occupancy exports are interval bounds when Pod UID lifetime is not observed at every boundary. Missing telemetry stays missing. The 500 ms threshold defines SLO accounting and does not abort on one slow request.
