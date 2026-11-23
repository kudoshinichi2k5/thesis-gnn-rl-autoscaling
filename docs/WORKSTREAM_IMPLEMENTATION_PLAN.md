# WORKSTREAM IMPLEMENTATION PLAN: Shared Two-Head Supervised Pipeline + PPO Integration

**Principal Research Engineer for GAT–GRU & PPO Autoscaling**
**Date: 2026-11-23**
**Status: Implementation In Progress**

---

## Workstream 1: Finalize Shared Two-Head Supervised Pipeline

### Objective
Implement causal per-run sliding windows, TRAIN-only scalers, independent TRAIN/VAL splits, with two-head supervised learning (exogenous arrival RPS + per-service CPU forecasting).

###Status & Tasks

#### 1.1 Causal Per-Run Sliding Windows
- [ ] `forecast_data.py`: Build causal windows from D1 TRAIN runs
  - Windows must NOT read future target values
  - Window indices: t0..t0+W (input), t0+W+1..t0+W+H (target)
  - Warmup drop: first 60s (6 steps) excluded
  - Per-run slides: no cross-run mixing
  
#### 1.2 TRAIN-Only Scalers & Independent TRAIN/VAL Splits
- [ ] Scaler fit on TRAIN only, applied to both TRAIN & VAL
- [ ] Split fingerprint: documented and stable
- [ ] VAL never sees scaler calibration data
- [ ] Validation: no leakage test

#### 1.3 Global Arrival Forecasting + Per-Service CPU
- [ ] Two-head output shapes: demand [B,H,1] + cpu [B,H,11,1]
- [ ] Shared GAT-GRU layers + independent output heads
- [ ] Shared loss: Huber on scaled targets, balanced weights

#### 1.4 Checkpoint Metadata & Reproducible Inference
- [ ] Checkpoint schema: data_contract + model weights + scaler
- [ ] Inference: frozen checkpoint load → predict() call
- [ ] No re-fitting, no fine-tuning assumptions

---

## Workstream 2: K3s/Locust Exogenous Arrival Verification

### Objective
Verify how the actual K3s experimental controller can observe historical exogenous arrivals without future-reading or metric substitution.

### Status & Tasks

#### 2.1 Instrumentation Review
- [ ] Read actual K3s setup (`k8s-manifests/`, load-testing configs)
- [ ] Identify: Locust script → what HTTP event trace it produces
- [ ] Identify: What D1 data source matches (arrival_trace_csv vs client_requests_csv)
- [ ] Document exact sampling: Istio 10% sampling → effective per-service coverage?

#### 2.2 Missing Instrumentation Report
- [ ] If unavailable: document exact missing components
- [ ] If RPS/latency/memory NOT available: list fallback observations
- [ ] Do NOT fabricate; do NOT substitute metrics silently

---

## Workstream 3: PPO Inference Interface Update

### Objective
Extend PPO observation to +30/+60-second forecasts (2x and 6x bins) alongside 65 reactive features.

### Status & Tasks

#### 3.1 Forecast Values Extraction
- [ ] Extract +30s: forecast bins [1,2,3] from 6-bin horizon
- [ ] Extract +60s: full 6-bin forecast
- [ ] Stack into observation: [demand_+30, demand_+60, cpu_per_svc_+30 (11 values), cpu_per_svc_+60 (11 values)]
- [ ] New observation shape: 65 + 1 + 1 + 11 + 11 = 89 dimensions

#### 3.2 Observation Shapes & Tests
- [ ] Update `twin_observation.py` to include forecast layers
- [ ] Update test: `test_ppo_training_interface.py` for new shape
- [ ] NO changes to reward or simulator dynamics

---

## Workstream 4: Test on Actual D1 TRAIN/VALID Evidence

### Objective
Reproduce pipeline on real data: timestamp alignment, graph topology, scaler consistency, target shapes, frozen inference, no leakage, action-conditioned observations, static-graph ablation.

### Status & Tasks

#### 4.1 Data Loading & Preprocessing
- [ ] Load D1 TRAIN runs: check timestamp alignment within ±1s
- [ ] Verify service list: 11 services match SERVICES constant
- [ ] Verify edge list: 15 static edges match STATIC_EDGES constant
- [ ] Check arrival_trace.csv → exogenous RPS derivation
- [ ] Check service_metrics.csv → CPU derivation

#### 4.2 Scaler Consistency
- [ ] Fit scaler on TRAIN only
- [ ] Apply to both TRAIN & VALID
- [ ] Verify: no NaN/inf in scaled features
- [ ] Verify: same scaler parameters on second load

#### 4.3 Two-Head Loss & Target Shapes
- [ ] Window target shapes: demand [B,H,1], cpu [B,H,11,1]
- [ ] Shared loss computation works
- [ ] No dimension mismatches in backward pass

#### 4.4 Frozen Inference Interface
- [ ] Load checkpoint with frozen GAT-GRU
- [ ] Call predict(X_scaled, source_units='sampled')
- [ ] Output shapes match: demand + cpu
- [ ] No gradient computation

#### 4.5 No-Leakage Validation
- [ ] VALID windows never use TRAIN scaler calibration statistics
- [ ] Split fingerprint stable across runs
- [ ] Manifest SHA-256 stable

#### 4.6 Action-Conditioned Observations
- [ ] From frozen forecast + replica counts: build 89-d observation
- [ ] No feedback of action back into DL input
- [ ] Observation consistent across repeated calls

#### 4.7 Static-Graph Ablation
- [ ] Run with edges=STATIC_EDGES (normal)
- [ ] Run with edges=[] (ablated)
- [ ] Both execute without error
- [ ] Outputs have same shape, different values

---

## Workstream 5: Checkpoint & Baseline Preservation

### Objective
Preserve old 10+3 checkpoint as historical baseline; implement no local training.

### Status & Tasks

#### 5.1 Baseline Checkpoint
- [ ] Locate old checkpoint (10+3 architecture)
- [ ] Archive with metadata: SHA-256, schema version, date
- [ ] Do NOT retrain; do NOT modify weights

#### 5.2 NO Local Training Policy
- [ ] Confirm: source code has no `.learn()` calls for PPO
- [ ] Confirm: no fine-tuning loop for DL
- [ ] Confirm: notebooks are diagnostic-only

---

## Blockers & Dependencies

### External Blockers

1. **D1 TRAIN/VALID Package Availability**
   - Needed for: Workstream 4 (actual data tests)
   - Status: Check if available in `dataset/`

2. **K3s Instrumentation Access**
   - Needed for: Workstream 2 (verify exogenous arrivals)
   - Status: Check actual setup in `k8s-manifests/`

3. **Historical Checkpoint Location**
   - Needed for: Workstream 5 (preserve baseline)
   - Status: Locate in `artifacts/`

---

## Deliverables (Ordered)

### After Workstream 1
- ✓ Fixed test file: `test_shared_two_head_gatgru.py`
- [ ] Data loading module: causal windows, scalers, splits
- [ ] Integration tests: shapes, loss, no leakage

### After Workstream 2
- [ ] Instrumentation report: exogenous arrival sources in K3s setup
- [ ] Blockers doc: missing instrumentation (if any)

### After Workstream 3
- [ ] Updated `twin_observation.py`: 89-d observation
- [ ] Updated tests: `test_ppo_training_interface.py`

### After Workstream 4
- [ ] Test results: D1 TRAIN/VALID validation
- [ ] Evidence: timestamps aligned, topology verified, scaler consistent
- [ ] Frozen inference verification

### After Workstream 5
- [ ] Baseline archive: old 10+3 checkpoint preserved
- [ ] Final report: GO/NO-GO for Kaggle DL adaptation run

---

## Notes

- **NO PPO training**: Only inference interface prep
- **NO retraining DL**: Only checkpoint load + validation
- **NO sealed TEST access**: Never break test/eval separation
- **Vietnamese reports**: All final summaries in Vietnamese
- **Exact blockers**: Report specifics, not generic limitations

---

**Next Step:** Proceed to Workstream 1.1 - Implement causal sliding window loader for D1 TRAIN
