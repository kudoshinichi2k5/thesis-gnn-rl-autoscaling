# M7.3-B4 — Research decisions after the uploaded B3 timing/READY report

**Evidence analyzed:** `m73_b3_timing_ready_report.json`, D1 factual replay bundle, existing M7.3 source, and official Kubernetes, Prometheus and OpenTelemetry documentation. The B4 script included with this note is read-only and has been tested with synthetic TRAIN/VALID fixtures and a denial test for TEST split. **PPO 105D: NO-GO.**

## 1. Confirmed measurements (not interpretation)

- TRAIN Pareto `294e916740b8975d3498` changes only `productcatalogservice`, at 300s (1→2), 810s (2→3), 1320s (3→1). Two simulation-vs-real availability mismatches involve this service.
- VALID Pareto `2d98c92cf406e07a4533` has 4 multi-service action moments at 300/810/1320/1830s and changes five distinct services: frontend, cartservice, currencyservice, productcatalogservice, recommendationservice. Twenty-six mismatches occur on these services near scaling.
- The TRAIN/VALID intervention-support difference applies only to **these representative runs**, not all 11 D1 TRAIN executions. Confirm available action support in the remaining TRAIN runs before deciding to collect new data.
- Raw telemetry values are sampled every 10 seconds with a fixed +3s phase relative to `meta.start`; the replay uses nearest metric samples up to ±5s to compare at bin endpoint. This does **not** establish −20s clock drift.
- Median correlation for 14 Jaeger-traced edges is 0.047 TRAIN / 0.070 VALID at nominal 10s, rises to 0.232 / 0.329 for a **hypothetical** −20s shift and is higher at 30s/60s aggregation. A lag chosen to improve correlation is **not** proof of correct measurement semantics, nor permission to shift any training timestamps.
- `client_requests.csv` is present in selected TRAIN folder but absent in selected VALID folder. B3 omitted checking `t_start`/`t_end` because its generic timestamp-key list excluded those names. B3's empty timestamp preview is *not* evidence of an empty TRAIN client log. This is fixed in the separate B4 read-only diagnostic.

## 2. Competing explanations to discriminate

**H1 — Action semantics mismatch:** Simulator implements synchronous desired vector change using repeated ±1 calls, while Kubernetes has status-controller reconciliation, Pod creation, initialization, readiness, termination and Deployment availability semantics. D1 `node_metrics.replicas` is **Deployment availableReplicas**, not necessarily Pod Ready; `replicas_desired` should be compared to recorded targets before inferring slow readiness. Do not calibrate nominal startup delays from VALID.

**H2 — Workflow-phase mismatch:** `SessionWorkload` is driven by exogenous arrival sessions, but the downstream operation sequence, response-dependent pacing and exponential think time are reconstructed, not identical to historical Locust service requests. Stage `enqueue` is also not the Jaeger **server span start** event. Thus 10-second correlation can be weak even if aggregate means are proportional.

**H3 — Measurement-population mismatch:** Sampled Jaeger spans versus simulated *all* invocations do not have an identified conversion. A pooled ratio ≈ 0.101 from TRAIN cannot be labeled tracing sample probability. There is no observed Jaeger server-span edge `cartservice→redis-cart` in the two investigated runs. No simulated memory/RX/TX observables exist under arbitrary counterfactual scaling states.

## 3. What B4 calculates on WSL raw D1 and existing evidence

- Correct client operation `t_start`/`t_end` row counts, endpoint/status breakdown and observed time ranges (no client IDs or user payloads exported).
- Exogenous arrival event counts, explicitly separate from response-dependent client operations.
- Targeted per-action tables comparing real `replicas_desired`, real `replicas` (= available), and simulated ready at t+10/20/30/40/60/80/120s, with the true raw sample timestamp. These comparisons are *diagnostic*, not a readiness gate.
- Which services have action evidence in the representative TRAIN versus VALID run, and optionally across *explicitly supplied additional TRAIN runs*.
- A single JSON and CSV output; no simulator code, reward, timestamps or TEST read; training flag stays false.

## 4. Decision protocol

1. If real desired differs from the recorded replica target around action times, investigate event/API timing and metadata, **not** startup delay fitting.
2. If real desired matches but real available differs from simulated ready, seek Pod lifecycle event timestamps and actual Deployment availability semantics; use **TRAIN-only** interventions for model calibration and frozen VALID for checks.
3. If client `t_start` data is adequate in TRAIN, compare *operation-level* starts to modeled operation starts on TRAIN only. If unavailable or VALID is missing, explicitly report this observation limitation. Never use realized client operations as exogenous future RL input.
4. If TRAIN cannot support downstream multi-service transitions after checking all 11 TRAIN executions, report non-identifiability and design **targeted, safety-bounded TRAIN interventions** (not retrospective VALID tuning), or keep the 105D policy blocked. All action tests should compare HOLD/UP/DOWN on matched workload/initial state while preserving D1 TEST sealed.
5. Even successful READY/timing diagnosis will **not** certify frozen GAT–GRU 10+3 because memory, network and Jaeger-equivalent rate/latency features remain missing.

## 5. Reading relevant research

- Kubernetes Deployment API: `availableReplicas` counts non-terminating Pods available after `minReadySeconds`, which is not identical to current desired replicas or a simulator's `ready` variable. https://kubernetes.io/docs/reference/kubernetes-api/apps/deployment-v1/
- Prometheus querying basics: evaluation time and most recently available samples can differ; query timestamps alone do not identify span start time. https://prometheus.io/docs/prometheus/latest/querying/basics/
- OpenTelemetry sampling SDK and specifications: parent-based sampling makes conversion from all invocations to observed spans nontrivial. https://opentelemetry.io/docs/languages/go/sampling/
- Sinan (ASPLOS 2021): long-term queue buildup and QoS after resource actions matter beyond instantaneous CPU/READY averages. https://www.csl.cornell.edu/~delimitrou/papers/2021.asplos.sinan.pdf
- AGAR (2026 preprint): microservice what-if analysis focuses on resource intervention and SLO feasibility, not just observational trace matching. https://arxiv.org/abs/2610.36636

**Next research milestone:** M7.3-B4 action-support/operation-log audit on original D1 raw files → determine whether action-timing discrepancy is a label/measurement issue or genuinely missing dynamic effects → check coverage across authorized D1 TRAIN executions → decide if targeted instrumentation/interventions are required. **105D NO-GO remains unchanged.**
