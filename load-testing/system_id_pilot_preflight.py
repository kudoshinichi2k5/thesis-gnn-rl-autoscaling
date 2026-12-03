#!/usr/bin/env python3
"""Read-only K3s System Identification pilot planner and live preflight.

No cluster mutation, load generation, dataset reads, or sealed-test access.
Usage:
  python3 system_id_pilot_preflight.py --plan profiling-plan.json --out system-id-pilot-v1
  python3 system_id_pilot_preflight.py --plan profiling-plan.json --out system-id-pilot-v1 --live

The produced plan is PROPOSED, not an executable acquisition protocol.
Run-profile-loadgen.sh and scenario definitions must be reviewed before execution.
"""
from __future__ import annotations
import argparse
import copy
import csv
import hashlib
import json
import random
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

CONTROLLED = ('frontend','cartservice','currencyservice','productcatalogservice','recommendationservice')
FOCUSES = ('frontend','currencyservice')
SEQUENCES = ('ABA', 'BAB', 'AAA')


def h(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read_profile(path: Path):
    raw = json.loads(path.read_text(encoding='utf-8'))
    profiles = raw['profiles']
    if profiles['main'].get('design') != 'safe_envelope_v6_2':
        raise ValueError('Expected archived main protocol v6.2; do not edit the original campaign plan')
    plan = copy.deepcopy(profiles['main'])
    if tuple(plan['controlled_services']) != CONTROLLED:
        raise ValueError('Unexpected controlled service list')
    if plan['max_total_app_pods'] != 17:
        raise ValueError('Unexpected 17-app-pod budget')
    baseline = plan['configurations'][0]
    if len(baseline) != 10 or 'redis-cart' in baseline or set(baseline) != set(
        ('adservice','cartservice','checkoutservice','currencyservice','emailservice','frontend',
         'paymentservice','productcatalogservice','recommendationservice','shippingservice')):
        raise ValueError('Expected exactly 10 application deployments, excluding redis-cart')
    return plan


def focus_states(plan, service):
    base = copy.deepcopy(plan['configurations'][0])
    for svc, replicas in plan.get('focus_guard_replicas', {}).get(service, {}).items():
        base[svc] = replicas
    if base[service] != 1:
        raise ValueError(f'{service} must start at A=1')
    A = dict(base)
    B = dict(base, **{service: 2})
    for tag, state in (('A', A), ('B', B)):
        if sum(state.values()) > plan['max_total_app_pods']:
            raise ValueError(f'{service} {tag} exceeds 17 application pods')
        if any(state[k] > plan['replica_limits'][k] or state[k] < 1 for k in CONTROLLED):
            raise ValueError(f'{service} {tag} violates controlled-service replica limit')
    return A, B


def proposed_runs(plan, scenario: str, multiplier: float, seed: int):
    if scenario not in plan['scenarios']:
        raise ValueError('Unsupported scenario')
    if not (0 < multiplier <= 2.4649420542587386):
        raise ValueError('Multiplier must be positive and within the registered maximum')
    runs = []
    for svc in FOCUSES:
        A, B = focus_states(plan,svc)
        for seq in SEQUENCES:
            order = list(seq)
            runs.append({
                'study_role':'new_system_id_development_PILOT_ONLY',
                'focus_service':svc, 'scenario':scenario, 'load_multiplier':multiplier,
                'trace_seed':seed, 'sequence':seq,
                'initial_replicas':A if order[0]=='A' else B,
                'levels':{'A':A,'B':B},
                'phase_boundaries_sec':[0,420,840,1260],
                'warmup_exclude_initial_sec':180,
                'post_action_min_transient_exclusion_sec':120,
                'actions':[{'at_sec':t,'phase_level':letter,
                            'target_replicas':A if letter=='A' else B,
                            'focus_ready_target':1 if letter=='A' else 2}
                            for t,letter in zip((420,840),order[1:])],
                'phase_levels':order,
                'app_pods_A':sum(A.values()), 'app_pods_B':sum(B.values()),
                'includes_redis_in_budget':False,
                'analysis_note':'Client 30s versus sampled Jaeger 10s are separate outcomes. '
                                'Keep workload sessions planned vs started vs requests-completed. '
                                'Only READY-stable windows qualify for steady-state comparisons.'
            })
    random.Random(f'{seed}:{scenario}:{multiplier}:pilot-order').shuffle(runs)
    for j,r in enumerate(runs):
        r['run_order']=j+1
        r['run_id']=f"pilot_{j+1:02d}_{r['focus_service']}_{r['sequence']}"
    return runs


def kubectl_json(ns: str, *args):
    cmd = ['kubectl', '--request-timeout=15s']
    if ns:cmd.extend(['-n',ns])
    cmd.extend(args)
    proc=subprocess.run(cmd,check=False,capture_output=True,text=True,timeout=30)
    if proc.returncode:
        raise RuntimeError(f'kubectl read failed: {" ".join(args)}: {proc.stderr[:400]}')
    return json.loads(proc.stdout)


def collect_live_state(plan, ns: str):
    """Read-only; fail-closed if live state does not permit a planned future pilot."""
    nodes=kubectl_json('', 'get','nodes','-o','json')['items']
    deployments=kubectl_json(ns,'get','deployments','-o','json')['items']
    hp_as=kubectl_json(ns,'get','hpa','-o','json')['items']
    pods=kubectl_json(ns,'get','pods','-o','json')['items']
    warnings=[]
    if len(nodes)<3 or any(not any(c.get('type')=='Ready' and c.get('status')=='True'
                                     for c in n.get('status',{}).get('conditions',[])) for n in nodes):
        raise RuntimeError('Not all 3 K3s nodes are Ready; do not run pilot')
    if hp_as:
        raise RuntimeError('HPA exists in namespace; pilot scaling controller must be exclusive')
    dmap={x['metadata']['name']:x for x in deployments}
    for service in (*plan['configurations'][0].keys(),'redis-cart'):
        if service not in dmap:raise RuntimeError(f'Missing deployment: {service}')
        d=dmap[service]
        desired=int(d['spec'].get('replicas',1))
        ready=int(d.get('status',{}).get('readyReplicas',0))
        available=int(d.get('status',{}).get('availableReplicas',0))
        updated=int(d.get('status',{}).get('updatedReplicas',0))
        if (ready,available,updated)!=(desired,desired,desired):
            raise RuntimeError(f'Unstable deployment {service}: desired={desired} ready={ready} available={available} updated={updated}')
    current_app=sum(int(dmap[k]['spec'].get('replicas',1)) for k in plan['configurations'][0])
    if current_app>plan['max_total_app_pods']:
        raise RuntimeError('Current application replicas exceed budget')
    app_pods=[p for p in pods if p.get('metadata',{}).get('labels',{}).get('app') in dmap
              and not p.get('metadata',{}).get('deletionTimestamp')]
    if any(p.get('status',{}).get('phase') != 'Running' for p in app_pods):
        raise RuntimeError('A non-terminating application pod is not Running')
    placement={}
    for p in app_pods:
        svc=p['metadata'].get('labels',{}).get('app','')
        placement.setdefault(svc,[]).append(p['spec'].get('nodeName',''))
    for svc, places in placement.items():
        duplicates=[host for host,count in Counter(places).items() if count>1]
        if duplicates:warnings.append(f'{svc}: replicas co-located on {duplicates}; anti-affinity is not strict')
    limits={}
    for svc,d in dmap.items():
        entries=[]
        for c in d['spec']['template']['spec'].get('containers',[]):
            resources=c.get('resources',{})
            entries.append({'container':c.get('name'), 'cpu_request':resources.get('requests',{}).get('cpu'),
                            'cpu_limit':resources.get('limits',{}).get('cpu'),
                            'memory_limit':resources.get('limits',{}).get('memory')})
        limits[svc]=entries
    return {
        'read_only':True,
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'nodes':[{'name':n['metadata']['name'], 'ready':True} for n in nodes],
        'hpa_count':0,
        'app_deployment_replicas':{s:int(dmap[s]['spec'].get('replicas',1)) for s in plan['configurations'][0]},
        'current_application_deployment_replicas':current_app,
        'current_redis_replicas':int(dmap['redis-cart']['spec'].get('replicas',1)),
        'current_app_plus_redis':current_app+int(dmap['redis-cart']['spec'].get('replicas',1)),
        'tracked_app_pods_not_terminating':len(app_pods),
        'placement':placement,
        'container_resources':limits,
        'warnings':warnings,
        'note':'This only checks readiness/HPA/replicas. Does NOT authorize experiments, validate clocks, '
               'verify Prometheus/Jaeger/Locust or verify the final generated trace safety envelope.'
    }


def write_outputs(out: Path, plan: dict, runs: list, scenario: str, mult: float, seed:int, live=None):
    out.mkdir(parents=True,exist_ok=True)
    study={
        'protocol':'system_id_pilot_v1_PROPOSED_NOT_EXECUTABLE',
        'role':'new_system_id_development_PILOT_ONLY',
        'based_on_registered_protocol_sha256':h(plan),
        'note':'Does not modify archived v6.2, existing validation, sealed test or deployed resources.',
        'app_pod_budget':17, 'budget_excludes_redis_cart':True,
        'workload':{'scenario':scenario,'multiplier':mult,'seed':seed,
                    'verification_required': 'Compute designed peak RPS, physical rho envelope, measured actual requests and abort-guard before live execution.'},
        'timing':{'duration_sec':1260,'action_at_sec':[420,840], 'capacity_poll_sec':5,
                  'client_window_sec':30,'jaeger_window_sec':10,
                  'minimum_post_action_censor_sec':120,
                  'steady_state_condition':'READY stable >=30s after transient exclusion; no pending/terminating or ongoing rollout'},
        'interpretation':'Randomized crossover exploratory system identification; not an unbiased causal estimate without workload and carryover checks.',
        'runs':runs
    }
    (out/'pilot_plan_PROPOSED.json').write_text(json.dumps(study,indent=2),encoding='utf-8')
    with (out/'pilot_schedule_PROPOSED.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=['run_order','run_id','focus_service','sequence','scenario',
            'load_multiplier','trace_seed','phase1_0_to_420','phase2_420_to_840',
            'phase3_840_to_1260','app_pods_A','app_pods_B','action1_sec','action2_sec'])
        writer.writeheader()
        for r in runs:
            writer.writerow({'run_order':r['run_order'],'run_id':r['run_id'],
                'focus_service':r['focus_service'],'sequence':r['sequence'],
                'scenario':scenario,'load_multiplier':mult,'trace_seed':seed,
                'phase1_0_to_420':r['sequence'][0],'phase2_420_to_840':r['sequence'][1],
                'phase3_840_to_1260':r['sequence'][2], 'app_pods_A':r['app_pods_A'],
                'app_pods_B':r['app_pods_B'],'action1_sec':420,'action2_sec':840})
    if live is not None:
        (out/'live_k3s_preflight.json').write_text(json.dumps(live,indent=2),encoding='utf-8')
    print(f'Created proposed pilot schedule: {out} ({len(runs)} executions, read-only)')
    print('No kubectl scale, load generation, or sealed test reading performed.')
    for r in runs:
        print(f"  {r['run_order']:02d} {r['focus_service']:19s} {r['sequence']} app_pods=[{r['app_pods_A']},{r['app_pods_B']}]")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,default=Path('profiling-plan.json'))
    parser.add_argument('--out',type=Path,default=Path('system-id-pilot-v1'))
    parser.add_argument('--scenario',choices=('nhpp','mmpp','onoff','pareto'),default='mmpp')
    parser.add_argument('--multiplier',type=float,default=0.5)
    parser.add_argument('--seed',type=int,default=9200)
    parser.add_argument('--live',action='store_true', help='read-only kubectl state check (never scales anything)')
    parser.add_argument('--namespace',default='online-boutique')
    args=parser.parse_args()
    plan=read_profile(args.plan)
    runs=proposed_runs(plan,args.scenario,args.multiplier,args.seed)
    live=collect_live_state(plan,args.namespace) if args.live else None
    write_outputs(args.out,plan,runs,args.scenario,args.multiplier,args.seed,live=live)

if __name__=='__main__':main()
