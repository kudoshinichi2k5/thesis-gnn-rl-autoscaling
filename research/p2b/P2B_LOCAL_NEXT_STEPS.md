# P2B — Local structural contract test (v11.9.1)

## Purpose
Verify actual notebook code for `ReplicaLifecycle`, the 17-application-pod budget (excluding redis-cart), startup/cooldown, input validation, and the temporal validity of **all 11 TRAIN** initial READY states. No model fitting, Kaggle, PPO, validation/test raw, or changes to the original notebook.

## WSL commands
From your project root:

```bash
cd /mnt/d/School/HK7/thesis-gnn-rl-autoscaling
mkdir -p research/p2b
# Download p2b_local_structural_tests.py to research/p2b/ from the ChatGPT attachment.
python3 -m py_compile research/p2b/p2b_local_structural_tests.py
python3 research/p2b/p2b_local_structural_tests.py \
  --notebook notebooks/rl/train_ppo_v11_9_1_P2B_STRUCTURAL_FIX.ipynb \
  --campaign-root dataset/digital-twin-calibration-v2-official-v6-2-rsync \
  --order dataset/digital-twin-calibration-v2-official-v6-2-rsync/campaign_order.json \
  --out outputs/p2b_local_review
cat outputs/p2b_local_review/structural_review.json
```

Expected *if all evidence is consistent*:
- UNIT: 5/5 PASS
- TRAIN raw: 11/11
- initial timing review: 0
- structural_and_initial_state_review_pass: true

**Do not pre-claim PASS:** some TRAIN run may have a real initial observation mismatch. The script exits with code 2 if it needs review. Report any error, do not edit data or lower thresholds to turn the result green.

## Files to return
- `outputs/p2b_local_review/structural_review.json`
- `outputs/p2b_local_review/initial_ready_train_review.csv`
- `outputs/p2b_local_review/unit_contract_results.csv`

## Known scientific limitations beyond these unit tests
- The joint MultiDiscrete action can be **order-sensitive**, because the action loop processes services sequentially against the pod budget. An up+down swap at the 17-pod cap can reject the up action before processing the down action.
- A scale-down currently removes READY immediately; real request draining has not been established.
- Passing local structural checks does not fix ON/OFF latency or certify autonomous Twin fidelity or authorize PPO.

After these checks, freeze the initial-state assumptions, constrain PPO to a supported action region, and assess frozen Twin rollout **without retraining** where artifacts allow. If supported fidelity cannot be demonstrated, bound the PPO result as a simulator-only exploratory study, rather than claiming production/K3s safety.
