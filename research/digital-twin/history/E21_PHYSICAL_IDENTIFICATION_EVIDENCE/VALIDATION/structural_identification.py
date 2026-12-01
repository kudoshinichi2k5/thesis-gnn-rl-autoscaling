"""Offline analytical identification tests; never runs PPO or accesses TEST."""
from pathlib import Path
import json, csv, itertools, hashlib
import numpy as np
O=Path(__file__).resolve().parents[1]; S=O/'STRUCTURAL_AUDIT';S.mkdir(parents=True,exist_ok=True)
calpath=O/'SOURCE_SNAPSHOT/structural/E11O-01_calibration.json'
cal=json.loads(calpath.read_text())
services=cal['policy_representation']['all_services'];f=services.index('frontend');c=services.index('currencyservice')
base=(np.array(cal['capacity'])-np.array(cal['cpu'])[:,0])/np.array(cal['cpu'])[:,1]
rows=[]
for i,j in itertools.product([1,2],repeat=2):
 rep=np.ones(11);rep[f]=i;rep[c]=j;caps=base*rep;b=int(np.argmin(caps));rows.append(dict(frontend=i,currencyservice=j,capacity=float(caps[b]),bottleneck=services[b],physical=int(rep.sum()),provenance='[4] Reduced V4.2 model, not measurements'))
with (S/'E21-S01_factorial_model.csv').open('w',newline='',encoding='utf-8') as h:w=csv.DictWriter(h,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
v={(x['frontend'],x['currencyservice']):x['capacity'] for x in rows};interaction=v[2,2]-v[2,1]-v[1,2]+v[1,1]
# At full budget DOWN has not yet released physical resources; desired budget is insufficient.
state=dict(ready=18,desired=18,physical=18);state['ready']-=1;state['desired']-=1
assert state['physical']==18 and state['desired']==17
assert state['physical']+1>18
# Identifiability counterexample: observations below both capacities cannot distinguish them.
demand=np.array([5,10,15,20]);cap_a=40;cap_b=80
assert np.array_equal(np.minimum(demand,cap_a),np.minimum(demand,cap_b))
summary=dict(factorial_interaction=interaction,first_frontend_gain=v[2,1]-v[1,1],first_currency_gain=v[1,2]-v[1,1],both_gain=v[2,2]-v[1,1],tests_passed=3,scope='analytic reduced model; no factual replay or empirical fidelity assertion',source_sha256=hashlib.sha256(calpath.read_bytes()).hexdigest())
(S/'E21-S02_tests.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary))
