"""Load allowlisted definitions from the actual frozen notebook, never execute cells.
API: load_runtime(notebook=None, predictor=None, repo=None) -> isolated globals dict.
No data access, fitting, training, subprocess, or notebook top-level evaluation.
"""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE.parent / 'INDEPENDENT_EVALUATION_PROTOCOL'
NOTEBOOK = 'GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb'
DEFINITIONS = {
    13: ('planned_counts', 'lag_matrix', 'trailing', 'pressure', 'qos_features',
         'sensors', 'ReducedCore', 'build_action_mask', 'build_raw_observation',
         'policy_observation', 'ReducedPPOEnv'),
    15: ('MixedInitialPPOEnv', 'PersistencePPOEnv', 'heuristic_action', 'make_env',
         'evaluation_scenario', 'physical_replica_seconds', 'compare_episode'),
}

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def load_lock():
    lock = json.loads((PROTOCOL / 'protocol_lock.json').read_text(encoding='utf-8'))
    for name, digest in lock['vendor_sha256'].items():
        if sha(HERE / 'independent_vendor' / name) != digest:
            raise ValueError('Vendor source changed: ' + name)
    if sha(PROTOCOL / 'embedded_calibration.json') != lock['calibration_sha256']:
        raise ValueError('Frozen calibration changed')
    return lock

def notebook_path(repo=None):
    return (Path(repo) / 'notebooks/rl' / NOTEBOOK if repo else
            HERE.parent / 'FROZEN_INPUTS' / NOTEBOOK)

def load_runtime(notebook=None, predictor=None, repo=None):
    import numpy as np
    import gymnasium as gym
    from collections import deque
    from contextlib import contextmanager
    lock = load_lock()
    path = Path(notebook) if notebook else notebook_path(repo)
    if sha(path) != lock['notebook_sha256']:
        raise ValueError('Notebook identity differs from locked protocol')
    nb = json.loads(path.read_text(encoding='utf-8'))
    cal = json.loads((PROTOCOL / 'embedded_calibration.json').read_text(encoding='utf-8'))
    rep = cal['policy_representation']
    g = dict(np=np, gym=gym, spaces=gym.spaces, deque=deque, contextmanager=contextmanager,
             FROZEN_PREDICTOR=predictor, CALIBRATION=cal, NORMALIZATION=rep,
             DT=10., K=12, WARMUP_SECONDS=180, CONTROL_SECONDS=30, EPISODE_STEPS=60,
             SCALE_COOLDOWN_SECONDS=90., SIM_MAX_PER_SERVICE=None,
             SLO_WEIGHT=.8, COST_WEIGHT=.2, CHURN_WEIGHT=.02, REWARD_SCALE=1.,
             AUGMENT_TRAIN_ARRIVALS=False, CPU_TARGET=.8, CPU_TOLERANCE=.1,
             INITIAL_MODES=tuple(lock['initial_modes']), SCENARIOS=tuple(lock['scenarios']),
             LEDGER=[], S=rep['all_services'], C=rep['service_order'],
             NODE=rep['node_features'], EDGE=rep['edge_features'],
             SERVICE_EDGES=[tuple(e) for e in rep['graph_edges']], FAMS=sorted(lock['support']))
    g['SI'] = {s:i for i,s in enumerate(g['S'])}
    g['CI'] = np.array([g['SI'][s] for s in g['C']])
    g['EI'] = np.array([(g['SI'][a],g['SI'][b]) for a,b in g['SERVICE_EDGES']])
    for variable,key in [('LAG','lag'),('RATE','rate'),('EDGE_RATE','edge_rate'),
                         ('RESOURCE','resource'),('LAT_COEF','latency')]:
        g[variable] = {k:np.array(v) for k,v in cal[key].items()}
    for variable,key in [('CPU_COEF','cpu'),('EDGE_LAT','edge_latency'),('QCOEF','qos'),
                         ('START','start'),('DRAIN_TIME','drain'),('LIMIT','capacity'),
                         ('REQUEST','request'),('POD_CPU_LIMIT','pod_cpu_limit')]:
        g[variable] = np.array(cal[key])
    g.update(IDLE=g['CPU_COEF'][:,0], WORK=g['CPU_COEF'][:,1],
             QUEUE_GAIN=cal['queue_delay_gain'], DEADLINE_MS=cal['deadline_ms'],
             BASE_OPS=cal['base_ops'], POD_BUDGET=cal['pod_budget'],
             _OBS_SCALE_65=np.array(rep['obs_scale_65']), _OBS_SCALE_105=np.array(rep['obs_scale_105']),
             TRAIN_BANK={f:[] for f in g['FAMS']}, DEV_BANK={f:[] for f in g['FAMS']})
    for cell,names in DEFINITIONS.items():
        tree = ast.parse(''.join(nb['cells'][cell]['source']))
        selected = [node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names]
        if {node.name for node in selected} != set(names):
            raise ValueError('Missing notebook definitions')
        exec(compile(ast.Module(body=selected,type_ignores=[]),str(path)+':cell'+str(cell),'exec'),g)
    return g
