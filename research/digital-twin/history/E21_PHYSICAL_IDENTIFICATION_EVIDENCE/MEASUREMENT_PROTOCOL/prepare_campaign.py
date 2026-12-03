"""Offline registration only. No SSH, Kubernetes or HTTP operations."""
from pathlib import Path
import sys,json,csv,random,hashlib,itertools
P=Path(__file__).resolve().parent
ROOT=P.parents[1]
SOURCE=P/'source'
sys.path.insert(0,str(SOURCE if SOURCE.exists() else ROOT/'load-testing'))
from d3_locust_adapter import build_trace_from_registration,planned_event_hash
def main():
 rng=random.Random(20261127);rows=[];traces=P/'traces';traces.mkdir(exist_ok=True)
 for family,rep,level in itertools.product(['nhpp','pareto'],range(2),[0.5,1.0]):
  seed=210000+rep;block=f'{family}_{seed}_{level}'
  trace=build_trace_from_registration(family,seed,900,level)
  digest=planned_event_hash(trace)
  (traces/(block+'.json')).write_text(json.dumps(trace,sort_keys=True),encoding='utf-8')
  configs=[(1,1),(2,1),(1,2),(2,2)];rng.shuffle(configs)
  for order,(f,c) in enumerate(configs):rows.append(dict(block=block,order=order,family=family,seed=seed,load_multiplier=level,frontend=f,currencyservice=c,trace_hash=digest,duration_s=900,steady_start_s=300,status='PLANNED_NOT_EXECUTED',physical_pod_budget=None,live_authorized=False))
 with (P/'E21-P01_manifest.csv').open('w',newline='',encoding='utf-8') as o:
  w=csv.DictWriter(o,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
 assert len(rows)==32
 for block in {r['block'] for r in rows}:
  b=[r for r in rows if r['block']==block]
  assert len({r['trace_hash'] for r in b})==1
  assert {(r['frontend'],r['currencyservice']) for r in b}=={(1,1),(2,1),(1,2),(2,2)}
 result=dict(arms=32,independent_seeds_per_family=2,blocks=8,trace_files=8,within_block_trace_match=True,live_execution=False,seconds_excluding_initialization=32*900,limitations=['Thiết kế tối thiểu khởi đầu; chưa đủ CI tin cậy hoặc chứng minh plateau','Load 0.5/1.0 là mức thiết kế, không chứng minh saturation','Cần capacity proof và authorization trước thực thi'])
 (P/'E21-P02_dry_run.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(dict(arms=32,blocks=8,offline_assertions_passed=True)))
if __name__=='__main__':main()
