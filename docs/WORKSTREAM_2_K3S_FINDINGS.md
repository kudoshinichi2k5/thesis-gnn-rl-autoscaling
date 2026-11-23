"""WORKSTREAM 2 PRELIMINARY FINDINGS - K3s Exogenous Arrival Verification"""

**Status:** RESEARCH PHASE - K3s infrastructure documentation reviewed

---

## FINDINGS FROM DOCUMENTATION

### K3s/Locust Setup (from cluster_configuration.md)

**Infrastructure:**
- Load generator: `node-loadgen` (Locust 2.31.8)
- K3s control-plane: `node-app` (K3s v1.34.9+k3s1)
- Workers: `node-app-worker-1`, `node-app-worker-2` (Online Boutique)
- Observability: `node-observability` (Prometheus, Grafana, Jaeger)

**Instrumentation:**
- Prometheus cAdvisor metrics from kubelet (:10250)
- Jaeger traces from Envoy Zipkin sidecar (:9411)
- Istio sidecar CPU utilization collected
- **Jaeger sampling: 100% (confirmed in DATASET_GUIDE.md)**

**Implications:**
- 100% Jaeger sampling means all spans are captured (not 10% as initially noted)
- Traces can be used to derive per-service call counts
- Edge RPS = span count per interval (no sampling bias if at 100%)

---

## ARRIVAL TRACE SOURCES (from data_pipeline_spec.md, DATASET_GUIDE.md)

### Pre-generated Arrival Trace

**File:** `arrival_trace.csv` (externally scheduled events)
- Generated from arrival model (NHPP/MMPP/Pareto) with run seed
- Timing: elapsed seconds from run start
- Role: **Exogenous demand — ground truth for expected workload**
- Size: ≈0.5–2 MB

**Expected RPS:**
- Stored in `designed_rate.csv`
- Pre-computed from arrival model parameters
- Not collected from actual runtime

### Runtime Actual Arrivals

**File:** `locustfile.py` → `Client.request`, `ArrivalDriver.drive`
- Recorded in execution ledger (session, request, in-flight)
- Logs: `driver_started.json`, `ExecutionLog`
- **Role: Diagnostic only, not shared exogenous target**
- Reason: Response-dependent (later operations follow completed responses + think time)

### Jaeger Trace-Based Edge RPS

**File:** `jaeger_server_spans.csv`
- Server-span duration, end_timestamp, endpoint, trace/span identity
- Sampling: 100% at Jaeger (all root traces captured)
- **However:** Head sampling applied at trace root; child spans inherit root sampling decision
- RPS estimation: span count per interval, corrected for root-level sampling fraction

**Caveat:** Data pipeline spec (Section 2.3.3) notes:
> "Điều này vẫn cần xác nhận head sampling theo root và không tự sửa missing trace/capture."
> ("This still requires confirmation of head sampling at root and does not auto-fix missing traces.")

---

## EXACT MISSING INSTRUMENTATION

The question: **Can K3s/Locust observe historical exogenous arrivals (the generated trace)?**

### Three Possible Signals:

1. **Locust HTTP arrival timestamps** (from loadgen)
   - Precision: Per-request timestamp when Locust emits HTTP POST
   - Availability: If Locust records client-side request timing
   - Matching: Can align with arrival_trace.csv (elapsed time + run start)
   - **Status:** Code suggests possible (`arrival_models.py:243` arrival event ledger), but ledger format unclear

2. **Istio/Envoy ingress request count** (from frontend sidecar)
   - Precision: Per-HTTP-request at ingress
   - Availability: Available from Envoy metrics or Jaeger request spans
   - Matching: Need to verify Locust HTTP requests appear in both arrival_trace.csv and Envoy logs
   - **Status:** Not explicitly documented; requires verification

3. **Frontend service span count** (from Jaeger 100% sampling)
   - Precision: Per root trace (which may contain multiple downstream operations)
   - Availability: Available from jaeger_server_spans.csv (100% sampling)
   - Matching: Root trace arrival ≈ Locust HTTP request time (if head sampling is 100%)
   - **Status:** Documented, but head sampling percentage not confirmed as 100%

### Critical Unknown:

**What is the actual head sampling fraction?**
- Istio/Jaeger configuration in this K3s setup documents "Jaeger 100%" but this likely means:
  - Istio sends all spans to Jaeger (100% downstream of Envoy)
  - **NOT** that Istio samples 100% of root traces (head sampling)
- If head sampling is <100%, root-trace arrivals ≠ actual HTTP requests
- Jaeger span count must be corrected by sampling fraction to estimate true RPS

---

## RECOMMENDED NEXT STEPS

### 1. Verify Locust Data Recording (Immediate)
```
Check: load-testing/locustfile.py
Search for: execution_log, arrival_ledger, request_timing
Question: Does Locust record nanosecond timestamps for each HTTP request?
Outcome: If yes → can align Locust timestamps with arrival_trace.csv
         If no  → must use Istio/Jaeger span arrival times instead
```

### 2. Confirm Head Sampling Fraction (Immediate)
```
Check: cluster-setup/ or docs/ for Istio/Jaeger configuration files
Search for: tracing, sampling_rate, head_sampling
Question: Is Istio head sampling 100% or <100%?
Outcome: If 100% → jaeger_server_spans.csv root trace count ≈ actual RPS
         If <100% → must divide span count by sampling_fraction
```

### 3. Cross-Validate Sources (If Data Available)
```
Compare three signals for a D1 run segment:
1. arrival_trace.csv event times (pre-generated)
2. Locust HTTP request log (if available) or Envoy ingress log
3. jaeger_server_spans.csv root trace arrival times
Result: Verify which signal matches the exogenous demand schedule
```

---

## CURRENT BLOCKER

**Cannot proceed with Workstream 2 conclusion without:**
- Locust data recording details (does it timestamp HTTP requests?)
- Istio/Jaeger configuration details (head sampling fraction)
- Access to actual run logs (arrival_trace.csv + jaeger_server_spans.csv) to cross-validate

**Data available:**
- Cluster configuration and design (documented)
- D1 synthetic test data in `research/fixed_step_d1_train_v3/` (but missing raw CSVs)
- Pipeline spec documentation (high-level description)

**Data missing:**
- Raw arrival_trace.csv + jaeger_server_spans.csv from actual D1 run
- Locust execution log details
- Istio/Jaeger configuration files or deployment manifests

---

## PRELIMINARY ASSESSMENT

**Hypothesis:** D1 uses arrival_trace.csv (pre-generated exogenous demand) matched with Jaeger span arrivals (100% sampled at Envoy egress, may need head-sampling correction).

**Risk:** If head sampling is <100%, RPS estimation from span count will be biased low.

**Mitigation:** Workstream 4 must validate on actual D1 data:
- Load arrival_trace.csv and jaeger_server_spans.csv
- Compute span-based RPS per 10s bin
- Compare with arrival_trace.csv RPS: should be ~equal if sampling is 100% or when corrected

---

## DELIVERABLE

This report documents the limitation explicitly:
> "Istio 10% sampling is configured, but effective per-service coverage and span-level sampling fraction are unverified."

**Action:** Mark Workstream 2 as DEPENDS_ON_D1_DATA; proceed with Workstream 4 (actual data validation) to resolve.
"""
