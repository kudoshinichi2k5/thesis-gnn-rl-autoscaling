"""Locked independent synthetic evaluation. No training and no TEST payload reads."""
import argparse
import csv
import hashlib
import importlib.util
import json
import platform
import sys
from pathlib import Path
from frozen_notebook_loader import HERE, PROTOCOL, load_lock, load_runtime, sha


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')


def module(name):
    spec = importlib.util.spec_from_file_location('independent_'+name, HERE/'independent_vendor'/f'{name}.py')
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def event_hash(events):
    # Exact canonicalization used by cell 13 read_run; state is not an input to core.
    clean = [{k:e[k] for k in ('t','kind','source','size')} for e in events]
    return hashlib.sha256(json.dumps(clean,sort_keys=True).encode()).hexdigest()


def build_bank(lock):
    gen = module('arrival_models')
    cal = json.loads((PROTOCOL/'embedded_calibration.json').read_text(encoding='utf-8'))
    forbidden = set(cal['fit_trace_hashes']+cal['dev_trace_hashes'])
    seen = set()
    bank = {}
    inventory = []
    for family,support in sorted(lock['support'].items()):
        # Only observed family-specific TRAIN multipliers, no interpolation/extrapolation.
        levels = sorted({r['multiplier'] for r in support})
        bank[family] = []
        for level in levels:
            template = min((r for r in support if r['multiplier']==level),key=lambda r:r['id'])
            cfg = gen.scaled_config(module(family).CONFIG,level)
            for seed in lock['trace_seeds']:
                if seed in {r['seed'] for rows in lock['support'].values() for r in rows}:
                    raise ValueError('Seed overlaps D1 TRAIN')
                trace = gen.build_trace(cfg, lock['duration_seconds'], seed)
                digest = event_hash(trace['events'])
                if digest in forbidden or digest in seen:
                    raise ValueError('Trace overlap')
                seen.add(digest)
                tid = f'{family}_{seed}_{digest[:12]}'
                item = dict(id=tid,events=trace['events'],initial=template['initial'],seed=seed)
                bank[family].append(item)
                inventory.append(dict(id=tid,family=family,seed=seed,multiplier=level,
                                      initial_source_train_id=template['id'],initial=template['initial'],
                                      config=cfg,events_sha256=digest,trace_sha256=gen.trace_identity(trace),
                                      event_count=len(trace['events']),duration_seconds=trace['duration'],
                                      designed_mean_rps=trace['designed_mean_rps']))
    return bank,inventory


def verify_traces(lock):
    bank, inventory = build_bank(lock)
    expected = json.loads((PROTOCOL/'trace_inventory.json').read_text(encoding='utf-8'))
    if inventory != expected:
        raise ValueError('Regenerated trace inventory differs')
    for items in bank.values():
        for item in items:
            path = PROTOCOL/'traces'/f"{item['id']}.json"
            if json.loads(path.read_text(encoding='utf-8')) != item:
                raise ValueError('Trace artifact differs: '+item['id'])
    return bank,inventory


def load_final_models(manifest_path, lock):
    from sb3_contrib import MaskablePPO
    path = Path(manifest_path).resolve()
    m = json.loads(path.read_text(encoding='utf-8'))
    if m.get('schema')!='v42_final_limited_simulation' or m.get('status')!='COMPARISON_COMPLETE':
        raise ValueError('Need completed final Kaggle V4.2 run_manifest.json')
    if m.get('target_steps_per_policy')!=lock['target_timesteps'] or m.get('seeds')!=lock['policy_seeds']:
        raise ValueError('Final fixed budget or seeds mismatch')
    if m.get('frozen_checkpoint_sha256')!=lock['frozen_predictor_sha256']:
        raise ValueError('Predictor identity mismatch')
    expected={(p,s) for p in lock['policies'] for s in lock['policy_seeds']}
    records={(r['policy'],r['seed']):r for r in m['runs']}
    if set(records)!=expected or len(m['runs'])!=len(expected):
        raise ValueError('Need exactly nine final policy records')
    models={}; identities=[]
    for (policy,seed),r in sorted(records.items()):
        checkpoint=path.parent/policy/str(seed)/'latest.zip'
        if r.get('status')!='TARGET_REACHED' or r.get('steps')!=lock['target_timesteps'] or sha(checkpoint)!=r.get('latest_sha256'):
            raise ValueError('Not a verified final checkpoint: '+str(checkpoint))
        model=MaskablePPO.load(str(checkpoint),device='cpu')
        if model.num_timesteps!=lock['target_timesteps'] or model.observation_space.shape!=((65,) if policy=='REACTIVE_PPO' else (105,)) or model.action_space.n!=21:
            raise ValueError('Policy contract mismatch')
        models[policy,seed]=model
        identities.append(dict(policy=policy,seed=seed,path=str(checkpoint),sha256=sha(checkpoint)))
    return models,identities


def csv_rows(path,rows):
    with Path(path).open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['generate','verify','smoke','evaluate'])
    p.add_argument('--repo',type=Path,help='Optional original repository; otherwise use FROZEN_INPUTS')
    p.add_argument('--final-run-manifest',type=Path,help='Explicit completed Kaggle export run_manifest.json; its nine latest.zip files are required')
    p.add_argument('--predictor',type=Path,help='Explicit final_gatgru_finetuned.pt with locked SHA256')
    p.add_argument('--output',type=Path)
    a=p.parse_args(); lock=load_lock()
    if a.mode=='generate':
        if (PROTOCOL/'trace_inventory.json').exists():
            raise ValueError('Already locked; use verify, never overwrite')
        bank,inv=build_bank(lock); (PROTOCOL/'traces').mkdir(exist_ok=True)
        for items in bank.values():
            for item in items: write_json(PROTOCOL/'traces'/f"{item['id']}.json",item)
        write_json(PROTOCOL/'trace_inventory.json',inv)
        print('Locked traces:',len(inv));return
    bank,inv=verify_traces(lock)
    if a.mode=='verify':
        runtime=load_runtime(repo=a.repo)
        checks=[]
        for f,items in bank.items():
            core=runtime['ReducedCore'](f,items[0]['events'],items[0]['seed'],initial=items[0]['initial'])
            core.interval(180)
            for j in range(60):
                assert core.apply(0); core.interval(30)
            assert abs(core.total_arrived-core.total_done-core.backlog)<1e-5*max(1,core.total_arrived)
            checks.append(dict(family=f,bins=core.bin,conservation=True))
        report=dict(status='PASS',trace_count=len(inv),core_checks=checks,notebook_sha256=lock['notebook_sha256'],
                    training_executed=False,checkpoint_evaluated=False,sealed_test_accessed=False,
                    python=platform.python_version())
        write_json(PROTOCOL/'offline_verification.json',report);print(json.dumps(report));return
    if not a.final_run_manifest or not a.predictor or not a.output:
        p.error('smoke/evaluate require --final-run-manifest, --predictor, --output')
    if a.output.exists(): raise ValueError('Use a fresh output directory')
    if sha(a.predictor)!=lock['frozen_predictor_sha256']: raise ValueError('Wrong frozen predictor')
    sys.path.insert(0,str(HERE/'independent_vendor'))
    from gatgru_inference import GATGRUPredictor
    import torch
    torch.set_num_threads(1)
    cal=json.loads((PROTOCOL/'embedded_calibration.json').read_text(encoding='utf-8'))
    predictor=GATGRUPredictor(a.predictor,edges_named=[tuple(e) for e in cal['policy_representation']['graph_edges']],device='cpu')
    g=load_runtime(predictor=predictor,repo=a.repo);g['DEV_BANK']=bank
    models,identities=load_final_models(a.final_run_manifest,lock)
    # Check the completed run exported precisely the current frozen representation/calibration.
    actual=json.loads((a.final_run_manifest.parent/'reduced_calibration.json').read_text(encoding='utf-8'))
    for k,v in cal.items():
        if actual.get(k)!=v: raise ValueError('Kaggle calibration differs: '+k)
    rows=[]
    if a.mode=='smoke':
        import numpy as np
        f=sorted(bank)[0];item=bank[f][0]
        for (name,seed),model in models.items():
            env=g['make_env'](name,training=False,family=f,evaluation_item=item,initial_mode='recorded')
            obs,_=env.reset(seed=17000)
            mask=env.action_masks();action=int(model.predict(obs,deterministic=True,action_masks=mask)[0])
            assert mask[action]
            obs,reward,terminated,truncated,info=env.step(action)
            assert np.isfinite(obs).all() and not terminated and not truncated and not info['invalid_action']
            rows.append(dict(policy=name,seed=seed,action=action,observation_dim=len(obs),status='PASS'))
            env.close()
    else:
        for scenario in lock['scenarios']:
            with g['evaluation_scenario'](scenario):
                for f,items in bank.items():
                    for item in items:
                        for mode in lock['initial_modes']:
                            for (name,seed),model in models.items():
                                rows.append(g['compare_episode'](name,seed,'independent_synthetic',f,item,model,lock['target_timesteps'],mode,scenario,'final',True))
        import pandas as pd
        df=pd.DataFrame(rows)
        metrics=['episode_return','mean_bin_p95_proxy_ms','mean_backlog','terminal_backlog','cpu_request_core_seconds','physical_replica_seconds','scale_operations']
        paired=df.pivot(index=['scenario','seed','family','trace_id','initial_mode'],columns='policy',values=metrics)
        a.output.mkdir(parents=True)
        for baseline in lock['policies'][1:]:
            delta=paired.xs('PREDICTIVE_PPO',axis=1,level=1)-paired.xs(baseline,axis=1,level=1)
            if delta.isna().any().any(): raise ValueError('Incomplete pairs')
            delta.reset_index().to_csv(a.output/f'paired_minus_{baseline}.csv',index=False)
        df.groupby(['scenario','policy','seed'])[metrics].mean().reset_index().to_csv(a.output/'seed_means.csv',index=False)
        csv_rows(a.output/'action_ledger.csv',g['LEDGER'])
    a.output.mkdir(parents=True,exist_ok=True)
    csv_rows(a.output/'episodes.csv',rows)
    write_json(a.output/'evaluation_manifest.json',dict(mode=a.mode,status='COMPLETE',checkpoint_identities=identities,
        protocol_sha256=sha(PROTOCOL/'protocol_lock.json'),trace_inventory_sha256=sha(PROTOCOL/'trace_inventory.json'),
        notebook_sha256=lock['notebook_sha256'],training_executed=False,sealed_test_accessed=False,
        scientific_go=False,scope='independent synthetic arrivals in frozen unvalidated simulator',
        http_error_rate=None,episodes=len(rows)))

if __name__=='__main__':
    main()
