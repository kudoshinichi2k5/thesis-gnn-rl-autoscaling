# Research context — predictive autoscaling with GAT–GRU and PPO

**Verified against the current worktree on 2026-11-19.** This is the concise
source of truth for scope and evidence. Detailed historical results remain in
the linked audit/protocol files and are not overwritten here.

## Research objective and architecture

Study whether a frozen graph-temporal forecaster can improve **multi-service,
predictive replica control** on Online Boutique, compared with HPA and a
forecast-driven non-RL policy. The Digital Twin is an offline PPO training
environment, not a required component of the eventual controller's online
feedback loop.

```text
Kubernetes telemetry -> shared observation/forecast contract -> PPO
                                                         -> safety constraints
                                                         -> Kubernetes controller

Historical workload -> task-oriented Digital Twin -> offline PPO training
```

The current candidate controls frontend, cartservice, currencyservice,
productcatalogservice and recommendationservice. Each action coordinate is
down/hold/up, with 1–3 replicas, a 10 s simulation tick, a 30 s decision interval
and a total physical-Pod budget of 17 including redis-cart. These are source
configuration facts, not evidence that every joint action is experimentally
supported on K3s. The active PPO environment is embedded in
[`notebooks/rl/train_ppo_kaggle.ipynb`](../notebooks/rl/train_ppo_kaggle.ipynb);
the repository has no production PPO controller or PPO checkpoint.

The frozen seed-4 GAT–GRU package forecasts `rps_in` and `cpu_cores` for 11
services, using 18 ten-second observations and a six-step (60 s) horizon. The
checkpoint config has `use_edge_features=true` and `edge_direction=both`;
`EdgeGATLayer` projects edge features into its attention score. The accurate
name is therefore **edge-aware GAT–GRU**. The forecast targets are observed
service rate and total service CPU, not counterfactual post-scale outcomes.
Checkpoint scalers and the measurement bridge are part of inference identity.
The current code checks this bridge but does not establish a deployed inference
path or runtime parity.

The versioned PPO observation contract is now **v2, 100 raw features**. The
previous 101-feature candidate included a reward EMA that is not deployable:
the simulator reward depends on model-only latency/error, action costs and a
Twin-fitted LOF score. No online computation with matching observables,
timing and missing-data semantics has been verified, so reward history was
removed rather than treated as telemetry.

| Block | Size | Meaning and evidence limit |
|---|---:|---|
| Current | 35 | Five services × `rps`, CPU cores, MiB, sampled server p95, READY, pending and cooldown. Several values are Twin-generated or parameterized; live parity is not established. |
| Forecast | 20 | Two horizons (+30 s, +60 s) × five services × `rps_in` and `cpu_cores`. These are forecasted measurements, not action-conditioned predictions. |
| Graph | 45 | 15 edges × `call_rate`, `call_ratio`, `edge_latency_p95_ms`; sampling and timestamp semantics must match at serving. |

[`modeling-common/twin_observation.py`](../modeling-common/twin_observation.py)
now owns vector packing, dimensions and a feature-level contract; the notebook
uses the same builder and exports the v2 contract when executed. Reward EMA is
excluded from policy inputs; reward computation remains a training signal.
PPO's
`VecNormalize` is a separate required runtime artifact. This is code-level
parity, **not yet end-to-end train/serve parity**.

## Data, implementation and evidence

- **D0 forecasting:** 32 runs across NHPP, MMPP, ON/OFF and Pareto with a frozen
  run split. GAT–GRU validation improves over persistence on the reported
  aggregate, but LSTM has lower pooled RPS error while GAT–GRU has lower CPU
  error. The historical D0 forecast TEST was accessed; do not present it as a
  new confirmatory test.
- **D1 calibration:** 30 registered executions (11 TRAIN, 8 VALIDATION,
  8 sealed TEST, 3 controls). Historical diagnostics report 14/17 Twin gates;
  conditional ON/OFF skill is below its comparator and NHPP/ON-OFF SLO-rate
  calibration misses the existing threshold. D1 TRAIN does not excite the
  modeled queue enough to identify backlog-to-latency response. The aligned
  GAT–GRU development-transfer diagnostic uses all 11 TRAIN executions and
  2,002 windows with complete future labels; neither VALIDATION nor sealed
  TEST was opened.
- **D2 pilot:** six development executions, limited to frontend/currencyservice
  under MMPP. Its global operation-rate range overlaps D1 TRAIN, but conditional
  support by workload, replica state and background state is not established.
  The snapshots are useful for lifecycle and measurement debugging, not
  independent randomized action-effect validation.
- **P2:** the preserved v2.1 registry remains intact. Registry v3 is frozen
  create-only at SHA-256
  `f0b18a4ab48fb223a040d41f41ed2c9686b3d8f51593a16c67085e50f45e918d`.
  It contains 12 fixed-counterbalanced pairs (AB, BA and AA per NHPP, MMPP,
  ONOFF and Pareto), frontend A=1/B=2, with no randomized allocation. The AA
  placebo compares two A=1 periods; it is not the original cluster state, and
  the executor may first have to move an original frontend state to A. No P2
  pair has been collected. The v3 window contract explicitly requires the
  first 15 non-overlapping 30 s windows (450 s) from actual driver start; this
  is the mandatory window-analysis population, not a minimum count. Primary
  period metrics use the full 2,100 s, so period and window estimands must be
  reported separately. The registered duration lower bound is 61,920 s
  (17 h 12 min), excluding preflight, SSH, export and review.

The frozen v11.10 Twin candidate is an engineering/source identity, not a
trained PPO artifact or validated runtime controller. Its manifest records
`p2_outcomes_used=false`; its SHA-256 is
`c0da1cd6c90b385cc6fe464e01277eebc5dad69a5645fe692414a847110eb4bf`.
No model was fitted to P2, and the candidate predates any P2 outcomes.

The Grey-box Twin has useful structural pieces: a service graph, replica
lifecycle guards and a queue-conservation accounting contract. Its q99
throughput parameters are observed support, not physical capacity. Its
action-conditioned latency/error response is not established over the PPO
action space. PPO reward depends on these outcomes, so a software-valid rollout
is not scientific evidence of a valid control policy.

The separately checked control-oriented simulator is deliberately narrower:
it accounts for all eleven services, including Redis, and distinguishes CPU
requests/limits from unsupported counterfactual CPU consumption. It enforces
the initial controlled-replica maximum and physical-Pod budget, including
starting and terminating Pods. For scale-up, it marks readiness at a bounded
observed startup time as a deterministic simulation assumption, not a
readiness guarantee. Initial terminating Pods remain counted but are not
simulated draining away. Workload rates are validated and retained with their
units; latency, errors, and action-conditioned CPU remain `UNSUPPORTED`.

The frozen seed-4 GAT–GRU was evaluated against future D1 TRAIN labels without
changing weights or scalers. On a service-macro basis, sampled-span-rate MAE
was 2.197 at +30 s and 2.920 at +60 s, versus persistence at 1.149 and 1.313.
CPU-core MAE was 0.02175 and 0.03078, versus persistence at 0.01742 and
0.02154. Nonnegative projection preserved raw outputs and changed errors only
slightly; it did not beat persistence. Negative predictions occur, but all
observed negative magnitudes were below the report's diagnostic tolerances.
The targets are sampled Jaeger server spans and Prometheus CPU, not
counterfactual outcomes; the sampled-span-to-operation bridge is not a
universal conversion. This model is not ready as a control signal.

The D1/D2 response-surface comparison uses client top-level-operation p95
start cohorts, separately for whole periods and fixed 30-second windows.
Among 770 complete D1 windows, 759 enter the common model population (69 per
execution); all eligible frontend replica observations are at most 8.64 s old
and each window has all three prior CPU samples. Leave-one-execution-out
macro-MAE is 319.5 ms for retrospective same-window load, 329.4 ms for
replica/load plus prior CPU, and 390.6 ms for the decision-time lagged-load
diagnostic. The design matrices are full rank for these small regressions.
On 246 D2 windows, no-refit transfer MAE is 125.0, 106.2 and 266.8 ms,
respectively; D2 is MMPP development data and these observational associations
are neither causal nor generalizable action-response models. A full-period p95
and a summary of per-window p95 values are distinct estimands.

The primary scientific bottleneck is **action-conditioned performance
identification**, not merely reaching all 17 historical internal gates. The
primary data gap is independent intervention evidence across the actions and
conditions used for a policy claim. The primary operational blocker remains
unverified monitoring/sampling/clock/manifest preflight and unavailable WSL
connectivity to node-app. Do not start live load or mutation on the basis of
local tests.

## Architecture decision

Keep the present Twin as a **task-oriented grey-box candidate**; do not replace
it wholesale with KubeTwin or a detailed μqSim-style simulator. Retain
conservation, workload propagation, measured replica lifecycle and resource
constraints where they affect the policy. Keep reward-relevant latency/error
outputs **UNSUPPORTED for official PPO use** until their action-conditioned
response is measured and independently checked. Do not substitute expected
queue delay for client p95, sum service p95s into end-to-end p95, or train
against unsupported error dynamics.

The literature supports forecasts as policy input, but does not remove the need
to validate the system response model. μqSim and KubeTwin demonstrate that
validated detailed queue/network/orchestration models are possible when their
workload and service-stage assumptions are measured; reproducing that scope is
not justified by the current D1 telemetry. ATOM is a model-based optimization
alternative that still needs a calibrated performance model. AWARE addresses
online RL adaptation and bootstrapping, not evidence-free offline simulation.
The meta-RL predictive autoscaling work and the 2025 LSTM+DQN container paper
are useful design precedents, but their workload, system and policy contracts
do not establish validity for this five-service Online Boutique setup.

Accordingly:

1. Continue offline engineering: shared observation contract, deterministic
   environment checks, action feasibility and forecast/inference compatibility.
2. Do not reduce the action scope to two services based only on low CPU or one
   pilot; do not claim five-service support without evidence.
3. Keep HPA as a real comparator. A bounded, shadow-only predictive CPU sizing
   candidate now maps the +60 s aggregate CPU forecast to the HPA 70% target,
   advances at most one replica per interval and enforces the 17-Pod physical
   budget. It does not mutate Kubernetes and requires drain evidence to scale
   down. The forecast-to-HPA-container CPU population mapping is still
   unverified, so this is not yet a usable or scientifically validated
   comparator. Do not add a full MPC framework before a validated transition
   model exists.
4. Do not change the thesis controller solely on algorithmic precedent.
   Contextual bandits such as COLA can reduce the policy-search burden, but
   still require representative contexts, measured outcomes and an
   out-of-support fallback. Sinan's model-driven allocation likewise depends
   on validated QoS response surfaces and demonstrates the risk of sparse
   violation data. AWARE shows how heuristic-guided exploration and
   bootstrapping can make online RL safer, not how to bypass system
   identification. Autothrottle is a useful hierarchical-feedback precedent
   for CPU allocation, not direct evidence for replica control in this
   application. For the immediate study, retain HPA/static and the existing
   bounded predictive heuristic as baselines; keep PPO as the research
   hypothesis but block official training until its reward-relevant dynamics
   are supported. Any methodological pivot needs supervisor approval.
5. Do not require 40 pairs by assertion. The existing two treatment pairs per
   workload are not enough for broad policy claims; determine the smallest
   intervention design from independent-run variability, meaningful effect,
   precision and intended action scope. Report inconclusive results honestly.
6. Candidate Twin calibration data and independent validation data must be
   separated. Freeze candidate identity before any P2 outcomes; do not call
   post-fit P2 results independent causal validation.
7. Preserve historical gate definitions/results. Any future context-of-use gate
   revision needs a versioned, preregistered rationale and must not relabel old
   results.

## Readiness

| Area | Status | Evidence / limitation |
|---|---|---|
| GAT–GRU forecasting | NOT_READY_FOR_CONTROL | D1 TRAIN transfer MAE loses to persistence at +30/+60 s for both targets; sampled-span target is not client-operation demand. |
| Observation contract | PARTIAL | Shared feature packing is tested; live metric mapping and saved `VecNormalize` serving parity are not implemented. |
| Twin structural accounting | PARTIAL | Queue mass balance and atomic lifecycle guards have tests; K3s drain semantics remain unsupported for the full scope. |
| Twin predictive validity | FAIL | Historical conditional ON/OFF skill and scenario SLO calibration fail existing criteria. |
| Twin intervention validity | NOT_IDENTIFIABLE | D1/D2 do not supply independent action-effect evidence across the PPO scope. |
| PPO engineering | PARTIAL | Observation contract v2 excludes the simulator-only reward EMA; this session tested packing, not a full notebook rollout or PPO save/load. |
| Exploratory PPO training | NOT_RUN | No fake or surrogate run is counted as training evidence. |
| Official PPO training | BLOCKED | No approved scientific readiness; notebook remains audit/locked. |
| Predictive sizing baseline | CANDIDATE_ONLY | +60 s CPU sizing rule is bounded and shadow-only; forecast/request population parity is unverified. |
| Shadow deployment | NOT_READY | Existing shadow recommendation is a bounded heuristic snapshot tool, not PPO inference. |
| Live acquisition | BLOCKED | SSH to node-app timed out before authentication; WSL SSH-agent socket was unavailable. Sync and fresh remote read-only preflight remain UNVERIFIED. |
| Scientific PPO efficacy claim | NOT_SUPPORTED | No valid real-system PPO-vs-HPA evaluation. |

## Literature anchors

- Xue et al., *A Meta Reinforcement Learning Approach for Predictive
  Autoscaling in the Cloud*, KDD 2022,
  [DOI 10.1145/3534678.3539063](https://doi.org/10.1145/3534678.3539063).
- Zhang et al., *μqSim: Scalable and Validated Simulation of Cloud
  Microservices*, [arXiv:1911.02122](https://arxiv.org/abs/1911.02122).
- Qiu et al., *AWARE: Automate Workload Autoscaling with Reinforcement Learning
  in Production Cloud Systems*, USENIX ATC 2023,
  [paper](https://www.usenix.org/conference/atc23/presentation/qiu-haoran).
- *Learned Autoscaling for Cloud Microservices with Multi-Armed Bandits
  (COLA)*, [arXiv:2112.14845](https://arxiv.org/abs/2112.14845).
- *Sinan: ML-Based and QoS-Aware Resource Management for Cloud Microservices*,
  [ACM DOI](https://doi.org/10.1145/3445814.3446693).
- Wang et al., *Autothrottle: A Practical Bi-Level Approach to Resource
  Management for SLO-Targeted Microservices*, USENIX NSDI 2024,
  [paper](https://www.usenix.org/conference/nsdi24/presentation/wang-zibo).
- Kubernetes, [Horizontal Pod Autoscaling](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/).
- Santos et al., *Gwydion: Efficient auto-scaling for complex containerized
  applications in Kubernetes through Reinforcement Learning*, 2025,
  [DOI 10.1016/j.jnca.2024.104067](https://doi.org/10.1016/j.jnca.2024.104067).
- *KubeTwin: A Digital Twin Framework for Kubernetes Deployments at Scale*,
  [IEEE publication](https://ieeexplore.ieee.org/document/10538432).
- *ATOM: Model-Driven Autoscaling for Microservices*,
  [IEEE publication](https://ieeexplore.ieee.org/document/8884900).
- Lipari et al., *Dynamic and Forecast-Based Containers Autoscaling for
  Kubernetes with Reinforcement Learning*, IEEE 2025,
  [IEEE publication](https://ieeexplore.ieee.org/document/11106108).

## Canonical detail files

- [Long-form evidence handoff](THESIS_RESEARCH_HANDOFF.md)
- [Twin validation limitations](p2/d0_twin_audit_notes.md)
- [P2 protocol and execution state](p2/EXECUTION_README.md)
- [D1 TRAIN forecast evaluation](gatgru_d1_train_forecast_eval.json)
- [Aligned forecast arrays](gatgru_d1_train_forecast_arrays.npz)
- [D1/D2 response-surface comparison](control_response_comparison_train_v3.json)
- [Round 3 closure report](ROUND3_FINAL_CLOSURE.md)
- [P2 v3 draft plan](../load-testing/cross-scenario-intervention-v3.json)
