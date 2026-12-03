# Evidence gap and collection decision

Date: 2026-11-18. Decision: **MINIMAL_CROSS_SCENARIO**, staged and fail-closed.
Do not run the eight frozen MMPP-only P2 v1 pairs as the next collection.

## What is known

- D0 forecasting is observational. Its frozen v05 contract covers 11 services,
  four scenario labels, 10 s ticks and six horizons. Matched validation does
  not show a uniform winner: joint LSTM has slightly lower RPS error/primary
  score while GAT-GRU has slightly lower CPU error; GAT-GRU beats a near-size
  GRU control, but shuffled topology weakens a causal-graph interpretation.
- D1 TRAIN contains 11 runs and 33 scheduled single-service action records.
  Verified action support is 22 `+1`, 11 `-2`, no exact `-1`, and no joint
  intervention. Scenario, intensity, seed and focus service are not jointly
  randomized. This is useful quasi-experimental support, not `do(replicas=k)`.
- D2 contains 12 lifecycle actions under MMPP for frontend/currencyservice,
  including `+1`, `-1` and holds. It improves lifecycle observability but is
  development evidence, not an independent randomized holdout.
- The frozen Twin is 14/17. Autonomous dynamics execute without oracle READY
  reads and conserve mass, but latency/error mappings remain unsupported.
  TRAIN has no queue excitation; fixed validation has only six tiny congestion
  ticks in one cartservice/NHPP run and no queue-recovery exposure.
- There is zero independently randomized holdout evidence in the inspected
  TRAIN/D2 artifacts. Sealed TEST was not opened.

## Why MMPP-only is low value

Additional MMPP/frontend pairs could narrow uncertainty only for that context.
They cannot test NHPP SLO-rate calibration, ON/OFF phase carryover, Pareto tail
response, the other four controlled services, scale-down draining, or joint
PPO actions. Therefore MMPP cannot stand in for the declared four-scenario
context of use.

| Scenario | Incremental information from a matched frontend A=1/B=2 pair |
|---|---|
| NHPP | Effect sign/delay under time-varying rate and direct evidence for the current SLO-rate calibration gap. |
| MMPP | Comparable randomized anchor for the existing MMPP-heavy development evidence. |
| ON/OFF | Carryover, washout adequacy and action effect across burst phase; highest predictive gap. |
| Pareto | Sensitivity to heavy-tail sessions and whether mean-load matching hides tail effects. |

## Chosen design and information limit

Register a separate `cross_scenario_intervention_v1`; never mutate P2 v1.
For each scenario, preregister two independent treatment pairs (AB and BA) and
one A/A period-drift/placebo pair. The full design is 12 sequential pairs.
Each pair replays the same full-duration arrival trace in its two periods.

The design initially supports only a **frontend intervention feasibility and
direction** claim. Two treatment pairs per scenario are not enough for a
high-precision population claim: bootstrap intervals are descriptive and an
effect near zero is inconclusive unless a practical-equivalence margin and
precision target were fixed before outcomes. It does not validate all five
services, joint actions, the 243-action space, autonomous PPO, or real K3s
policy superiority.

## Cost and staged decision rule

The actual timing contract is two 2,100 s workloads, two 120 s drains,
baseline/treatment READY gates, 180 s washout and 180 s recovery. The computed
lower bound is **5,160 s (86 min) per pair** and **61,920 s (17.2 h) for 12
pairs**, excluding preflight, SSH/export, review and failure recovery.

Run no live pair until the generic executor emits every schema field and passes
recovery fault injection. When it does, run one preregistered pair at a time.
After the AB/BA/A/A block for a scenario, continue only if all three are
COMPLETE_RESTORED, offered/achieved parity and censoring gates pass, the A/A
drift is acceptable, and the pair-level interval can still reach the
preregistered practical precision with the remaining sample budget. Never
select thresholds after viewing effects.

## Remaining gaps by claim

- RQ1: a fresh independent forecasting holdout and clean persistence/GRU/LSTM
  comparison remain necessary for a confirmatory superiority claim.
- RQ2: cross-scenario frontend evidence is necessary but insufficient for the
  other four services, exact scale-down effects, joint actions and action
  ranking across the full controller space.
- RQ3: requires separate real-cluster Static, correctly configured HPA and safe
  predictive-controller trials. PPO remains simulator-only.

Detailed provenance is in `d0_twin_audit_notes.md`; the atomic support cells
are in `SCENARIO_ACTION_SUPPORT.csv`. This decision follows a switchback-style
need to control period/order and carryover, while treating digital-twin
credibility as context-of-use-specific rather than a unit-test property.
