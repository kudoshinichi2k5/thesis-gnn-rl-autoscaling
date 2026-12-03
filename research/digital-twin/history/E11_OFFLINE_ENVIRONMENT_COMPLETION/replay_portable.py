from portable_runtime import *
import pandas as pd
items=json.loads((P/'events.json').read_text());rows=[]
for version in ['original','corrected']:
 ns=dict(g)
 if version=='corrected':exec((P/'corrected_core.py').read_text(),ns)
 for rid in cal['development_ids']:
  item=items[rid]
  for mode in ['minimum','recorded']:
   for schedule in ['HOLD','F_UP_HOLD','C_UP_HOLD','FC_UP_HOLD','cycle180']:
    initial=item['initial'] if mode=='recorded' else dict.fromkeys(g['S'],1)
    c=ns['ReducedCore'](item['family'],item['events'],17000,initial=initial);c.interval(180)
    for j in range(60):
     f=2+2*g['C'].index('frontend');cu=2+2*g['C'].index('currencyservice');act=0
     if schedule=='F_UP_HOLD' and j==0:act=f
     if schedule=='C_UP_HOLD' and j==0:act=cu
     if schedule=='FC_UP_HOLD' and j in [0,1]:act=[f,cu][j]
     if schedule=='cycle180':act=[f,cu,0,f-1,cu-1,0][j%6]
     ok=c.apply(act);applied=act if ok else 0;x=c.interval(30)
     slo=(x['qos_loss']+x['mean_backlog'])/g['BASE_OPS'];cost=max(0.,(x['cost']/30-g['REQUEST'].sum())/g['REQUEST'].sum());churn=float(applied!=0)/10
     reward=-(g['SLO_WEIGHT']*slo+g['COST_WEIGHT']*cost+g['CHURN_WEIGHT']*churn)
     rows.append(dict(run_id=rid,mode=mode,schedule=schedule,version=version,step=j,reward=reward,completed=x['completed'],terminal_backlog=c.backlog))
new=pd.DataFrame(rows);old=pd.read_csv(P/'E11O-04_steps.csv');keys=['run_id','mode','schedule','version','step'];m=new.merge(old,on=keys,suffixes=('_new','_old'),validate='one_to_one');assert len(m)==4800
res={k:float(abs(m[k+'_new']-m[k+'_old']).max()) for k in ['reward','completed','terminal_backlog']};assert max(res.values())<1e-8
(P/'E11O-16_portable_replay_test.json').write_text(json.dumps(dict(rows=len(m),max_residual=res,passed=True),indent=2));print(json.dumps(res))
