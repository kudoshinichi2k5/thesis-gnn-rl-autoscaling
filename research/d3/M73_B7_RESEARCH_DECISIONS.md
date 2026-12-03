# M7.3-B7 — TRAIN-derived interval audit and targeted evidence plan

**Date:** 2026-11-23. **Evidence:** Uploaded `M73_B6_RESULTS.zip` (11 TRAIN runs) and previously uploaded `M73_B4_RESULTS.zip` (1 Pareto TRAIN + 1 Pareto VALID). The analysis code independently verifies schemas and refuses TEST-labelled transition rows. This is **read-only**, with no changes to simulator, PPO, GAT–GRU, rewards, or frozen TEST.

## 1. Grounded results

- D1 TRAIN: **11/11 runs**, **33 actions**, **22 legal UP+1**, **0 legal DOWN−1**, **11 bulk DOWN−2**, **0 simultaneous multi-service interventions**.
- D1 TRAIN interventions observed for **5/10 scalable services**. Unobserved: `adservice, checkoutservice, emailservice, paymentservice, shippingservice`.
- B6: all 33 desired/available first-hits were bracketed in TRAIN's sampled 10s data. These are observation intervals; not API timestamps or exact Pod Ready times.
- The B7 frozen TRAIN median bands are compared against **17 VALID service changes**: **9 UP+1**, **7 DOWN−1**, **1 bulk DOWN−2**. VALID DOWN−1 is strictly **out-of-support**.
- For the 9 VALID UP+1 cases, **9/9** first-observed desired intervals overlap a TRAIN-derived median interval, while **6/9** first-observed available intervals overlap a TRAIN-derived median interval. This is **NOT** statistical coverage or causality; B4 VALID is sparsely sampled (10, 20, or 40 sec between selected samples).
- The three non-overlapping available transitions are `currencyservice` at +300 and +1320 and `productcatalogservice` at +1320 in the representative VALID run. This does NOT prove a fitted statistical model failed: there is no fit here, and the comparison is deliberately a stringent diagnostic.

## 2. Service-specific interval evidence, UP+1 only

| Service | TRAIN runs | Desired median bracket (s) | Available median bracket (s) | Desired→Available paired bound median (s) | Independent runs? |
|---|---:|---:|---:|---:|---|
| `cartservice` | 1 | 9–19 | 39–49 | 20–40 | NO |
| `currencyservice` | 4 | 10–20 | 22.5–32.5 | 0–20 | YES (exploratory) |
| `frontend` | 4 | 6–16 | 24–34 | 10–30 | YES (exploratory) |
| `productcatalogservice` | 1 | 8–18 | 13–23 | 0–15 | NO |
| `recommendationservice` | 1 | 4–14 | 74–84 | 60–80 | NO |

**Interpretation:** The paired difference interval uses `max(0, available_lower − desired_upper)` and `max(0, available_upper − desired_lower)` for each *same action*, then takes group medians. It does not subtract marginal medians. Bounds are not full uncertainty intervals; 10s discretization, shared run-level effects, uncertain API action timestamps and missing true Pod readiness remain.

**Example:** `recommendationservice` UP+1 appears to require an additional **60–80s** between observed desired target and observed available target in the one independent NHPP TRAIN run (2 events). This is a strong target for replication, **not** a calibrated universal service startup constant.

## 3. VALID sampling caveat and direct check

`M73_B4_RESULTS.zip` records comparison samples at nominal offsets `0,10,20,30,40,60,80,120s`; underlying raw K3s samples occur roughly +3s later. For `recommendationservice` UP 2→3 at t=810, B4 has available=2 at actual +83s and available=3 at actual +123s. Therefore the transition is observed only in **(83,123]s**, NOT exactly at +120s. This wide interval overlaps the exploratory TRAIN median (74,84] by roughly one second. No exact causal latency can be inferred from this alone.

## 4. Scientific decision: do not patch simulator physics yet

**Known:** 2-stage distinction is needed: action request → observed desired target → observed available target. Field `.status.availableReplicas` is NOT Pod Ready; Kubernetes applies `minReadySeconds` and non-terminating Pod eligibility. The measured scheduled metadata timestamp is not a verified API-write timestamp.

**Not identified:** Pending/preparing/scheduling vs image pulling/startup/readiness vs availability, the command propagation distribution under concurrent scaling, the response to one-step DOWN−1, and all five unobserved services. An ordinary constant-delay patch would confound those mechanisms and overfit the one-run services.

## 5. Pre-registered targeted K3s evidence campaign

Companion `m73_b7_targeted_experiment_manifest.csv` has **10 intervention-versus-HOLD pairs** (20 planned runs), with 600s planned per run, fixed exogenous workload within each pair and nominal action at t=240s. These are **proposed experiments**, not launched. This duration is a planned starting point; extend if response is right-censored or a run cannot reach stable baseline.

1. **P0:** replicate `recommendationservice` and `cartservice` UP+1 across Pareto/ONOFF with complete Pod readiness telemetry.
2. **P1:** obtain UP+1 action support for the five never-scaled services (`adservice`, `checkoutservice`, `emailservice`, `paymentservice`, `shippingservice`).
3. **P0/P1:** record first legal DOWN−1 cases for `frontend` and `currencyservice` (rather than bulk DOWN−2).
4. **P0:** probe concurrent `frontend+recommendationservice` UP+1 under a strict cluster pod/CPU/memory budget.

**Safety and reproducibility controls:** run only on the test K3s namespace after checking spare pod/CPU/memory budgets and permitted workload load; never apply simultaneous experiments on the same cluster; do not assume the 3-node K3s has spare capacity. Paired HOLD must use the same initial replica vector, same load-generator schedule and seed, same instrumented services, same deployment manifests, and a reset/washout between runs. Randomize intervention/control execution order and action phase across subsequent replications; don't freeze all actions to 300/810/1320 as in D1. Record real API request/response UTC and monotonic timestamps, Deployment `spec.replicas`, `status.readyReplicas`, `status.availableReplicas`, Pod creation/scheduled/containersStarted/Ready/deletion, and sampled metrics with provenance. Collect Istio **destination** counts separately from sampled Jaeger spans (not interchangeable), plus memory and RX/TX across interventions.

New evidence must be stored in **a new prospective TRAIN extension** (e.g., D3), with run IDs, workload generator version, commit SHA, cluster metadata, and pre-registered gate thresholds. **Never retroactively merge selected D2 diagnostics into frozen D1 TRAIN or tune parameters on D1 VALID.**

## 6. Deployment gate before PPO105D

- **Gate C1:** Train-only empirical intervals predict desired and available responses on untouched validation across 10 services and multiple action patterns, with calibrated uncertainty and no invented timestamps.
- **Gate C2:** source-guided stage metrics are reconciled into the exact frozen Jaeger-oriented GAT 10 node / 3 dynamic edge feature contract under action, with per-feature missingness and units; no silent zero fill for missing RPC spans.
- **Gate C3:** memory/net_rx/net_tx and latency under scale interventions observed or validated by held-out interventions. In the current twin they remain unavailable.
- **Gate C4:** multi-service actions, pod budget, queue and startup timing plus valid PPO 1-step actions are consistently implemented.
- **PPO:** remain NO-GO while any necessary 105D observation field is unsupported.

## 7. Exact runnable reproduction

```bash
python3 M73_B7_TRAIN_VALID_INTERVAL_AUDIT.py --b6 M73_B6_RESULTS.zip --b4 M73_B4_RESULTS.zip --out-dir artifacts/m73_b7_analysis
```

Expected summary: `9/9` desired and `6/9` available interval overlaps; `training_authorized=False`. The code **only reads those two user-provided ZIPs**, not local D1 TEST.

## 8. Sources and interpretation

- Kubernetes Deployment API reference: `.status.readyReplicas` and `.status.availableReplicas` are different, and available requires Ready for `minReadySeconds`. See https://kubernetes.io/docs/reference/kubernetes-api/apps/deployment-v1/
- Kubernetes Pod lifecycle and Ready condition: https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/
- Interval-censored observations do not identify exact event times. Infer interval-valued outcomes until higher-frequency event timestamps are collected.

