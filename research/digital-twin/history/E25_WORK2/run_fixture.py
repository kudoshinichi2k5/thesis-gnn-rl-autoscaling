"""Synthetic offered-rate fixture; not a native workload or physical validation."""
import json, copy
from pathlib import Path
from collections import deque
import numpy as np
root=Path(__file__).resolve().parent
cal=json.loads((root/'reduced_calibration.json').read_text())
reg=json.loads((root/'capacity_ensemble_contract.json').read_text())
S=reg['services']; SI={n:i for i,n in enumerate(S)}; C=[n for n in S if n!='redis-cart']; CI=np.array([SI[n] for n in C])
edges=[('frontend',t) for t in ['productcatalogservice','currencyservice','cartservice','recommendationservice','shippingservice','checkoutservice','adservice']]+[('recommendationservice','productcatalogservice')]+[('checkoutservice',t) for t in ['paymentservice','productcatalogservice','shippingservice','emailservice','currencyservice','cartservice']]+[('cartservice','redis-cart')]
EI=np.array([(SI[a],SI[b]) for a,b in edges])
NODE='rps_in rps_in_delta rps_per_replica latency_p50_ms latency_p95_ms cpu_cores mem_mib net_rx_kBps net_tx_kBps replicas'.split()
EDGE='call_rate call_ratio edge_latency_p95_ms'.split()
DT=10.; K=12; WARMUP_SECONDS=180; EPISODE_STEPS=60; CONTROL_SECONDS=30; POD_BUDGET=18; SCALE_COOLDOWN_SECONDS=90; SIM_MAX_PER_SERVICE=None
START=np.array(cal['start']); DRAIN_TIME=np.array(cal['drain']); LIMIT=np.array(cal['capacity']); IDLE=np.array(cal['cpu'])[:,0]; WORK=np.array(cal['cpu'])[:,1]; REQUEST=np.array(cal['request'])
LAG={k:np.array(v) for k,v in cal['lag'].items()}; RATE={k:np.array(v) for k,v in cal['rate'].items()}; EDGE_RATE={k:np.array(v) for k,v in cal['edge_rate'].items()}
RESOURCE={k:np.array(v) for k,v in cal['resource'].items()}; LAT_COEF={k:np.array(v) for k,v in cal['latency'].items()}; EDGE_LAT=np.array(cal['edge_latency']); QCOEF=np.array(cal['qos']); QUEUE_GAIN=cal['queue_delay_gain']; DEADLINE_MS=cal['deadline_ms']
def planned_counts(events,family,T,offset=0.):
    a=np.zeros(T)
    for ev in events:
        t=int((float(ev['t'])+offset)//DT)
        if 0<=t<T:
            a[t]+=1 if ev['kind']=='request' else int(ev['size'])+(3 if family=='pareto' else 1)
    return a

def lag_matrix(a):
    return np.column_stack([np.r_[np.zeros(k),a][:len(a)] for k in range(K)])

def pressure(rate,ready):
    return (IDLE*ready+WORK*rate)/np.maximum(LIMIT*ready,1e-9)

def qos_features(rate,ready):
    p=pressure(rate,ready)
    return np.r_[1.,rate,p,np.maximum(p-.7,0.)**2]

def sensors(f,rate,ready,cpu,rate40,prev):
    r=RATE[f]*rate; e=EDGE_RATE[f]*rate; x=np.zeros((11,10)); z=np.zeros((15,3));
    values={'rps_in':r,'rps_in_delta':r-prev,'rps_per_replica':r/np.maximum(ready,1),'cpu_cores':cpu,'replicas':ready}
    for n,coef in RESOURCE.items(): values[n]=coef[:,0]*ready+coef[:,1]*rate40
    for n,coef in LAT_COEF.items(): values[n]=np.where(r>0,coef[:,0]+coef[:,1]*r/np.maximum(ready,1),0.)
    values['latency_p95_ms']=np.maximum(values['latency_p95_ms'],values['latency_p50_ms'])
    for n,v in values.items(): x[:,NODE.index(n)]=v
    for n,v in {'call_rate':e,'call_ratio':np.divide(e,r[EI[:,0]],out=np.zeros_like(e),where=r[EI[:,0]]>0),'edge_latency_p95_ms':np.where(e>0,EDGE_LAT[:,0]+EDGE_LAT[:,1]*e/np.maximum(ready[EI[:,1]],1),0.)}.items():z[:,EDGE.index(n)]=v
    return x.astype(np.float32),z.astype(np.float32),r

def build_action_mask(desired,ready,physical,cooldown,pod_budget,max_per_service=None):
    desired,ready,physical,cooldown=map(np.asarray,(desired,ready,physical,cooldown))
    assert all(a.shape==(11,) and np.isfinite(a).all() for a in (desired,ready,physical,cooldown))
    m=np.zeros(21,dtype=bool);m[0]=True
    for j,i in enumerate(CI):
        # Only physical feasibility. No preference based on CPU, RPS, backlog or forecast.
        stable=desired[i]==ready[i]==physical[i] and cooldown[i]<=1e-9
        m[1+2*j]=stable and desired[i]>1
        m[2+2*j]=stable and physical.sum()<pod_budget and (max_per_service is None or desired[i]<max_per_service)
    return m

exec(compile((root/"corrected_core_exact.py").read_text(), "corrected_core_exact.py", "exec"))

def core_fixture(early):
    c=ReducedCore('pareto',[],0)
    rates=np.r_[np.full(6,early),np.full(24,51.5),np.full(60,45.)]
    # Inject effective offered rates after the arrival mapping for a controlled structural test.
    c.lag=np.zeros((len(rates),12)); c.lag[:,0]=rates/LAG['pareto'][0]
    for _ in range(10): c.interval(30)
    return c

def branch(c,acts):
    c=copy.deepcopy(c); ret=0.; q=0.; cost=0.
    for x in acts:
        assert c.apply(x)
        r=c.interval(30)
        ret-=.8*(r['qos_loss']+r['mean_backlog'])/cal['base_ops']+.2*max(0.,(r['cost']/30-REQUEST.sum())/REQUEST.sum())+.002*(x!=0)
        q+=r['mean_backlog']; cost+=r['cost']
    return dict(return_180s=float(ret),terminal_backlog=float(c.backlog),mean_backlog=float(q/len(acts)),cpu_request_core_seconds=float(cost))

a,b=core_fixture(30),core_fixture(80)
equality={name:bool(np.array_equal(getattr(a,name),getattr(b,name))) for name in ['history','edges','desired','ready','physical','last']}
equality['mask']=bool(np.array_equal(a.mask(),b.mask()))
assert all(equality.values())
schedules={'hold':[0]*6,'up_currency':[10]+[0]*5,'up_currency_then_frontend':[10,2]+[0]*4}
result={'scope':'synthetic structural counterexample; no native arrival replay, PPO, frozen predictor execution, or physical measurements','capacity':float(np.min((LIMIT-IDLE)/WORK)), 'equal_inputs':equality,'anchor_backlog':{'A':float(a.backlog),'B':float(b.backlog)},'schedules':schedules,'branches':{n:{k:branch(c,v) for k,v in schedules.items()} for n,c in [('A',a),('B',b)]}}
assert max(result['branches']['A'],key=lambda k:result['branches']['A'][k]['return_180s'])=='hold'
assert max(result['branches']['B'],key=lambda k:result['branches']['B'][k]['return_180s'])=='up_currency_then_frontend'
print(json.dumps(result,indent=2))
