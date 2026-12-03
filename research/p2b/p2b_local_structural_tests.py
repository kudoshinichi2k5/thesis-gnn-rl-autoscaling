#!/usr/bin/env python3
"""P2B offline structural contract tests for Digital Twin v11.9.1.

Reads only: notebook code + collection_v6_2 campaign_order.json + TRAIN node_metrics.csv.
NEVER opens validation/test raw. Does not train or execute notebook cells.
Python 3.8+, numpy and pandas only.
"""
import argparse
import ast
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

DEFAULT_SERVICES = (
    'adservice', 'cartservice', 'checkoutservice', 'currencyservice',
    'emailservice', 'frontend', 'paymentservice',
    'productcatalogservice', 'recommendationservice', 'redis-cart',
    'shippingservice',
)
CONTROLLED = ('frontend','cartservice','currencyservice',
              'productcatalogservice','recommendationservice')


def notebook_code(path):
    nb = json.loads(path.read_text(encoding='utf8'))
    if nb.get('nbformat') != 4:
        raise ValueError('Expected ipynb v4')
    return [''.join(cell.get('source', [])) for cell in nb['cells']
            if cell.get('cell_type') == 'code']


def notebook_static_guard(code):
    settings = {}
    for snippet in code:
        try: body = ast.parse(snippet)
        except SyntaxError: continue  # notebook magics
        for node in ast.walk(body):
            if isinstance(node, (ast.Assign,ast.AnnAssign)):
                targets = node.targets if isinstance(node,ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target,ast.Name) and target.id in ('V11_PPO_MODE','RUN_SEALED_TEST'):
                        try: value = ast.literal_eval(node.value)
                        except Exception: continue
                        settings[target.id] = value
    if settings.get('V11_PPO_MODE') != 'audit' or settings.get('RUN_SEALED_TEST') is not False:
        raise AssertionError('FAIL CLOSED: expected V11_PPO_MODE=audit, RUN_SEALED_TEST=False')
    return settings


def code_as_testable_functions(code):
    """Extract actual ClassDef/functions, not a copy of the implementation."""
    roots = []
    for snippet in code:
        try: roots.append(ast.parse(snippet))
        except SyntaxError: continue  # notebook magics
    names = {'ReplicaLifecycle', 'p2b_initial_ready_from_early_raw'}
    found = {}
    selected = []
    for tree in roots:
        for node in tree.body:
            if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names:
                if node.name in found: raise AssertionError('Duplicate '+node.name)
                found[node.name] = True
                selected.append(node)
            if (isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and
                    t.id=='P2B_APP_INDICES' for t in node.targets)):
                if 'P2B_APP_INDICES' in found: raise AssertionError('Duplicate APP_INDICES')
                found['P2B_APP_INDICES'] = True
                selected.insert(0,node)
    missing = names.union({'P2B_APP_INDICES'})-set(found)
    if missing: raise AssertionError('Structural symbols missing: '+str(missing))
    selected = [ast.fix_missing_locations(n) for n in selected]
    return compile(ast.fix_missing_locations(ast.Module(body=selected,type_ignores=[])),
                   '<p2b-extracted-from-notebook>', 'exec')


def services_from_repo(repo):
    path = repo/'modeling-common'/'forecast_data.py'
    if path.exists():
        tree = ast.parse(path.read_text(encoding='utf8'))
        for node in tree.body:
            if isinstance(node,(ast.Assign,ast.AnnAssign)):
                targets = node.targets if isinstance(node,ast.Assign) else [node.target]
                if any(isinstance(t,ast.Name) and t.id=='SERVICES' for t in targets):
                    try:
                        services = tuple(ast.literal_eval(node.value))
                        if set(services)==set(DEFAULT_SERVICES) and len(services)==11:
                            return services, 'modeling-common/forecast_data.py'
                    except (TypeError, ValueError):
                        pass
    return DEFAULT_SERVICES, 'standard Online Boutique service list (fallback)'


def check(actual, statement):
    if not bool(actual): raise AssertionError(statement)


def raises(callable_, expected):
    try: callable_()
    except expected: return
    raise AssertionError('Expected exception '+expected.__name__+' was not raised')


def verify_logic(code, repo):
    services, source = services_from_repo(repo)
    indices = {s:i for i,s in enumerate(services)}
    cfg = SimpleNamespace(controlled=CONTROLLED, min_replicas=1,
                          max_replicas=3, max_total_app_pods=17,
                          cooldown_ticks=6, tick_sec=10)
    gl = {
        'np':np, 'pd':pd, 'CFG':cfg, 'SERVICES':list(services),'SVC':indices,
        'V11_4_STARTUP_ABLATION':'baseline', 'V11_4_PILOT_READY_INTERVALS':{},
        'PARAMS':{'startup_delay':{s:[20.0] for s in services}},
    }
    exec(code_as_testable_functions(code),gl)
    lc = gl['ReplicaLifecycle']
    apps = gl['P2B_APP_INDICES']
    check(len(apps)==10 and indices['redis-cart'] not in apps,
          'Application budget must exclude Redis (10 apps)')
    check(set(apps)==set(range(11))-{indices['redis-cart']},
          'Application-pod indices inconsistent with service list')
    def make_ready(**overrides):
        x=np.ones(len(services),dtype=int)
        for name,val in overrides.items(): x[indices[name]]=val
        return x
    checks=[]
    def test(name,func):
        try: func(); checks.append({'test':name,'status':'PASS','detail':''})
        except Exception as exc: checks.append({'test':name,'status':'FAIL','detail':str(exc)})
    def test_valid_initialize():
        ready=make_ready(frontend=1,cartservice=2,currencyservice=2,
                         productcatalogservice=2,recommendationservice=2)
        x=lc(np.random.default_rng(3));x.reset(initial_ready=ready)
        check(np.array_equal(x.ready,ready),'RESET changed supplied initial READY')
        check(int(x.ready[apps].sum())==14,'Expected 14 app pods')
        check(x.ready[indices['redis-cart']]==1,'Redis disappeared')
    test('raw initial READY forwarded unchanged',test_valid_initialize)
    def test_invalid_ready():
        x=lc(np.random.default_rng(7))
        raises(lambda:x.reset(initial_ready=np.array([1,2,3])),ValueError)
        raises(lambda:x.reset(initial_ready=np.zeros(len(services),int)),ValueError)
        raises(lambda:x.reset(initial_ready=np.ones(len(services))*1.5),ValueError)
        too_many=make_ready(**{s:3 for s in CONTROLLED})
        raises(lambda:x.reset(initial_ready=too_many),ValueError)
    test('reject invalid initial shape/levels/budget',test_invalid_ready)
    def test_app_budget_and_startup():
        ready=make_ready(frontend=3,cartservice=2,currencyservice=2,
                         productcatalogservice=2,recommendationservice=2)
        x=lc(np.random.default_rng(8));x.reset(initial_ready=ready)
        check(int(x.desired[apps].sum())==16,'Fixture must start at 16 app pods')
        action=np.ones(5,int);action[CONTROLLED.index('cartservice')]=2
        result=x.apply(action)
        check(result['changes']==1,'16->17 app pods should be permitted')
        check(int(x.desired[apps].sum())==17,'Expected 17 desired app pods')
        check(x.ready[indices['cartservice']]==2,'Startup should not be instant')
        check(len(x.pending[indices['cartservice']])==1,'Startup pending event missing')
        another=np.ones(5,int);another[CONTROLLED.index('currencyservice')]=2
        result2=x.apply(another)
        check(result2['changes']==0 and result2['blocked']==1,'17->18 must be blocked')
        check(int(x.desired[apps].sum())==17,'17 cap violated')
        x.advance();check(x.ready[indices['cartservice']]==2,'20s startup was less than one tick')
        x.advance();check(x.ready[indices['cartservice']]==3,'20s startup missed after 2 ticks')
        check(int(x.ready[apps].sum())==17,'Ready exceeded budget after startup')
        repeat=np.ones(5,int);repeat[CONTROLLED.index('cartservice')]=0
        block=x.apply(repeat)
        check(block['blocked']==1,'Cooldown should block reversal')
    test('budget 16->17 allowed; 17->18 blocked; startup/cooldown',test_app_budget_and_startup)
    def test_scale_down_and_actions():
        ready=make_ready(frontend=3,cartservice=2,currencyservice=2,
                         productcatalogservice=2,recommendationservice=2)
        x=lc(np.random.default_rng(9));x.reset(initial_ready=ready)
        hold=x.apply(np.ones(5,int))
        check(hold['changes']==0 and hold['blocked']==0,'Hold changed replicas')
        action=np.ones(5,int);action[CONTROLLED.index('frontend')]=0
        out=x.apply(action)
        check(out['changes']==1 and x.ready[indices['frontend']]==2,
              'Scale down did not change READY (current simulator assumption)')
        check(int(x.desired[apps].sum())==15,'App budget not updated on downscale')
        raises(lambda:x.apply(np.ones(4,int)),ValueError)
        raises(lambda:x.apply(np.array([1,1,np.nan,1,1])),ValueError)
        raises(lambda:x.apply(np.array([1,1,3,1,1])),ValueError)
    test('hold/downscale and reject invalid action vector',test_scale_down_and_actions)
    def test_extractor_guard():
        p=gl['p2b_initial_ready_from_early_raw']
        check(callable(p),'actual initial READY function missing')
    test('initial-READY function extracted from actual notebook',test_extractor_guard)
    # Explicitly expose current non-atomic joint action behavior (not a PASS claim).
    start=make_ready(frontend=2,cartservice=3,currencyservice=2,
                     productcatalogservice=2,recommendationservice=3)
    x=lc(np.random.default_rng(9));x.reset(initial_ready=start)
    joint=np.ones(5,int);joint[CONTROLLED.index('frontend')]=2
    joint[CONTROLLED.index('cartservice')]=0
    out=x.apply(joint)
    joint_issue=bool(out['blocked'] and out['changes']==1 and int(x.desired[apps].sum())==16)
    risks=[]
    if joint_issue: risks.append('Joint +/- action is order-sensitive: +frontend blocked before -cart frees budget; multi-service action semantics not validated')
    risks.append('Scale-down currently removes READY immediately; request draining is not modeled/verified')
    risks.append('Capacity from observed high throughput is not proven physical saturation; LOF from synthetic history is not true epistemic uncertainty')
    return checks,risks,gl,source


def evaluate_train_raw(root,manifest,extracted_fn,services,apps):
    order=json.loads(manifest.read_text(encoding='utf8'))
    if order.get('protocol_version')!='collection_v6_2':
        raise ValueError('Unexpected protocol; require collection_v6_2')
    entries=[e for e in order['executions'] if e.get('split')=='train' and e.get('role')=='study']
    if len(entries)!=11: raise AssertionError('Expected exactly 11 frozen TRAIN runs')
    train_ids={str(e['cell_id']) for e in entries}
    # Filename traversal only. Open node_metrics ONLY after CID is checked against TRAIN.
    discovered={}
    for journal in root.rglob('capacity_events.jsonl'):
        cid=journal.parent.name
        if cid not in train_ids: continue
        if cid in discovered: raise AssertionError('Duplicate TRAIN folder: '+cid)
        discovered[cid]=journal.parent
    rows=[]
    for e in entries:
        cid=str(e['cell_id']); folder=discovered.get(cid)
        row={'run':cid,'scenario':e['scenario'],'status':'MISSING','first90_mode_equals_first':False}
        if folder is None:
            rows.append(row);continue
        path=folder/'node_metrics.csv'
        if not path.is_file():
            row['status']='MISSING_NODE_METRICS';rows.append(row);continue
        df=pd.read_csv(path,usecols=['timestamp','service','replicas','replicas_desired'])
        df['timestamp']=pd.to_numeric(df.timestamp,errors='coerce')
        df['replicas']=pd.to_numeric(df.replicas,errors='coerce')
        df['replicas_desired']=pd.to_numeric(df.replicas_desired,errors='coerce')
        df=df[np.isfinite(df.timestamp)&np.isfinite(df.replicas)].copy()
        if df.empty: row['status']='EMPTY';rows.append(row);continue
        t0=float(df.timestamp.min()); early=df[(df.timestamp>=t0)&(df.timestamp<t0+90)]
        try:
            init=extracted_fn(folder)
        except Exception as err:
            row['status']='INITIAL_FAILED';row['error']=str(err);rows.append(row);continue
        first=[]; skew=[]; differing=[]; desired_diff=[]
        for service in services:
            sd=early[early.service==service].sort_values('timestamp')
            if sd.empty:
                differing.append(service);first.append(-1);continue
            rec=sd.iloc[0];val=int(round(float(rec.replicas)))
            first.append(val);skew.append(float(rec.timestamp)-t0)
            if val != int(init[services.index(service)]): differing.append(service)
            if np.isfinite(rec.replicas_desired) and int(round(rec.replicas_desired))!=val:
                desired_diff.append(service)
        # Audit earliest ready observation relative to actual workload origin,
        # and verify no real action occurred during the 90s initialization window.
        origin=None;first_action=None
        with (folder/'capacity_events.jsonl').open(encoding='utf8') as stream:
            for line in stream:
                if not line.strip(): continue
                event=json.loads(line)
                if event.get('kind')=='start' and origin is None:
                    origin=float(event.get('origin',event.get('epoch',float('nan'))))
                if event.get('kind')=='action_start':
                    t=float(event['epoch'])
                    first_action=t if first_action is None else min(t,first_action)
        workload_start_observed = origin is not None and np.isfinite(origin)
        early_snapshot_ok = bool(workload_start_observed and (t0-origin)<=10)
        action_free_initial = bool(first_action is None or first_action>=t0+90)
        app_pods=int(init[apps].sum())
        timing_ok = bool(not differing and max(skew,default=999)<=10 and
                         early_snapshot_ok and action_free_initial)
        row.update(status='OK' if timing_ok else 'REVIEW_INITIAL_TIMING',
            t0_epoch=t0,workload_origin_epoch=origin,initial_snapshot_minus_origin_sec=(t0-origin) if workload_start_observed else float('nan'),
            first_action_minus_node_t0_sec=(first_action-t0) if first_action is not None else float('nan'),
            first90_action_free=action_free_initial,first90_mode_equals_first=not differing,
            differs_services=';'.join(differing),
            max_earliest_service_lag_s=max(skew,default=float('nan')),
            first_snapshot_desired_not_ready=';'.join(desired_diff),
            app_pods=app_pods,redis_ready=int(init[services.index('redis-cart')]))
        rows.append(row)
    return rows


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--notebook',type=Path,required=True)
    ap.add_argument('--campaign-root',type=Path,required=True)
    ap.add_argument('--order',type=Path,required=True)
    ap.add_argument('--out',type=Path,default=Path('outputs/p2b_local_review'))
    ap.add_argument('--allow-partial',action='store_true',help='Smoke test only; NOT a full TRAIN review')
    args=ap.parse_args()
    sources=notebook_code(args.notebook)
    guards=notebook_static_guard(sources)
    tests,risks,namespace,service_source=verify_logic(sources,args.notebook.parent)
    raw=evaluate_train_raw(args.campaign_root,args.order,
        namespace['p2b_initial_ready_from_early_raw'],namespace['SERVICES'],
        namespace['P2B_APP_INDICES'])
    args.out.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(tests).to_csv(args.out/'unit_contract_results.csv',index=False)
    pd.DataFrame(raw).to_csv(args.out/'initial_ready_train_review.csv',index=False)
    passed=sum(x['status']=='PASS' for x in tests)
    missing=sum(x['status']=='MISSING' for x in raw)
    timing=[x for x in raw if x['status']=='REVIEW_INITIAL_TIMING']
    failures=[x for x in tests if x['status']=='FAIL']
    if timing:
        risks.append(f'{len(timing)} TRAIN run(s) have initial-state timing mismatch; 90s mode risks lookahead')
    if missing: risks.append(f'{missing} TRAIN raw folders missing')
    complete=(not failures and not timing and missing==0 and len(raw)==11 and
              all(x['status']=='OK' for x in raw))
    report={
        'purpose':'P2B structural unit/temporal tests; NOT scientific twin fidelity PASS',
        'notebook':str(args.notebook),'model_training_performed':False,
        'validation_or_test_raw_opened':False,'guards':guards,
        'service_list_source':service_source,'unit_pass':passed,
        'unit_total':len(tests),'train_runs_found':len(raw)-missing,
        'train_runs_expected':11,'train_timing_review_count':len(timing),
        'structural_and_initial_state_review_pass':complete,
        'risks_remaining':risks,
    }
    (args.out/'structural_review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(f'UNIT: {passed}/{len(tests)} PASS; TRAIN raw: {len(raw)-missing}/11; initial timing review: {len(timing)}')
    print('RESULT:',args.out/'structural_review.json')
    print('TEST/VAL: not opened. No GPU, no training, no PPO.')
    if not complete:
        print('INCOMPLETE OR NEEDS REVIEW: inspect CSV/JSON; do NOT interpret as a gate PASS')
        if not args.allow_partial: raise SystemExit(2)
    else:
        print('STRUCTURAL UNIT/INITIAL-STATE CHECKS PASS; not a Digital Twin fidelity claim.')

if __name__=='__main__': main()
