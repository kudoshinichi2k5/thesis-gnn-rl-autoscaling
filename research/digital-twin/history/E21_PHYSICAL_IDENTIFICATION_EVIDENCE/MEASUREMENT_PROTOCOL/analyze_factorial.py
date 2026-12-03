"""Input: block,frontend,currencyservice,throughput,p95_ms,error_fraction."""
import argparse,csv,json
from pathlib import Path
def analyze(rows):
 blocks={}
 for r in rows:blocks.setdefault(r['block'],{})[(int(r['frontend']),int(r['currencyservice']))]=r
 result=[]
 for block,b in blocks.items():
  if set(b)!={(1,1),(2,1),(1,2),(2,2)}:raise ValueError('Incomplete factorial block')
  for metric in ['throughput','p95_ms','error_fraction']:
   y={k:float(v[metric]) for k,v in b.items()}
   result.append(dict(block=block,metric=metric,frontend_at_c1=y[2,1]-y[1,1],frontend_at_c2=y[2,2]-y[1,2],currency_at_f1=y[1,2]-y[1,1],currency_at_f2=y[2,2]-y[2,1],interaction=y[2,2]-y[2,1]-y[1,2]+y[1,1]))
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input');p.add_argument('--out');p.add_argument('--self-test',action='store_true');a=p.parse_args()
 if a.self_test:
  data=[dict(block='fixture',frontend=f,currencyservice=c,throughput=3*f+2*c+f*c,p95_ms=1,error_fraction=0) for f in [1,2] for c in [1,2]]
  r=analyze(data);assert r[0]['interaction']==1;assert r[1]['interaction']==0;print('PASS: synthetic factorial interaction')
 else:
  r=analyze(list(csv.DictReader(open(a.input,encoding='utf-8-sig'))));Path(a.out).write_text(json.dumps(r,indent=2),encoding='utf-8')
