# D0 forecasting and frozen-Twin audit notes

Repository audit updated on 2026-11-18. The recomputation uses D0 validation
predictions and frozen D1 validation reports. Sealed D1 TEST and the historical
D0 forecast test arrays remain closed.

## Verdicts by research question

| RQ | What the repository currently supports | What it does not support |
|---|---|---|
| RQ1 forecasting | The D0 contract predicts `rps_in` and `cpu_cores` for 11 services at 10 s steps and six horizons, using run-disjoint windows and TRAIN-fitted transforms. On aligned D0 validation, GAT–GRU improves on persistence for both targets. Joint LSTM has lower pooled RPS MAE, GAT–GRU has lower pooled CPU MAE, and a separate graph ablation favors dynamic GAT–GRU over a similarly sized node-only GRU. | Uniform superiority across targets, scenarios and baselines. D0 validation was reused for feature/configuration decisions and the final model was historically evaluated on its own forecast test. |
| RQ2 Twin effects | Current software can roll lifecycle/queue state without oracle READY reads, enforces a 17-physical-pod limit, and rejects unsupported startup/downscale semantics. D1 TRAIN/VAL offline checks cover all four workload labels. | Identified sign, magnitude, delay, or ranking of `do(replicas=k)`. TRAIN never excites the q99-support queue; fixed VAL has only six tiny congestion ticks in one cartservice/NHPP run and no recovery exposure. Latency/error mappings remain explicitly `UNSUPPORTED`; no randomized intervention evidence exists. |
| RQ3 policy | No evidence in the inspected artifacts establishes a real autonomous K3s policy improvement. | Any Static/HPA/predictive/PPO end-to-end gain claim. Dynamics-only finite rollouts and unit tests are not policy evaluation; PPO remains untrained for the official claim and sealed TEST remains closed. |

## D0 provenance, split, units, and baselines

Authoritative forecasting metadata is
`artifacts/gatgru/v05_selected_features_final/manifest.json`
(SHA-256 `09bca97718f4cc6a9257eefbcbb0b93c88d4f4fde6de77115bbcf8def83062b2`)
plus `gatgru_selected_training_meta.json`
(`c6377894b2ce69bfa6babef62cf02177e035567993993025bfa7d5fe9eed3f11`).
They bind dataset fingerprint
`b18509670bb1ca10b356da33c2c282b169fdea1103ac45fdca6e788a097977d2`,
split fingerprint
`05c2ba9d78432b338f736c3c16b186b9d17c5d4614ce16607c4f9511b9851d76`,
32 runs (eight per scenario), 11 services, 10 node features, three edge
features, targets `rps_in` and `cpu_cores`, step 10 s, history 18 and horizon 6.
The documented D0 feature contract has 3,661 TRAIN and 609 validation windows.
D0 was collected under HPA, so historical capacity and demand co-vary.
See `README.md:269–277` and the matching D0 dataset/split fingerprints in
the released manifest. D0's historical forecast test and D1's sealed
intervention-evaluation test belong to separate collection protocols.
The manifest itself records `test_accessed=true`; it is therefore a frozen,
previously evaluated checkpoint, not a fresh confirmatory model.

`modeling-common/forecast_data.py` prevents windows crossing run/split
boundaries, fits scalers only on TRAIN timesteps, clips at TRAIN p99.9, applies
`log1p` to both targets, standardizes them, and inverts the transform for raw
MAE. The D0 `rps_in` channel defaults to Jaeger service sample counts divided
by the 10 s step (`forecast_data.py:398–405`). The `cpu_cores` channel is total
service CPU in cores (`forecast_data.py:411`). Distinguish sampled spans/s,
service-hop requests/s and client operations/s when combining operational
telemetry. `modeling-common/forecast_metrics.py` defines persistence as
the last observed target. Seasonal-naive-6 and moving-average-6 also exist, but
their period/window are design choices rather than parameter-free baselines.

There is a separate operational-to-checkpoint rate bridge in
`modeling-common/gatgru_measurement_adapter.py`
(`4b8c9e418b9781b8afca59f566d7ced1691cc2373964bf8171486bc09b7f5ed3`):
operational frontend operations use a global TRAIN-fitted factor, service/edge
rates use hop sampling, and conversion occurs **before** checkpoint scaling.
The current adapter declares `c_op_global=0.12527599` and `p_hop=0.10`
(`gatgru_measurement_adapter.py:15–18`). The earlier D0 TRAIN audit estimated
a pooled client-to-sampled-rate slope of 0.118278 and scenario slopes of
0.114270–0.156098. Those historical slopes were derived by differencing
cumulative Locust operation counts, and they were not recomputed here.
D0 lacks client request and redirect-chain logs to identify hops/operation.
The adapter coefficient is a modeling assumption for cross-domain inference.

## RQ1 comparisons that are admissible now

The matched-window validation artifact
`artifacts/comparison/v02_matched_windows_validation/variant_summary.csv`
(`962b7486a58a2eff5993396000b0049786feee03f27abcd86b70acaf1cb07ba3`)
has `test_accessed=false`. At window 18, joint LSTM versus GAT-GRU reports:

- primary score `0.113563` vs `0.113944`;
- raw RPS MAE `0.996110` vs `1.009318` requests/s;
- raw CPU MAE `0.013917` vs `0.013671` cores.

At window 24 the corresponding values are `0.112232` vs `0.113720`,
`0.978674` vs `1.004130` requests/s, and `0.013872` vs `0.013666` cores.
Therefore target choice changes the ranking; there is no uniform winner.

This audit joins `val_windows_seed_{0..4}.csv` to the corresponding
`val_predictions_seed_{0..4}.npz` for both model families. Row order, origin
identity and observed tensors matched across all five training seeds within
each history length. These exports omit `Y_last`, so persistence uses the
observed horizon-one target from the preceding contiguous origin in the same
run. The first origin in each of the four runs is omitted from every
comparator. Below, raw errors are pooled over retained origins, six horizons
and 11 services, then averaged over training seeds. The unit pair is sampled
spans/s and CPU cores.

| History | Matched origins | Persistence MAE RPS / CPU | GAT–GRU MAE RPS / CPU | Joint LSTM MAE RPS / CPU |
|---|---:|---:|---:|---:|
| 18 ticks | 605 | 1.316589 / 0.022272 | 1.010054 / 0.013676 | 0.995526 / 0.013913 |
| 24 ticks | 581 | 1.322641 / 0.022554 | 0.998832 / 0.013643 | 0.974281 / 0.013861 |

At history 18, each scenario has one independent validation run. For GAT–GRU
versus LSTM, the paired RPS MAEs are MMPP 1.977/2.003, NHPP 0.784/0.778, ON/OFF
0.629/0.591 and Pareto 0.652/0.612. Their corresponding CPU MAEs are
0.02272/0.02354, 0.01160/0.01182, 0.00882/0.00865 and 0.01158/0.01165.
The scenario comparisons are descriptive. Training seeds and overlapping
windows characterize training stability and within-run error, respectively.

The validation-only graph-control artifact
`artifacts/gatgru/v02_graph_controls/variant_summary.csv`
(`bf2b45b8efbcf059567f6b9c0fd9466cc7abc5bba27ea654921143df55414a9`) shows dynamic
GAT-GRU primary score `0.113994` versus GRU node-only `0.118488` (about 3.79%
lower), with near-equal parameter counts. However shuffled-topology controls
can match or beat the real static topology, so this supports information
exchange between services, not recovery of the true causal graph. This GRU
control contains an MLP and service embedding and is not a bare GRU. Its
ablation is a separate comparison from the paired LSTM and persistence table.

All five local checkpoint SHA-256 values and the graph metadata SHA-256 match
the handoff manifest.

| seed | SHA-256 |
|---:|---|
| 0 | `b42be2c4ab523dec37bf5d43b25b2b291402ce35dd3df440e12b19a618058f4d` |
| 1 | `3c87c5bea6ee9840272c0dbdebf2cb1d86a54645add461753475aa64f42af2a4` |
| 2 | `35b6072e845a40fad459c7747544987f1ecd9785792551d3d810b5d2050f6bb4` |
| 3 | `ac352be40735e58690e83f48627c6cbf0c5b7a615523f7f6e8a2df2c28caa084` |
| 4 | `b2265b2a1343cf4a544fbfdc583cead692a14d54f745c1d3846240b1b13dbf11` |

The handoff manifest
(`50d407255771da6f86e3fd2aacd62c9908e98e706512feccd3210a9fd12e6765`)
records golden inference compatibility, but current source has drifted:
`forecast_data.py` still matches the training hash, `forecast_torch.py`
matches the previously verified runtime hash
`8130421930513c0967b0f7b760e70891b450353cd3792255c58d3a35f8820084`,
while current `gatgru_inference.py` is
`e6805cacded095a5284e943d6974a1e39af059c5bcd488c1c1b8cefafff4e541`
and the handoff records `4a41f8a2d93dd9e0e3004877b41a65b5f6a8216fa1081a9acb598f4d987c4237`.
Current training metadata also differs from the handoff's recorded
`9f63012f15399a7ad8107629bd727478da5774c579868be61fc3f36a7c1abfc7`.
The current notebook uses `predict_twin(source_units='operational')` before
converting sampled RPS predictions back to operational units. The structural
v11.9.1 notebook uses direct `predict` in its saved source. These are static
call-path observations. The earlier golden compatibility result applies to
its recorded source hashes. Current-source numerical parity and operational
measurement parity need separate verification.

## Frozen Twin: conditional versus autonomous evidence

`research/task2_twin_dynamics_evidence.json`
(`1809de53d8d1ce7813bef1992b1fe84e0a1c125857cc6c3064fe34858161774b`)
is explicit that the autonomous execution is dynamics-only, uses predicted
READY/pending/queue state with zero oracle READY reads, and leaves latency
unsupported. Across 11 TRAIN episodes it reports 2,310 ticks, 55 accepted and
55 rejected action dimensions, only 0.5 direction coverage, maximum 16
physical pods, and near-zero mass-balance residual. These are software and
constraint checks, not rollout skill.

The corresponding TRAIN summary
(`54bfcf754ae083be015ad2b770ec262e7bd4e8fd89167426525787dad60edf4b`)
reports zero positive congestion, zero backlog and zero recovery exposure.
The fixed VAL summary
(`eaff99e0b49d9997fd9dcc9246bb9bbe3318b84dde14a0ddb0d5e9e3d8488788`)
reports one positive-congestion run, maximum ratio `0.004049`, maximum backlog
`4.9184` requests, and still zero recovery exposure. Both mark queue-latency
and error mappings `UNSUPPORTED` because q99 observed support is not an
independently identified service rate and no direct queue-depth target exists.

The historical gate state remains 14/17 in `docs/pre_ppo_gate.md`; the missing
scientific gates are conditional rollout skill, conditional SLO calibration,
and randomized intervention evidence. Conditional replay that consumes
observed READY is an oracle/context-conditioned diagnostic. Predicted-state
autonomous dynamics remove that oracle read but still lack an identified
latency/error response. Neither can establish action-effect magnitude or a
policy gain.

The frozen conditional results come from `results (8).zip`
(`30a1dda8f551a15555c9046751e7af6a892553c54c0e0b60f2b6b7126461cb7a`),
entry `digital_twin_rl/conditional_validation_rollout.csv`
(`ceba4a43979588d08d406eaeb837844158cd29e546fa105c0f696d73e13e0a2e`).
These are arithmetic means of two run-level results per scenario. The two
SLO columns distinguish thresholded point predictions from the probabilistic
tail output.

| Scenario | Model p95 MAE (ms) | Baseline p95 MAE (ms) | SLO rate absolute error, point | SLO rate absolute error, probabilistic |
|---|---:|---:|---:|---:|
| MMPP | 63.00 | 352.42 | .07256 | .09966 |
| NHPP | 198.19 | 369.65 | .16042 | .16169 |
| ON/OFF | 248.26 | 241.78 | .37857 | .34313 |
| Pareto | 330.70 | 485.16 | .05952 | .12331 |

The ON/OFF model-minus-baseline MAE changed from −56.24 ms to +69.20 ms
across the two validation runs, with model bias from −21.67 ms to +250.16 ms.
This motivates phase-aware carryover measurement. It does not identify the
cause of the error. High Pareto SLO exceedance in both runs and saturation
of the thresholded predictions can make the mean point SLO error look small
even with large tail bias. These are historical level errors under observed
capacity. The entry does not resolve horizon-specific, per-service or causal
delta errors, action-delay agreement, uncertainty coverage by action, or
action ranking. Equivalent autonomous latency/SLO metrics are unavailable
because the independent lifecycle check leaves those outputs unsupported.

## Scenario/service/action coverage implications

- D0 forecasting is observational across all four scenarios and all 11
  services. It supports forecasting evaluation, not intervention effects.
- D1 offline Twin checks include all four scenario labels, but scenario and
  intensity are historically confounded and queue excitation is absent or
  negligible. They cannot replace matched interventions.
- The inspected Twin evidence does not provide randomized per-service effects
  for frontend, cartservice, currencyservice, productcatalogservice, or
  recommendationservice. It also has no support for joint action ranking.
- Additional MMPP-only frontend pairs can improve precision only inside that
  narrow context. They cannot validate ON/OFF carryover, NHPP SLO calibration,
  Pareto tail response, the other four controlled services, or the 243/joint
  PPO action space.

## Highest-value next evidence

1. Preserve P2 v1 as a frozen MMPP/frontend study; do not reinterpret it as
   four-scenario evidence.
2. Use a preregistered cross-scenario frontend intervention with matched
   traces, AB/BA order and A/A drift checks to estimate the steady-state
   1-versus-2 contrast at each registered workload intensity. Realized setup
   transitions can inform READY timing. Evaluating latency-response delay
   requires a separate under-load transition estimand and suitable telemetry.
   ON/OFF needs explicit washout/carryover checks and NHPP needs SLO-rate
   calibration.
3. Do not expand to all five services mechanically. Add a second service only
   if D1/D2 support or controller claims require service-general action effects;
   otherwise label the other service/action cells unsupported.
4. Keep PPO simulator-only until randomized effects, scale-down draining,
   queue-latency/error mapping and autonomous rollout calibration are supported.

## RQ3 baseline checks

The declared Kubernetes baseline uses `autoscaling/v2`, application
container `server`, `ContainerResource` CPU utilization at 70% of CPU request,
300 s downscale stabilization, and runs an HPA for each of the 10 stateless
services. Its per-service max of 10 gives no shared 17-Pod safety guarantee.
A fair budget-matched experiment needs an explicit HPA capacity configuration
that obeys the same budget, resource requests, workload traces, namespace and
stopping criteria. Application-container CPU request and metrics availability
need live verification. See `k8s-manifests/hpa/hpa-online-boutique.yaml:1–48`.

Static holds a preregistered feasible replica vector. Predictive shadow logs
a suggested action, its input freshness, coverage and reject reasons. A
shadow proposal should use a single supported service/action at a time, wait
for the previous action to settle, enforce a Redis-inclusive physical budget,
and hold when measurements, READY or transport evidence are missing.
`modeling-common/predictive_sizing.py` implements only an offline CPU-forecast
candidate: it now holds unless the caller verifies forecast/request population
compatibility and supplies zero-throttle evidence for each controlled service.
Those are explicit input gates, not evidence that the current checkpoint's
CPU mapping has been validated; no live predictive-baseline comparison exists.
Measure action/rejection frequency in shadow and compare policy SLO,
resource cost and stability only after collecting independent live baseline
evidence with one actuator. The current notebook declares 300,000 PPO steps
as a future protocol and keeps `TWIN_APPROVED=False`.

