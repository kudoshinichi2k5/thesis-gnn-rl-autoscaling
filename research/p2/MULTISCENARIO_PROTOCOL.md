# Cross-scenario intervention protocol v1

## Identity and isolation

- Study: `cross_scenario_intervention_v1`.
- Plan: `load-testing/cross-scenario-intervention-v1.json`.
- Registry/progress/output are separate from `k3s-causal-pilot-v1`.
- Treatment: frontend replicas A=1, B=2. Redis remains one Pod.
- Claim scope: frontend effect in four registered workload contexts only.

The registry locks plan/source/trace/pair hashes. Every scenario has AB, BA and
A/A with distinct run-level seeds. A/A estimates period drift; it is not an
independent causal treatment replicate. Windows and requests are measurement
units, not independent experimental replicates; uncertainty is pair-level.

## Registered context

| Scenario | Multiplier | Treatment pairs | Placebo | Primary scientific risk |
|---|---:|---:|---:|---|
| NHPP | 0.75 | AB + BA | A/A | SLO-rate calibration under nonstationarity |
| MMPP | 0.5 | AB + BA | A/A | MMPP-specific transfer and state drift |
| ON/OFF | 1.25 | AB + BA | A/A | phase/carryover and washout adequacy |
| Pareto | 2.4649420542587386 | AB + BA | A/A | tail-session response and low detectability |

These multipliers are historical safe-envelope candidates, not equivalent
mean/peak loads. Live preflight must re-establish safety and detectability.

## Estimands and metrics

For each treatment pair: `delta = B - A` for client operation p95, SLO-window
exceedance, HTTP error/timeout rate, achieved/offered RPS and Pod-seconds.
Secondary measurements are sampled Jaeger server-span p95, CPU/memory, queue
proxy, READY delay and physical/pending/terminating Pods. Client and sampled
server latency are distinct estimands and must not be substituted.

The A/A row is period-2 minus period-1 drift. Report all errors, shutdowns,
unfinished and censored work; any nonzero dropped/unfinished/censored count
invalidates promotion of the pair.

## Operational controls

1. Sequential pairs on one cluster; no concurrent intervention.
2. Fresh five-dependency preflight at each pair boundary; clock bound <=100 ms.
3. HPA and competing scalers absent; exact namespace/context/UID inventory.
4. Snapshot all 10 stateless Deployments plus Redis before mutation.
5. Physical budget <=17 including Redis; READY/physical/pending/terminating
   observed and exact before a valid window.
6. Same registered arrival trace for both periods; offered/achieved parity is
   reported, never assumed.
7. Full 2,100 s workload per period, 120 s drain, 180 s washout, authoritative
   restore and recovery verification.
8. Any exception sets `MANUAL_RECOVERY_REQUIRED`; never replay the same ID.

## Admission and stopping

Instrument readiness is not scientific adequacy. Registration and dry-run are
offline. Live execution requires an explicit `--execute --approve-live` gate,
a reviewed executor, a current PASS preflight and no active/partial campaign.
The current coordinator intentionally refuses live work without that executor.

Scenario blocks are reviewed only against preregistered practical margins and
precision targets. No result-dependent threshold changes, no dropping failed
pairs to improve metrics, and no sealed TEST access are allowed.
