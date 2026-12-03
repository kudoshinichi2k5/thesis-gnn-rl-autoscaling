"""Offline staged registration using native trace generator. No live calls."""
import argparse,hashlib,itertools,json,random,sys
from pathlib import Path
from factorial_analysis import digest
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P/'native'))
from d3_locust_adapter import build_trace_from_registration,planned_event_hash
SERVICES=['frontend','adservice','cartservice','checkoutservice','currencyservice','emailservice','paymentservice','productcatalogservice','recommendationservice','shippingservice']
def prepare(out,seed=220027):
 out=Path(out);out.mkdir(parents=True,exist_ok=True);(out/'traces').mkdir(exist_ok=True)
 rng=random.Random(seed);arms=[];blocks=[]
 for family,rep,level in itertools.product(('nhpp','pareto'),range(2),(.5,1.)):
  workload_seed=220100+rep;bid=f'{family}-{workload_seed}-{level:g}';trace=build_trace_from_registration(family,workload_seed,900,level);trace_hash=planned_event_hash(trace)
  trace_path=f'traces/{bid}.json';(out/trace_path).write_text(json.dumps(trace,sort_keys=True,allow_nan=False),encoding='utf-8')
  configs=[(1,1),(2,1),(1,2),(2,2)];rng.shuffle(configs)
  stage='QUALIFICATION' if rep==0 and level==.5 else ('BRACKET_QUALIFICATION' if rep==0 else 'REPLICATION')
  blocks.append(dict(block_id=bid,stage=stage,family=family,seed=workload_seed,load_level=level,gate='requires_live_authorization_and_trace_qualification'))
  for order,(f,c) in enumerate(configs):
   arms.append(dict(arm_id=f'{bid}-f{f}c{c}',block_id=bid,stage=stage,order=order,family=family,seed=workload_seed,load_level=level,frontend=f,currencyservice=c,trace_path=trace_path,trace_hash=trace_hash,duration_seconds=900,steady_start_seconds=300,status='PLANNED_NOT_EXECUTED'))
 manifest=dict(schema='e22-factorial-campaign-v1',campaign_id='E22-staged-factorial',context=None,namespace=None,server=None,services=SERVICES,baseline=None,initial_state_hash=None,arms=arms,blocks=blocks,timeout_seconds=300,stabilization_seconds=60,workload_argv=None,receipt_path=None,live_authorized=False,physical_capacity_proof=None,randomization_seed=seed,block_order_policy='prespecified stage then family; arm permutation fixed',safety=dict(max_clock_error_seconds=.1,max_client_lag_ms=100,max_http_error_fraction=.05,max_p95_ms=5000,window_seconds=30,min_requests=100,consecutive_bad_p95_windows=2,max_telemetry_age_seconds=10))
 manifest['registration_hash']=digest(manifest);(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
 assert len(arms)==32
 for b in blocks:
  subset=[a for a in arms if a['block_id']==b['block_id']];assert len(subset)==4 and len({a['trace_hash'] for a in subset})==1
 (out/'offline_registration_test.json').write_text(json.dumps(dict(arms=32,blocks=8,stages=['QUALIFICATION','BRACKET_QUALIFICATION','REPLICATION'],trace_matching='PASS',live_execution=False,authorization='ABSENT',total_arm_seconds_if_all_authorized=28800),indent=2),encoding='utf-8')
 return manifest
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args();m=prepare(a.out);print(json.dumps(dict(arms=len(m['arms']),live=False)))
