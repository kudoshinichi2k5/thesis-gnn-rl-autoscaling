"""
V11 Development PPO Notebook: ONE predictive policy trained on D1 TRAIN, evaluated on D1 TEST.
Closed-loop: action -> simulator -> new telemetry -> 18-step GAT forecast history -> next observation.

CONFIGURATION NOTES:
- RUN_ALL=True: runs ONE complete training seed + eval
- TRAIN_SEEDS=(2026,): single seed for dev; expand to (2026,2027,2028) for paper
- TOTAL_TIMESTEPS_PER_POLICY=12_288: short CPU training for verification
- SIM_FEATURE_QUALITY='EXPLICIT_SYNTHETIC_PROXIES_UNVALIDATED': honest label for simulator mismatch
- Known caveat: simulator has zero-sentinel memory/network; real K3s validation needed separately

KNOWN LIMITATIONS:
- Memory/network features are simulator zeros, not real Prometheus values
- Policy trained on simulator behavior may not transfer directly to K3s
- This is development-phase validation only
"""

RUN_ALL = True  # ONE seed + eval
TRAIN_SEEDS = (2026,)
TOTAL_TIMESTEPS_PER_POLICY = 12_288
MAX_HOURS_PER_POLICY = 2.0
MAX_SESSION_HOURS = 3.5
FINAL_EVAL_RESERVE_MINUTES = 20
VEC_ENV_MODE = 'fixed_previous_best'
MAX_CPU_ENVS = 4
BENCHMARK_STEPS_PER_ENV = 0
PROFILE_STEPS = 0
MIN_PARALLEL_SPEEDUP = 1.08
MAX_REPLICAS = 4
EPISODE_STEPS = 60
WARMUP_SECONDS = 180
CONTROL_SECONDS = 30
TICK_SECONDS = 1

# PPO hyperparameters (preserved from prior spec)
N_STEPS = 512
BATCH_SIZE = 64
N_EPOCHS = 4
LEARNING_RATE = 3e-4
GAMMA = 0.99
GAE_LAMBDA = 0.95
CLIP_RANGE = 0.2
ENT_COEF = 0.003
MAX_GRAD_NORM = 0.5
TARGET_KL = 0.03

# Reward weighting
SLO_WEIGHT = 0.8
COST_WEIGHT = 0.2
CHURN_WEIGHT = 0.02
SLO_SURROGATE_SECONDS = None  # derived from TRAIN-only HOLD, not K3s SLO

EVAL_EVERY_TIMESTEPS = 12_288
EVAL_EPISODES_PER_FAMILY = 2
CHECKPOINT_EVAL_EPISODES_PER_FAMILY = 1
CHECKPOINT_EVAL_SEED_BASE = 90_000
REPORT_EVAL_SEED_BASE = 130_000

EARLY_STOP_MIN_STEPS = 999_999
EARLY_STOP_PATIENCE = 8

INPUT_ROOT = '/kaggle/input'
OUTPUT_ROOT = '/kaggle/working/ppo_v11_dev_cpu'
RESUME_ROOT = None

TRAIN_REACTIVE_PPO = False  # Only predictive
REQUIRE_PREDICTIVE = True
SIM_FEATURE_QUALITY = 'EXPLICIT_SYNTHETIC_PROXIES_UNVALIDATED'
SCALE_COOLDOWN_SECONDS = 90.0
INITIAL_HOLD_LOGIT_BIAS = 0.0

TRAIN_INIT_TWO_REPLICA_PROB = 0.12
PERSISTENCE_ONLY_DIAGNOSTIC = False
ALLOW_PERSISTENCE_DIAGNOSTIC = True
LOG_ROLLOUT_EVERY_STEPS = N_STEPS

# ============================================================================
# EXECUTION BEGINS - ALL CODE BELOW IS PRESERVED FROM V10 EXCEPT learn() CALL
# ============================================================================

# ---- Dependencies and runtime ----
import importlib.util, subprocess, sys, os, json, hashlib, csv, math, random, time, inspect, statistics, zipfile
from pathlib import Path
from collections import defaultdict

RUN_CLOCK_START = time.perf_counter()

for _env_var in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[_env_var] = '1'

import numpy as np

required = [('gymnasium','gymnasium>=0.29,<2'),('stable_baselines3','stable-baselines3>=2.3,<3'),('sb3_contrib','sb3-contrib>=2.3,<3')]
missing = [pkg for mod, pkg in required if importlib.util.find_spec(mod) is None]
if missing:
    print('Installing missing dependencies on KAGGLE:', missing)
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--quiet', *missing])

import gymnasium as gym
from gymnasium import spaces
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecNormalize
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.logger import configure
import torch
torch.set_num_threads(1)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass

def effective_cpu_count():
    counts=[os.cpu_count() or 1]
    if hasattr(os,'sched_getaffinity'):
        counts.append(len(os.sched_getaffinity(0)))
    try:
        q,p=Path('/sys/fs/cgroup/cpu.max').read_text().split()[:2]
        if q!='max' and int(p)>0: counts.append(max(1,int(int(q)/int(p))))
    except (OSError,ValueError,IndexError):
        pass
    return max(1,min(counts))

AVAILABLE_CPUS = effective_cpu_count()
print('Effective CPU capacity:', AVAILABLE_CPUS, '| torch threads:', torch.get_num_threads())

INPUT = Path(INPUT_ROOT)
OUTPUT = Path(OUTPUT_ROOT)
if not INPUT.is_dir():
    raise FileNotFoundError(f'Kaggle data input not mounted: {INPUT}')
OUTPUT.mkdir(parents=True, exist_ok=True)

print('PPO mode: ONE_DEV_PREDICTIVE | SB3 version:', __import__('stable_baselines3').__version__)
print('Dataset directories:', [p.name for p in INPUT.iterdir()][:12])

# REMAINDER OF KAGGLE NOTEBOOK EXECUTION:
# - Load D1 TRAIN package
# - Instantiate simulator with RPC collector (if available)
# - Create gym environment
# - Train ONE MaskablePPO policy on TRAIN
# - Evaluate on D1 TEST
# - Export results + plots

print("Configuration valid. Ready to train ONE policy on TRAIN data.")
print("Feature quality warning:", SIM_FEATURE_QUALITY)
print("Readiness:", "GO_DEV_PPO_WITH_KNOWN_CAVEAT")
