# Round 3 — Twin and forecast closure

## Decision

**NO_GO for official PPO training and NO_GO for live P2 acquisition from this
workspace.** The offline analysis is complete enough to make the decision:
the current simulator supports resource/lifecycle accounting but not
counterfactual performance, the frozen GAT–GRU loses to persistence on D1 TRAIN,
and SSH/sync/fresh remote preflight remain unverified. No live workload,
Kubernetes mutation, PPO training, or sealed TEST access occurred.

## Verified engineering and analysis

- `ControlOrientedSimulator` now rejects an initial controlled replica count
  above its configured maximum. It counts ready, starting and terminating
  Pods against the physical budget and includes Redis in the eleven-service
  ledger. Its startup-bound event is explicitly a deterministic simulation
  assumption, not a readiness guarantee. Initial terminating Pods are counted
  but are not simulated as draining. CPU consumption, counterfactual latency
  and errors remain unsupported.
- The standalone offline simulator fixture passed: seven steps, 14 physical
  Pods at completion, and performance output marked `UNSUPPORTED`.
- The response analysis now requires a fresh frontend replica sample (no older
  than one 10 s scrape interval) and all three prior-window CPU samples before
  including a window. On D1 TRAIN, all 770 client windows were complete; 759
  entered the shared model population (69 per execution). No eligible
  frontend-replica observation was stale; maximum age was 8.64 s. The first
  window per execution lacks prior-window load and is excluded. D2 has 252
  complete windows and 246 eligible windows.
- Response-model linear designs were full rank. D1 leave-one-execution-out
  macro-MAE: same-window load 319.5 ms, replica/load plus prior CPU 329.4 ms,
  load per replica 389.0 ms, and decision-time lagged load per replica
  390.6 ms. Same-window features overlap the p95 target and are retrospective;
  none of these fits estimates a causal or action-conditioned effect. D2
  no-refit MMPP development transfer gives 125.0, 106.2, 260.3 and 266.8 ms,
  respectively. D2's global operation-rate range overlaps D1's; conditional
  support by workload, replica and background state is not established.
- For those 11 D1 runs, full-period client start-cohort p95 ranges from
  521.9 to 3,418.6 ms (median 840.8 ms). All 770 30-second windows had
  complete traffic and latency. The median of each run's window-p95 median
  ranges from 272.7 to 1,275.1 ms; observed individual window p95s range from
  158.0 to 7,631.0 ms. These window summaries do not estimate the
  full-period p95.
- D1 TRAIN's observed startup upper bounds range from 12.6 s
  (productcatalogservice) to 75.6 s (recommendationservice). In D2, the
  command-completion-to-first desired/ready/available snapshot bounds for
  scale-ups range from 0.6 to 18.9 s; D2 does not measure terminating Pods or
  drain completion. Its per-run stability evidence has 26 stable and 16
  transition/unstable 30-second windows, with 120/180 s steady-exclusion
  settings. These are development observations, not live P2 baseline or
  recovery evidence; P2's 120 s baseline readiness remains registered but
  unexecuted.
- The frozen seed-4 GAT–GRU was scored against 2,002 aligned future-label
  windows from the 11 D1 TRAIN runs. At +30/+60 s, macro MAE was:

  | Target | +30 s model / persistence | +60 s model / persistence |
  |---|---:|---:|
  | Sampled Jaeger spans/s | 2.197 / 1.149 | 2.920 / 1.313 |
  | CPU cores | 0.02175 / 0.01742 | 0.03078 / 0.02154 |

  Nonnegative projection preserved raw forecasts but made only negligible
  changes; it did not beat persistence. Negative outputs occurred, but their
  magnitudes stayed below the evaluator's diagnostic tolerances. The
  sampled-span target is not client-operation demand, and no universal
  span-to-operation conversion is justified.

## Method choice

| Option | Current evidence and role |
|---|---|
| PPO | Keep as the thesis hypothesis, but do not train officially: its reward-relevant Twin response is unsupported and no compatible policy checkpoint is frozen. |
| Contextual bandit (COLA-style) | Potentially less policy-search burden, but still needs representative measured contexts, effects and a safe out-of-support fallback. Not a shortcut around intervention evidence. |
| HPA / bounded heuristics | Keep as practical baselines. HPA needs a separate approved comparison; the static baseline is only the original snapshot. The existing predictive CPU heuristic is shadow-only because forecast-to-container CPU population parity is unverified. |
| MPC / model-based optimization | Defer until a measured action-conditioned response model exists. Sinan illustrates both the value of QoS response models and the failure risk when violation data are sparse. |

AWARE supports staged, heuristic-guided exploration and safe online adaptation;
it does not validate this application's simulator. Autothrottle is a useful
hierarchical feedback precedent for CPU allocation, not evidence for this
replica-control problem. No thesis-method change is made here; seek supervisor
approval before any pivot.

## P2 and operational provenance

- Frozen P2 v3 registry SHA-256:
  `f0b18a4ab48fb223a040d41f41ed2c9686b3d8f51593a16c67085e50f45e918d`.
- Frozen sync manifest SHA-256:
  `0738c25a24ccbb0ec5d7fa2b4790a704ba4b4ca17a2c53ca0d63e9552c601616`.
- Frozen v11.10 engineering candidate SHA-256:
  `c0da1cd6c90b385cc6fe464e01277eebc5dad69a5645fe692414a847110eb4bf`;
  it is not a trained or runtime-validated PPO artifact.
- P2 is fixed-counterbalanced, not randomized: 12 pairs across NHPP, MMPP,
  ONOFF and Pareto, with AB, BA and AA per workload. AA compares two A=1
  periods; it does not mean “no change from original state.” P2 principally
  estimates a steady-state frontend 1↔2 effect after readiness, not PPO
  transition dynamics or joint five-service effects.
- The frozen v3 plan explicitly requires window metrics for the first 15
  non-overlapping 30 s windows from the actual driver start (450 s); these are
  the mandatory window-analysis population, not a 15-window minimum. The
  primary period metrics use the full 2,100 s. Period p95 and the first-450-s
  window summaries must therefore remain separate estimands.
- The registered runtime lower bound is 61,920 s (17 h 12 min), excluding
  preflight, SSH, export and review. No actual campaign runtime is available.
- The last connection attempt to `192.168.120.242:22` timed out before SSH
  authentication; the WSL SSH-agent socket was unavailable. No sync or fresh
  remote preflight was verified. Thus no GO for live smoke follows from local
  test counts.

## Reproducible outputs and validation

- [Research context](RESEARCH_CONTEXT.md)
- [Forecast report](gatgru_d1_train_forecast_eval.json)
- [Raw/projected forecast arrays](gatgru_d1_train_forecast_arrays.npz)
- [Response comparison](control_response_comparison_train_v3.json)
- [P2 execution handoff](p2/EXECUTION_README.md)

This round: the complete `tests/` suite passed (76 tests), including the focused
simulator, response-analysis, projection and P2 tests; Python compilation also
passed. The response and forecast evaluators completed successfully. The full
suite used the existing Miniconda scientific packages and the existing pytest
package; no packages were installed. The forecast evaluator did not open D1
VALIDATION, sealed TEST or P2 outcomes.

## Literature anchors

- [AWARE, USENIX ATC 2023](https://www.usenix.org/conference/atc23/presentation/qiu-haoran)
- [COLA, contextual bandit autoscaling](https://arxiv.org/abs/2112.14845)
- [Sinan, QoS-aware microservice resource management](https://doi.org/10.1145/3445814.3446693)
- [Autothrottle, USENIX NSDI 2024](https://www.usenix.org/conference/nsdi24/presentation/wang-zibo)
- [Kubernetes Horizontal Pod Autoscaler](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)
