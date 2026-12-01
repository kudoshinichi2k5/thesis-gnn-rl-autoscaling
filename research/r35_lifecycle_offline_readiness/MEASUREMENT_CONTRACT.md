# R35-B3 offline measurement contract

**Live status: NO-GO.** This is an offline reducer for existing JSON snapshots/watch envelopes. It has no Kubernetes client, workload entrypoint or cluster write. It is not a certified live collector. Historical R31 HOLD remains **FAILED/NO-GO** and UP remains **FAILED/SAFETY_CENSORED**.

## Source and interpretation

| Signal | Raw field/source | Interpretation and missingness |
|---|---|---|
| Pod identity/placement | Pod `metadata.uid`, `ownerReferences`, `resourceVersion`, `spec.nodeName` | UID is required; missing RV/owner/node is explicit. RV is opaque: equality deduplicates, no numeric ordering. |
| Deletion/conditions | Pod `metadata.deletionTimestamp`, `status.conditions` | Observation of API state only. Missing terminal sample remains censored. |
| Application end | Pod `status.containerStatuses[*].state.terminated.finishedAt` | Current state only. `lastState.terminated` and restart count are retained separately; prior restart is not present termination. |
| Native Istio sidecar end | Pod `status.initContainerStatuses[istio-proxy].state.terminated.finishedAt` | Separate from app end. Missing init status is missing, not zero. |
| Endpoint withdrawal | EndpointSlice `endpoints[*].targetRef.uid`, `conditions.ready/serving/terminating` | `ready=false` and `serving=false` are separate observations. `terminating=true, serving=true` remains serving. Missing slice list blocks withdrawal inference. Neither proves request drain. |
| API disappearance | Complete Pod list or Pod watch `DELETED` | List absence gives interval `(last_seen, first_absent]`; `DELETED` is an API event only. Neither proves container end or resource release. |
| Scheduler request occupancy | `effective_request(spec)` over observed Pod objects | Full Pod regular containers + restartable init sidecars + init peak + overhead. Missing requests remain unknown. API disappearance is not independently certified scheduler release. |
| Measured CPU | Per-container cumulative CPU seconds and source timestamp | Rate is counter delta / time delta in cores. First sample, stale sample and reset produce missing rate; no inference of release. |
| Client work | Top-level request IDs, starts, completions, errors, censoring | Fixed registered start cohort `[start, stop)`; completions counted before drain end. In-flight client requests are not cluster-wide queue. |

Every normalized row preserves observation epoch and source epoch when supplied. Source clock and observer clock need independently bounded offset before subtracting them. Watch disconnect/error creates an explicit gap; intervening events are ignored until a complete Pod **and** EndpointSlice list resync. Transition intervals crossing a gap are marked censored. Duplicate RV and stale observation timestamps are ignored. The reducer never fabricates a terminal event for deletion, missing object or watch gap. A sample whose source timestamp follows its observation timestamp is marked ambiguous. Snapshot cadence is input-dependent and must be measured from raw observation epochs; none is assumed here.

## R31 safety and measurement semantics

`load-testing/workload_measurement_contract.py` computes each dispatch lag from **one loadgen monotonic clock**: dispatch monotonic time minus (trace origin monotonic time + scheduled offset), clamped at zero. `locustfile.py` records at dispatch decision, not request completion. The controller guard is cumulative **maximum** dispatch lag >100 ms. The separate 30-second rolling p99 uses dispatch epoch, at least 20 samples and sorted-index `floor(.99*(n-1))`; it does not replace the maximum guard. The remote health sample has a 30-second source-age ceiling and a 15-second progress ceiling. These definitions, population and ceilings are unchanged.

R31 UP raw trigger recorded cumulative max **108.79178745437912 ms** over 739 dispatches, while rolling p99 was **67.35458821060547 ms** over 99. Its cause is **UNKNOWN** from archived evidence. No causal attribution to scaling, polling or CPU is supported. R31 HOLD generated a `STOPPED_VERIFIED` final receipt; the at-run backend treated this as ingestion error. Current candidate backend accepts this terminal status only with final receipt, dead owner and closed recorder. This prospective code fix does not reclassify the historical HOLD.
