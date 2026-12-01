# R31 environment metrics campaign — execution status

Status: **SAFETY_CENSORED / NO-GO**. The original HOLD remains FAILED/NO-GO and is retained only as a descriptive posthoc matched reference. The one authorized frontend UP attempt also FAILED after a trace-fidelity safety trigger. Campaign stopped; no automatic retry or further arm executed.

## Authorized frontend UP and stop

- Approved arm `R31-DEV-00-frontend-UP-low-02-UP`: manifest file SHA-256 `49a3a4a622e85a2b0ac122685cb50ed67739c504db59157f0f6a634b2dcdce1b`, canonical digest `0068b6e35b11d08a7294e59739e68fdc1a4d3323089ec66474cfb2d22bdf4adc`. The owner explicitly approved exactly one UP. It reused the HOLD trace, seed, initial allocation and measurement windows. The posthoc reference review and prospective descriptive-use protocol are in this package.
- Attempt `dc5aef16-22e1-4fac-bc84-a92400c512fa` executed once. Frontend UP 1→2 was acknowledged at 02:41:27 UTC and the new Pod was observed Ready at 02:41:55. At approximately 558 s, cumulative **dispatch-time maximum lag 108.791787 ms** exceeded the unchanged 100 ms ceiling. Rolling 30 s p99 was 67.354588 ms; the two statistics have distinct semantics. The exact raw session row and health/status sample are preserved in `safety_trigger.json`.
- Controller result is `FAILED`, primary error `remote_safety_lag`, cleanup errors empty. Owned workload was stopped, frontend rollback 2→1 was acknowledged, and independent postflight confirms all 11 deployments at their original ready replicas, same UIDs/templates and zero HPAs. The journal records action, readiness, restoration and baseline transitions.
- Raw partial telemetry includes Prometheus source timestamps, 671 D0/D1 node rows, 396 edge rows, 385 service rows and 6,140 raw Jaeger server spans. Partial alignment has 19 operation bins, 4,356 raw operation rows, 766 session rows, 209 aligned node rows and 266 aligned edge rows. Missing Prometheus `node_cpu`/`node_memory` series remain explicit; metrics-server node safety samples are in the journal. This is censored partial action/lifecycle evidence, **not** an accepted full-window matched effect.

## Registered scope and observed outcome

- Approved arm: `R31-DEV-00-frontend-UP-low-01-HOLD`; manifest file SHA-256 `678fc3a86b970b754ce1c97eb84e473e0c83126c46e98ac46a4052a512ff8e33`; canonical digest `32ac2a210eebe4117839a51d02ed87f797af2375b3a8e1bd1b10a69625ab30ed`.
- Native NHPP seed 310000, multiplier 0.25, 1,614 planned arrivals, 900 s arrival + 120 s drain. Completion grace created no arrivals.
- Attempt `42ce1bc9-825d-4a46-8f14-a69a3eb1d3e9` launched once. Controller result remains `FAILED`, primary error `remote_health_abort`. The exact trigger recorded terminal `STOPPED_VERIFIED` with `final_exists=true`, `owner_alive=false`, recorder closed, 0 dropped and 0 driver exceptions. The at-run controller wrongly treated this verified terminal state as an abort. A prospective source fix and regression test are included; this attempt is not reclassified.
- Stop receipt and independent postflight confirm process termination and all 11 deployments at their original ready replicas, unchanged UIDs/templates, HPA count 0. Journal contains no `ACTION_ACK` or `RESTORE_ACK` because this was HOLD.
- Descriptive posthoc E24 ingestion: 1,614/1,614 sessions started and completed; 9,968 total HTTP operations; 8,426 operation starts and completions in the registered post-warmup start cohort; 0 censored; dispatch lag cumulative max 77.5568 ms. These values do not promote the attempt to PASS.

## Telemetry and alignment

- Prometheus raw range and source timestamps: 23 series; `node_cpu` and `node_memory` query names remain explicitly missing. Metrics-server raw node samples and safety ceilings are preserved in the controller journal.
- Existing D0/D1 collector on node-loadgen, exact local source SHA match: 1,133 node rows, 707 edge rows, 642 service rows, 14,209 raw Jaeger server spans; 0 Prometheus query failures, 0 Jaeger query failures, 0 truncated windows. Collector ran after termination; its raw timestamps remain unchanged.
- Descriptive aligned export: 30 operation bins and 330 service CPU bins; all 30 overall bins have full-Pod request occupancy lower/upper bounds. The export is marked posthoc and excluded from accepted action-conditioned fitting pending protocol review.
- Existing three partial Q datasets are referenced by path/hash in `HISTORICAL_Q_POINTERS.json`; they were not re-extracted, audited or reclassified.

## Campaign plan and gap

`CAMPAIGN_PLAN_DRAFT.json` registers a finite ceiling of 24 matched blocks / 96 runs, with 18 development and six separate confirmation blocks, native NHPP/MMPP/Pareto/ONOFF families, 0.25 and candidate 0.5 load, repeated HOLD controls and counterbalanced HAAH/AHHA orders. UP +1 is planned for all ten services. At the current baseline, DOWN -1 is feasible only for cartservice and productcatalogservice, both at two replicas; the other eight start at one replica. The higher regime remains unqualified. **Zero full-window action-conditioned transition measurements were accepted**; remaining arms were not launched after the UP safety trigger. The 96 runs are a ceiling, not a target.

The admission protocol is scoped to the three registered kube-system Pod UIDs and separately checks Kubernetes effective requests (including native sidecars, init containers and overhead) and actual node usage plus a new full-Pod request reservation against unchanged 70% CPU / 80% memory ceilings. No kube-system configuration was changed.

No PPO training, sealed TEST access or scientific environment edit occurred. The only replica mutations were the explicitly approved frontend UP and its verified rollback.
