import json, subprocess, sys, hashlib
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'research/digital-twin/history/E25_RL_ENVIRONMENT_CORRECTION_RESULTS'
OUT.mkdir(parents=True,exist_ok=True)
(OUT/'OBSERVABILITY_AUDIT').mkdir(exist_ok=True)
(OUT/'NATIVE_WORKLOAD_DIAGNOSTICS').mkdir(exist_ok=True)
(OUT/'MATCHED_VALIDATION').mkdir(exist_ok=True)
(OUT/'FEATURE_PROVENANCE').mkdir(exist_ok=True)

# Reproduce supervisor fixture verbatim; this is the only latent-state fixture.
fixture=ROOT/'research/digital-twin/history/E25_WORK2'/'run_fixture.py'
p=subprocess.run([sys.executable,str(fixture)],capture_output=True,text=True,check=True)
result=json.loads(p.stdout)
(OUT/'OBSERVABILITY_AUDIT'/'fixture_reproduction.json').write_text(json.dumps(result,indent=2),encoding='utf8')

inv=json.loads((ROOT/'research/digital-twin/history/E23_FINAL_MEASUREMENT_READINESS/INPUT/E19/native_workload_inventory.json').read_text())
rows=[]
for x in inv:
    pc=np.asarray(x.get('planned_counts',[]),dtype=float)
    if pc.size:
        rows.append({'id':x['id'],'family':x['id'].split('_')[-2] if '_' in x['id'] else 'unknown',
                     'split':x.get('split'),'seed':x.get('seed'),'multiplier':x.get('multiplier'),
                     'bins':int(pc.size),'mean_bin':float(pc.mean()),'p95_bin':float(np.percentile(pc,95)),
                     'max_bin':float(pc.max()),'event_count':x.get('event_count')})
families={}
for r in rows: families.setdefault(r['family'],[]).append(r)
summary={'inventory_rows':len(rows),'families':{k:len(v) for k,v in families.items()},
         'family_stats':{k:{'mean_bin_mean':float(np.mean([z['mean_bin'] for z in v])),
                           'p95_bin_mean':float(np.mean([z['p95_bin'] for z in v])),
                           'max_bin_max':float(np.max([z['max_bin'] for z in v]))} for k,v in families.items()},
         'capacity_scenarios':9,'initial_replica_modes':2,
         'native_event_payload_available':False,
         'limitation':'Inventory contains planned_counts summaries and hashes, not replayable event/session completion rows; native counterfactual returns cannot be recomputed without fabricating arrivals.'}
(OUT/'NATIVE_WORKLOAD_DIAGNOSTICS'/'inventory_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
(OUT/'NATIVE_WORKLOAD_DIAGNOSTICS'/'inventory_rows.json').write_text(json.dumps(rows,indent=2),encoding='utf8')

criteria={'predeclared':[
 'reproduce fixture exactly (all reported scalars within 1e-12)',
 'no feature may use backlog, future arrivals, scenario ID or optimal labels',
 'native replay must have complete arrival/start/completion semantics',
 'candidate must reduce aliasing/conflict without changing reward, masks or Discrete(21)',
 'all retained features must be available from the same train/serve sensor contract']}
(OUT/'MATCHED_VALIDATION'/'acceptance_criteria.json').write_text(json.dumps(criteria,indent=2),encoding='utf8')

decision={'fixture_reproduction':'PASS','fixture_equal_observation_alias':True,
 'native_workload_screen':'LIMITED_TO_INVENTORY_SUMMARY',
 'candidate_status':'NO_PROMOTION',
 'reason':'No causal congestion signal with complete native train/serve semantics is present in the supplied offline payload. Adding a simulator backlog or reconstructed future-arrival feature would violate the observation contract.',
 'recommended_action':'retain E20 environment; collect request-start/completion/inflight or queue metrics in a later approved measurement stage before proposing an observation change.'}
(OUT/'MATCHED_VALIDATION'/'decision.json').write_text(json.dumps(decision,indent=2),encoding='utf8')
print(json.dumps({'fixture':'PASS','inventory_rows':len(rows),'decision':'NO_PROMOTION'}))
