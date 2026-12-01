#!/usr/bin/env python3
"""Fail-closed, idempotent patch to the ONE primary GATGRU10X3 PPO105D notebook.

Only fixes: probe-floor candidate, rejected operations accounting, experiment
identity for physics. This does NOT certify sensor parity or counterfactual QoS.
"""
import argparse
import ast
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path


def replace_once(text, old, new, *, label):
    if new in text:
        if text.count(new) != 1:
            raise RuntimeError(f'Unexpected repeated patched block at {label}; unchanged')
        return text, False
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"Unexpected notebook structure at {label}: expected exactly 1 anchor, found {n}; unchanged")
    return text.replace(old, new), True


def patch(source):
    notebook = json.loads(Path(source).read_text(encoding="utf-8"))
    if not isinstance(notebook.get('cells'), list):
        raise RuntimeError('Invalid notebook')
    original = json.dumps(notebook, sort_keys=True, ensure_ascii=False)
    code_cells = [c for c in notebook['cells'] if c.get('cell_type') == 'code']
    if len(code_cells) != 14:
        raise RuntimeError(f'Unexpected number of code cells ({len(code_cells)}); not patching blindly')
    texts = [''.join(c.get('source',[])) for c in code_cells]
    changes=[]

    # The current permanent notebook references these globals but does not define them.
    # Make the historical candidates explicit and fingerprint them. Review before TRAIN.
    config=texts[0]
    declared=set()
    for name in ('SCALE_COOLDOWN_SECONDS','TRAIN_INIT_TWO_REPLICA_PROB'):
        if any(re.search(rf'^\s*{name}\s*=', txt, re.M) for txt in texts):
            declared.add(name)
    if not declared:
        old='RUN_SEALED_TEST = False\n'
        new=(old+
          "# Historical V10/V4 candidate controller settings: verify provenance before TRAIN.\n"
          'SCALE_COOLDOWN_SECONDS = 90.0  # seconds, not a measured Kubernetes invariant\n'
          'TRAIN_INIT_TWO_REPLICA_PROB = 0.12  # training-only distribution hypothesis\n')
        config,ch=replace_once(config,old,new,label='missing explicit controller settings')
        if ch:changes.append('explicit cooldown and initial distribution')
    elif len(declared)!=2:
        raise RuntimeError('Only one controller setting is defined; refuse partial config')
    texts[0]=config

    # 60s is a floor due to recommendationservice readiness probe, NOT a fit.
    s=texts[4]
    old="STARTUP={s:float(NOMINAL['startup_seconds'][s]) for s in SERVICES}\n"
    new=(old+
        "# REAL K3s evidence (2026-11-24): recommendationservice readinessProbe.initialDelaySeconds=60.\n"
        "# Simulator has one action-to-Ready timer: this is only a lower-bound candidate.\n"
        "# Do not fit D3's ~69s end-to-end delay or claim lifecycle fidelity.\n"
        "STARTUP['recommendationservice']=max(STARTUP['recommendationservice'],60.0)\n"
        "assert STARTUP['recommendationservice'] >= 60.0\n")
    s,changed=replace_once(s,old,new,label='startup probe floor');
    if changed: changes.append('startup floor')
    texts[4]=s

    s=texts[8]
    substitutions=[
        ("        self.prev_cancelled=0\n", "        self.prev_cancelled=0\n        self.prev_rejected=0\n",'init prev_rejected'),
        ("        cancelled_delta=now['requests']['cancelled']-self.prev_cancelled\n",
         "        cancelled_delta=now['requests']['cancelled']-self.prev_cancelled\n"
         "        # Rejected is a separate terminal failure counter, not a cancellation.\n"
         "        rejected_delta=now['rejected_requests']-self.prev_rejected\n"
         "        if rejected_delta < 0: raise RuntimeError('Nonmonotone rejected_requests counter')\n",'rejected delta'),
        ("        error_fraction=cancelled_delta/max(1,cancelled_delta+completed_delta)\n",
         "        error_fraction=(cancelled_delta+rejected_delta)/max(1,cancelled_delta+rejected_delta+completed_delta)\n",'error fraction'),
        ("        self.prev_cancelled=now['requests']['cancelled']\n",
         "        self.prev_cancelled=now['requests']['cancelled']\n"
         "        self.prev_rejected=now['rejected_requests']\n",'update rejected'),
        ("        self._last_window_stats={'p95_sec':p95,'completed':completed_delta,'cancelled':cancelled_delta,\n",
         "        self._last_window_stats={'p95_sec':p95,'completed':completed_delta,'cancelled':cancelled_delta,\n"
         "                                 'rejected':rejected_delta,\n",'last window stats'),
        ("        self.prev_completed=0;self.prev_cancelled=0;self.prev_operations=0\n",
         "        self.prev_completed=0;self.prev_cancelled=0;self.prev_rejected=0;self.prev_operations=0\n",'reset prev rejected'),
        ("        self.prev_cancelled=base['requests']['cancelled']\n",
         "        self.prev_cancelled=base['requests']['cancelled']\n"
         "        self.prev_rejected=base['rejected_requests']\n",'warm-up baseline rejected'),
        ("        failed=self._last_window_stats['cancelled']\n",
         "        failed=self._last_window_stats['cancelled']+self._last_window_stats['rejected']\n",'reward failed'),
        ("              'churn':churn,'breaches':breaches,'overdue':overdue_live,'failures':failed,\n",
         "              'churn':churn,'breaches':breaches,'overdue':overdue_live,'failures':failed,\n"
         "              'rejected':self._last_window_stats['rejected'],\n",'info rejected'),
    ]
    for old,new,label in substitutions:
        s,ch=replace_once(s,old,new,label=label)
        if ch: changes.append(label)
    texts[8]=s

    # NO implicit resume on changed dynamics; sensor parity is still mandatory.
    s=texts[11]
    old="EXPERIMENT_ID=hashlib.sha256((ENV_HASH+'|'+str(PROVIDER_SHA256)+'|'+FINAL_MODEL_SHA256+'|105D_MASKABLE_PPO_V1').encode()).hexdigest()\n"
    new=("# Include calibrated/assumed dynamics and reward in experiment identity.\n"
         "_DYNAMICS_FINGERPRINT_PAYLOAD={'startup':STARTUP,'drain':DRAIN,'demand':DEMAND,\n"
         " 'capacity':CAPACITY,'cpu_request':{s:SPEC[s].cpu_request_cores for s in SERVICES},\n"
         " 'cpu_limit':{s:SPEC[s].cpu_limit_cores for s in SERVICES},\n"
         " 'max_replicas':MAX_REPLICAS,'control_seconds':CONTROL_SECONDS,\n"
         " 'tick_seconds':TICK_SECONDS,'episode_steps':EPISODE_STEPS,\n"
         " 'warmup_seconds':WARMUP_SECONDS,'cooldown_seconds':SCALE_COOLDOWN_SECONDS,\n"
         " 'train_init_two_replica_prob':TRAIN_INIT_TWO_REPLICA_PROB,'queue_limits':10000,\n"
         " 'slo_surrogate_seconds':SLO_SURROGATE_SECONDS,\n"
         " 'reward_weights':[SLO_WEIGHT,COST_WEIGHT,CHURN_WEIGHT],\n"
         " 'baseline_operations_per_control':BASELINE_OPERATIONS_PER_CONTROL,\n"
         " 'source_manifest_sha256':hashlib.sha256(json.dumps(SOURCE_MANIFEST,sort_keys=True).encode()).hexdigest()}\n"
         "DYNAMICS_SHA256=hashlib.sha256(json.dumps(_DYNAMICS_FINGERPRINT_PAYLOAD,sort_keys=True,allow_nan=False).encode()).hexdigest()\n"
         "EXPERIMENT_ID=hashlib.sha256((ENV_HASH+'|'+DYNAMICS_SHA256+'|'+str(PROVIDER_SHA256)+'|'+FINAL_MODEL_SHA256+'|105D_MASKABLE_PPO_V2').encode()).hexdigest()\n")
    s,ch=replace_once(s,old,new,label='experiment ID with dynamics')
    if ch: changes.append('experiment fingerprint')
    old="       'env_source_sha256':ENV_HASH,'provider_sha256':PROVIDER_SHA256,\n"
    new="       'env_source_sha256':ENV_HASH,'dynamics_sha256':DYNAMICS_SHA256,'provider_sha256':PROVIDER_SHA256,\n"
    s,ch=replace_once(s,old,new,label='manifest dynamics sha256')
    if ch:changes.append('manifest dynamics')
    texts[11]=s

    for c, content in zip(code_cells,texts):
        compile(content, f"cell_{c.get('id','unknown')}", 'exec')
        if '_ENV_CORE_SOURCE' in content and "_ENV_CORE_SOURCE = '''" in content:
            # AST parse catches malformed source hidden inside string literals.
            ast.parse(content.split("_ENV_CORE_SOURCE = '''",1)[1].rsplit("'''",1)[0])
        c['source']=content.splitlines(keepends=True)
    return notebook, changes, original


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('notebook',help='Path to primary GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb')
    cli.add_argument('--in-place', action='store_true',help='Back up then patch notebook at same path')
    cli.add_argument('--output',help='Optional output notebook path (default .P0_candidate.ipynb)')
    args=cli.parse_args()
    src=Path(args.notebook)
    data,changes,original=patch(src)
    if args.in_place and args.output: cli.error('Choose either --in-place or --output')
    dest=src if args.in_place else Path(args.output) if args.output else src.with_name(src.stem+'.P0_candidate.ipynb')
    if changes and args.in_place:
        timestamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup=src.with_name(src.name+'.before_P0_'+timestamp+'.bak')
        backup.write_bytes(src.read_bytes());print('BACKUP:',backup)
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(data,indent=1,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(dest),'changes':changes,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),
       'scientific_gate':'NO_GO_UNTIL_INDEPENDENT_105D_SENSOR_PARITY',
       'cluster_budget':'NOT_FIXED_NO_VERIFIED_CAPACITY_CONTRACT',
       'validation':'AST_AND_SOURCE_ANCHORS_ONLY_NOT_KAGGLE_RUNTIME'},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
