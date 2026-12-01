"""Dự báo cặp frontend từ các định nghĩa V4.2 và tham số đã đóng băng."""
import ast, csv, hashlib, json, sys
from pathlib import Path
from collections import deque
import numpy as np

out = Path(__file__).resolve().parent
root = out.parents[1]
sys.path.insert(0, str(root/'load-testing'))
import d3_locust_adapter as adapter
from scenarios.nhpp import CONFIG

def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

nb = next(root.glob('GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb'))
source = ''.join(read(nb)['cells'][13]['source'])
cal = read(root/'V42_SHADOW_HANDOFF/reduced_calibration.json')
contract = read(root/'V42_SHADOW_HANDOFF/policy_representation.json')
S = contract['all_services']
C = contract['service_order']
SI = {s:i for i,s in enumerate(S)}
CI = np.array([SI[s] for s in C])
EI = np.array([[SI[a],SI[b]] for a,b in contract['graph_edges']])
NODE, EDGE = contract['node_features'], contract['edge_features']
DT,K = 10.,12
IDLE,WORK = np.array(cal['cpu']).T
START,DRAIN_TIME,LIMIT,REQUEST,QCOEF,EDGE_LAT = (np.array(cal[k]) for k in ('start','drain','capacity','request','qos','edge_latency'))
LAG,RATE,EDGE_RATE,RESOURCE,LAT_COEF = ({k:np.array(v) for k,v in cal[key].items()} for key in ('lag','rate','edge_rate','resource','latency'))
POD_BUDGET,QUEUE_GAIN = cal['pod_budget'],cal['queue_delay_gain']
SCALE_COOLDOWN_SECONDS,SIM_MAX_PER_SERVICE = 90.,None
names = {'ReducedCore','planned_counts','lag_matrix','pressure','qos_features','sensors','build_action_mask'}
tree = ast.parse(source)
exec(compile(ast.Module([n for n in tree.body if getattr(n,'name',None) in names],[]),str(nb),'exec'))
initial = {s:(2 if s in ('cartservice','currencyservice','recommendationservice','productcatalogservice') else 1) for s in S}
template = next(csv.DictReader((root/'research/d3/m73_b7_targeted_experiment_manifest.csv').open()))
template["workload_multiplier"] = 0.75
manifest, bins, effects, traces = [],[],[],[]
for seed,order in [(426001,['H1','UP','DOWN','H2']),(426002,['H2','DOWN','UP','H1'])]:
    trace = adapter.build_trace_from_registration('nhpp',seed,600,.75)
    trace_id = adapter.am.trace_identity(trace)
    traces.append(dict(seed=seed,hash=trace_id,event_hash=adapter.planned_event_hash(trace),events=len(trace['events']),multiplier=.75,config=CONFIG))
    (out/f'nhpp_{seed}.json').write_text(json.dumps(trace),encoding='utf8')
    results = {}
    for arm in order:
        before = 1 if arm in ('H1','UP') else 2
        state = dict(initial,frontend=before)
        core = ReducedCore('nhpp',trace['events'],seed,initial=state,bins=61)
        pair = f'FE_{seed}_'+('UP' if before==1 else 'DOWN')
        active = arm in ('UP','DOWN')
        manifest.append(dict(template, pair_id=pair,variant='INTERVENTION' if active else 'MATCHED_HOLD',target_services='frontend',action_kind={'UP':'UP_PLUS_ONE','DOWN':'DOWN_MINUS_ONE'}.get(arm,'HOLD'),transition={'UP':'1->2','DOWN':'2->1'}.get(arm,'NO_CHANGE'),workload='nhpp',workload_seed=seed,exogenous_arrival_trace_id=trace_id,initial_service_replica_vector=json.dumps(state,sort_keys=True),purpose='FRONTEND_NHPP',requirements='multiplier=0.75'))
        values=[]
        for t in range(0,600,10):
            if t==240 and active:
                assert core.apply(1+2*C.index('frontend')+int(arm=='UP'))
            row=core.advance_bin()
            values.append([row['completed']/10,row['cpu'][SI['frontend']],row['p95_proxy_ms']])
            bins.append([seed,arm,t,*values[-1],core.ready[SI['frontend']],row['backlog']])
        results[arm]=np.array(values)
    for arm,hold in [('UP','H1'),('DOWN','H2')]:
        diff=results[arm]-results[hold]
        for start,end in [(120,240),(240,300),(300,600)]:
            delta=diff[start//10:end//10].mean(axis=0)
            effects.append([seed,arm,start,end,*delta,*(delta-diff[12:24].mean(axis=0))])
for name,header,rows in [('manifest.csv',list(template),[[r[k] for k in template] for r in manifest]),('predictions.csv',['seed','arm','t','completions_s','cpu_frontend','p95_proxy_ms','ready_end','backlog'],bins),('effects.csv',['seed','action','start','end','delta_rate','delta_cpu','delta_ms','did_rate','did_cpu','did_ms'],effects)]:
    with (out/name).open('w',newline='') as f:
        writer=csv.writer(f);writer.writerow(header);writer.writerows(rows)
(out/'identites.json').write_text(json.dumps(traces,indent=2))
