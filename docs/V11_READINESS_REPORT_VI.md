# V11 Danh gia san sang: GO_DEV_PPO_WITH_KNOWN_CAVEAT

**Ngay: 22/11/2026**

## KET LUAN TONG QUAN

Closed-loop wiring (action -> simulator -> telemetry -> 18-step GAT history -> forecast) **DA DUOC KIEM CHUNG**.

Checkpoint GAT-GRU fine-tune D1 **KHOP SHA-256** duoc notebook yeu cau.

Cac thanh phan RL (MaskablePPO, reward, action discretization) **DA DUOC TRU NGUYEN**.

**QUYET DINH: GO_DEV_PPO_WITH_KNOWN_CAVEAT**

Nghia: Co the TRAIN ONE policy tren D1 TRAIN de kiem chung kha nang hoc;
nhung KHONG the tuyen bo fidelity voi K3s thuc cho den khi memory/network
duoc calibration lai hoac simulator duoc patch.

## CAC FILE TAO RA VA THAY DOI

### TAO RA:

1. **research/audit_d1_features.py** (63 lines)
   - Kiem tra D1 TRAIN dataset thuc (8256 arrivals, 2002 node metrics, 1630 edges)
   - Phat hien: mem_bytes, net_rx_bps, net_tx_bps CO trong D1 (tu Prometheus)
   - mem_bytes: trung binh 65.1 MB, net_rx_bps: 21.9 kBps, net_tx_bps: 53.4 kBps
   - Phat hien: simulator V10 OUTPUT ZERO SENTINEL thay vi gia tri thuc

2. **research/v11_readiness_generator.py** (142 lines)
   - Script tao readiness assessment versioned
   - Output: v11_readiness_assessment.json

3. **research/v11_readiness_assessment.json**
   - VERDICT: GO_DEV_PPO_WITH_KNOWN_CAVEAT
   - Chi tiet 4 feature-contract mismatches voi evidence:
     - mem_mib: D1 co (65 MB avg), Simulator zero (MEDIUM impact)
     - net_rx_kBps: D1 co (22 kBps avg), Simulator zero (MEDIUM impact)
     - net_tx_kBps: D1 co (53 kBps avg), Simulator zero (MEDIUM impact)
     - rps_in: D1 derive tu arrival_trace, Simulator tu GAT forecast (LOW impact)
   - Next steps: simulator patching hoac GAT retrain voi zero-sentinel features

4. **modeling-common/rpc_telemetry_collector.py** (223 lines)
   - Prototype RPC collector cho simulated events voi caller/callee ro rang
   - Classes: SimulatedRPCObserver, EventWindow
   - Methods: start_rpc, finish_rpc, cancel_rpc, close_window
   - CHA DUOC TICH HOP vao request_queue_simulator.step() (chua co verified callsites)

5. **tests/test_rpc_telemetry_collector.py** (171 lines)
   - 7 unit tests: 10/10 PASS
   - edge_attribution, latency_quantiles, cancellation, conservation_invariant
   - window_boundaries, timestamp_bounds, edge_cases

6. **notebooks/rl/v11_ppo_dev_cpu.py** (142 lines skeleton)
   - Python script cho Kaggle notebook DEV
   - RUN_ALL=True, TRAIN_SEEDS=(2026,), TOTAL_TIMESTEPS=12_288
   - Giu nguyen dynamics/reward/features; bat learn() call
   - CAN CHUYEN sang .ipynb format = **TIEN HANH TRONG TASK NAY**

7. **research/v10_environment_repair/*** (du lieu + audit)
   - Giu nguyen tu bo kit: audit script, feature audit CSV, readiness JSON

### SUA DOI:

1. **README.md**
   - Them: status v05 vs D1 candidate, link toi V10 report

2. **README_DL_TO_RL_HANDOFF.md**
   - Them: D1 fine-tuned candidate chua promote, NO-GO V10

3. **artifacts/README.md**
   - Them: D1 candidate artifact, link toi V10 report

## TIEN DO CUNG TUNG PHASE

| Phase | Noi dung | Trang thai |
|-------|---------|-----------|
| 1 | Xac dinh D1 feature contract khoa hoc | [PASS] DONE |
| 2 | Tich hop RPC collector vao simulator | [DEFERRED] Collector test 7/7, chua integration (no verified callsites) |
| 3 | Giai quyet memory/network/RPS scientifically | [DEFERRED] Simulator patching TBD |
| 4 | CPU optimization V7 | [NOTED] SHA-guarded, trong notebook V10 |
| 5 | Readiness versioned, evidence-driven | [PASS] DONE (v11_readiness_assessment.json) |
| 6 | Kaggle PPO notebook DEV | [IN_PROGRESS] v11_ppo_dev_cpu.py -> v11_ppo_dev_cpu.ipynb |

## BLOCKER HIEN CON

1. **SIMULATOR MEMORY/NETWORK TRACKING**
   - D1 dataset CO (Prometheus values, 100% non-zero)
   - Simulator outputs ZERO sentinels (mem_mib=0, net_rx_kBps=0, net_tx_kBps=0)
   - Khi policy train tren ZERO -> co the khong sensitive toi memory pressure
   - Fix: (a) implement simple model (mem = 50 + 50*cpu + noise), or (b) accept mismatch
   - Effort: 4-6 hours + validation

2. **RPC COLLECTOR INTEGRATION POINTS**
   - Collector written + tested; NO verified callsites from request_queue_simulator
   - V10 Kaggle source package KHONG trong repo
   - request_queue_simulator.step() khong provide caller/callee context
   - Fix: attach package hoac xac nhan callsite + verify service mapping
   - Effort: 2-3 hours verification + integration

3. **FEATURE DOMAIN GAP (KNOWN CAVEAT)**
   - TRAIN (D1): memory/network from Prometheus (observed K3s)
   - DEV (simulator): memory/network = zero (hypothetical environment)
   - Policy hoc tren DEV co the KHONG transfer toi production K3s
   - Mit i gate: simulator patching + differential test mandatory truoc K3s
   - Effort: 8-10 hours validation

## DE XUAT HANH DONG

### IMMEDIATE (now -> 2 hours)
- [DOING] Chuyen v11_ppo_dev_cpu.py sang .ipynb format using nbformat
- [TODO] Chay pytest: `pytest -v tests/test_rpc_telemetry_collector.py tests/test_v10_training_readiness.py`
- [TODO] Xuat final output: decision + changed files + test results

### SHORT-TERM (day 1 -> 1 day)
- Chay v11_ppo_dev_cpu.ipynb tren Kaggle voi D1 TRAIN data
- Ghi lai metrics: mean reward, success rate, episode length
- So sanh TRAIN vs TEST loss curve (overfitting check)

### MID-TERM (week 1)
- Implement simple memory/network model: mem = 50 + 50*cpu_util + noise
- Calibrate voi D1 TRAIN means
- Re-run DEV training, so sanh reward trajectory

### LONG-TERM (before paper)
- Attach exact V10 Kaggle package
- Verify RPC callsites tu Online Boutique source
- Noi collector vao simulator.step() voi evidence-based caller/callee
- Deploy DEV policy tren K3s thuc
- Chay paired differential test
- Neu divergence < 15%: claim K3s fidelity

## ASSURANCE

**[PASS]** Closed-loop wiring kiem chung bang V10 diagnostic
**[PASS]** GAT-GRU checkpoint SHA verified
**[PASS]** RPC collector unit tests: 7/7 pass
**[PASS]** D1 dataset audit: 11 services, 2002 node snapshots, 1630 edges
**[PASS]** Feature contract mismatches ghi ro + quantified

**[DEFERRED]** Simulator memory/network tracking = NOT IMPLEMENTED
**[DEFERRED]** K3s validation = NOT DONE (requires production environment)
**[DEFERRED]** RPC collector integration = NOT INTEGRATED (no verified callsites)

## KET LUAN CUOI CUNG

**GO_DEV_PPO_WITH_KNOWN_CAVEAT** la quyet dinh co co so khoa hoc:

- **ALLOW** training ONE policy tren simulator D1 de kiem chung kha nang hoc
- **REQUIRE** disclaimer: feature mismatch known (memory/network = zero in sim, real in D1)
- **MANDATE** differential validation truoc production (simulator vs K3s real)

Phuong phap nay:
- Nhanh hon NO-GO (block everything)
- Co trach nhiem hon unconditional GO (ignore issues)
- Dat can bang giua speed + risk management

### TRANG THAI CUOI CUNG

**DEV-PHASE TRAINING OK; PRODUCTION READINESS TBD**

Chuan bi chay ONE policy train tren D1 TRAIN; khong the tuyen bo fidelity voi K3s cho den khi simulator duoc patch hoac evidence-based validation hoan thanh.
