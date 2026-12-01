# R31 frontend UP review record

Proposed arm: `R31-DEV-00-frontend-UP-low-02-UP`; manifest file SHA-256 `49a3a4a622e85a2b0ac122685cb50ed67739c504db59157f0f6a634b2dcdce1b`, canonical digest `0068b6e35b11d08a7294e59739e68fdc1a4d3323089ec66474cfb2d22bdf4adc`. This record is not an authorization.

The old HOLD remains `FAILED/NO-GO`. `POSTHOC_REFERENCE_REVIEW.json` passed 13 fixed checks and is admitted solely as a descriptive matched reference. It is excluded from the primary randomized effect estimator. The choice was made before this UP attempt and cannot change in response to UP results.

The UP reuses native NHPP seed 310000, remote trace identity `7baad05fb65e38993820e6eb5785853c53927f7e7fd910960b99547718be7bc2`, event hash `024c7524de10d15d15420bf52818fd87f05a1fba984899b2ca931272d68bb739`, 1,614 planned arrivals, current 10-service baseline plus Redis=1, anchor 300 s, 900 s arrivals, 120 s drain, 300–900 s measurement window. Only frontend 1→2 is authorized for action if approved; rollback 2→1 is required. No other replica mutation.

Read-only UP gate: source and reference hashes, cluster identity, deployment resourceVersions, full-Pod scheduler admission, actual node usage plus 0.15 CPU / 128 MiB Pod request reservation, remote bundle/idle, native trace, loadgen memory and Prometheus freshness passed at capture. All 13 Istio targets were up. Jaeger was reachable from node-loadgen. Clock samples stayed within the registered 2 s bound. The runtime repeats identity, admission, node and metric freshness before launch and immediately before any scale write.

The controller fix is prospective: terminal `STOPPED_VERIFIED` is accepted only with final receipt present, owner dead and recorder closed. Action admission uses the target allocation before the write. Readiness requires a fresh post-ACK snapshot. Rollback permits an owned Pending Pod and still uses atomic UID/resourceVersion/replica compare-and-swap. Tests: 21 integrated, six lag contract, two pending/UID rollback, one dispatch ingest; no live UP has started.

96 is a maximum run budget, not a required count. Stop on any unresolved safety failure, preserve aborted evidence, and require a new exact manifest approval for further blocks. No PPO, notebook retrieval or sealed TEST.

Execution addendum: the owner subsequently approved exactly this UP manifest and it ran once. The attempt ended FAILED/SAFETY_CENSORED on cumulative dispatch lag 108.791787 ms against the unchanged 100 ms ceiling. Frontend UP and rollback both occurred; all 11 baseline deployments were independently verified. See `CAMPAIGN_STATUS.md` and the raw attempt evidence. The preceding proposed-state statements record the preregistration point and are not retrospective claims of PASS.
