"""Build a finite R31 identification plan and native traces; never touches a cluster."""
from __future__ import annotations
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'load-testing'))
import d3_locust_adapter as native

HERE = Path(__file__).resolve().parent
SERVICES = ('frontend','adservice','cartservice','checkoutservice','currencyservice',
            'emailservice','paymentservice','productcatalogservice','recommendationservice','shippingservice')
FAMILIES = ('nhpp','mmpp','pareto','onoff')

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canon(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def build():
    pre = HERE / 'preflight_20261201'
    dep = {d['metadata']['name']:d for d in json.loads((pre/'deployments.json').read_text())['items']}
    baseline = {s:dep[s]['spec']['replicas'] for s in SERVICES}
    contrasts = []
    for i, service in enumerate(SERVICES):
        contrasts.append(('development','low',service,'UP',FAMILIES[i%4],.25))
    for service in ('cartservice','productcatalogservice'):
        contrasts.append(('development','low',service,'DOWN',FAMILIES[SERVICES.index(service)%4],.25))
    for i, service in enumerate(('frontend','cartservice','checkoutservice','recommendationservice')):
        contrasts.append(('development','higher',service,'UP',FAMILIES[i%4],.5))
    for service in ('cartservice','productcatalogservice'):
        contrasts.append(('development','higher',service,'DOWN',FAMILIES[SERVICES.index(service)%4],.5))
    for i, service in enumerate(('frontend','cartservice','checkoutservice','recommendationservice')):
        contrasts.append(('confirmation','low',service,'UP',FAMILIES[(i+1)%4],.25))
    for service in ('cartservice','productcatalogservice'):
        contrasts.append(('confirmation','low',service,'DOWN',FAMILIES[(SERVICES.index(service)+1)%4],.25))
    rows=[]; blocks=[]; seen_qualified=set()
    remote_probe = HERE/'remote_trace_probe_all.jsonl'
    remote = {(r['family'],r['seed'],r['level']):r for r in
              (json.loads(line) for line in remote_probe.read_text(encoding='utf-8-sig').splitlines())} if remote_probe.exists() else {}
    traces=HERE/'traces'; traces.mkdir(exist_ok=True)
    for index,(split,regime,service,action,family,level) in enumerate(contrasts):
        seed = (310000 if split=='development' else 319000)+index
        trace = native.build_trace_from_registration(family,seed,900,level)
        trace_path=traces/f'{family}-{seed}-{level}.json'
        trace_path.write_text(json.dumps(trace,sort_keys=True,separators=(',',':')),encoding='utf-8')
        observed = remote.get((family,seed,level))
        if observed and (observed['event_hash']!=native.planned_event_hash(trace) or
                         observed['count']!=len(trace['events'])):
            raise ValueError('remote event population drift')
        block_id=f'R31-{split[:3].upper()}-{index:02d}-{service}-{action}-{regime}'
        qual_key=(family,regime)
        pattern='HAAH' if qual_key not in seen_qualified or index%2==0 else 'AHHA'
        seen_qualified.add(qual_key)
        target=baseline[service]+(1 if action=='UP' else -1)
        if target<1: raise ValueError('DOWN below one replica')
        block={'block_id':block_id,'split':split,'regime':regime,'family':family,'seed':seed,
               'load_level':level,'service':service,'action':action,'baseline':baseline,
               'fixed_replicas':{'redis-cart':dep['redis-cart']['spec']['replicas']},
               'target_replicas':target,'order_pattern':pattern,'duration_seconds':900,
               'drain_seconds':120,'anchor_seconds':300,'action_tolerance_seconds':15,
               'trace_path':trace_path.relative_to(ROOT).as_posix(),'trace_sha256':sha(trace_path),
               'trace_identity':observed['identity'] if observed else None,
               'frozen_trace_identity':native.am.trace_identity(trace),
               'remote_trace_verified':bool(observed),
               'event_hash':native.planned_event_hash(trace),
               'planned_session_events':len(trace['events']),
               'status':'DRAFT_BLOCKED_ADMISSION_AND_OWNER_AUTH'}
        blocks.append(block)
        for position,role in enumerate(pattern,1):
            rows.append({'block_id':block_id,'split':split,'regime':regime,'service':service,
                         'action':'HOLD' if role=='H' else action,'position':position,
                         'family':family,'seed':seed,'load_level':level,
                         'trace_sha256':block['trace_sha256'],'target_replicas':baseline[service] if role=='H' else target})
    plan={'schema':'r31-finite-plan-v1','status':'DRAFT_BLOCKED','blocks':blocks,
          'total_max_runs':len(rows),'development_blocks':18,'confirmation_blocks':6,
          'run_duration_seconds':900,'drain_seconds':120,'completion_grace_seconds':180,
          'stop_rule':'No automatic retry; stop a block on any failed, censored, or un-restored attempt. Higher-load blocks require preceding low-load controls and owner approval.',
          'heldout_rule':'Confirmation seeds and traces reserved; no model selection on confirmation.',
          'historical_partial_q':[str((ROOT/'research/r30_physical_qualification/q_execution/first_partial_aligned').resolve()),
                                  str((ROOT/'research/r30_physical_qualification/q_execution/retry_partial_aligned').resolve()),
                                  str((ROOT/'research/r30_physical_qualification/q025_execution/partial_aligned').resolve())],
          'coverage_limit':'DOWN at current baseline is feasible only for cartservice and productcatalogservice; other eight services have one replica.'}
    (HERE/'CAMPAIGN_PLAN_DRAFT.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    with (HERE/'COVERAGE_DRAFT.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(json.dumps({'blocks':len(blocks),'max_runs':len(rows),'traces':len(list(traces.glob('*.json'))),
                      'plan_sha256':sha(HERE/'CAMPAIGN_PLAN_DRAFT.json')}))

if __name__=='__main__': build()
