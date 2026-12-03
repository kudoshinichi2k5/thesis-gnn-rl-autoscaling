"""Shared V4 train/serve observation and feasibility functions.
Requires the exported policy_representation.json and frozen GAT-GRU predictor.
Caller must acquire causal telemetry and validate freshness and missingness; no live API calls here.
"""
import numpy as np

def configure(contract,predictor):
    global S,C,SI,CI,NODE,FROZEN_PREDICTOR,_OBS_SCALE_65,_OBS_SCALE_105
    S=list(contract['all_services']); C=list(contract['service_order']); SI={s:i for i,s in enumerate(S)}; CI=np.array([SI[s] for s in C]); NODE=list(contract['node_features']); FROZEN_PREDICTOR=predictor
    _OBS_SCALE_65=np.asarray(contract['obs_scale_65']); _OBS_SCALE_105=np.asarray(contract['obs_scale_105'])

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

def build_raw_observation(node_history,edge_history,desired,ready,physical,cooldown,request_per_pod,predictive=True):
    x=np.asarray(node_history,dtype=np.float32); e=np.asarray(edge_history,dtype=np.float32)
    desired,ready,physical,cooldown,request_per_pod=[np.asarray(a,dtype=float) for a in (desired,ready,physical,cooldown,request_per_pod)]
    assert x.shape==(18,11,10) and e.shape==(18,15,3) and np.isfinite(x).all() and np.isfinite(e).all()
    assert all(a.shape==(11,) and np.isfinite(a).all() for a in (desired,ready,physical,cooldown,request_per_pod))
    assert np.all(request_per_pod>0) and np.all(physical>=ready) and np.all((cooldown>=0)&(cooldown<=1))
    # Application CPU cores from the latest trailing 40s measurement / physical Pod CPU requests.
    # This is explicitly NOT native HPA's CPU metric (different pod/metric population).
    cpu=np.maximum(x[-1,:,NODE.index('cpu_cores')],0.)
    util=cpu/np.maximum(request_per_pod*physical,1e-9)
    rates=np.maximum(x[:,:,NODE.index('rps_in')],0.)
    current=rates[-3:].mean(axis=0); previous=rates[-6:-3].mean(axis=0); fe=SI['frontend']
    span_present=bool(rates[-1,fe]>0)
    span_p95=max(0.,float(x[-1,fe,NODE.index('latency_p95_ms')])) if span_present else 0.
    base=np.column_stack([util[CI],current[CI],desired[CI],ready[CI],physical[CI],cooldown[CI]]).ravel()
    base=np.r_[base,current[fe],span_p95,current[fe]-previous[fe],util[SI['redis-cart']],float(span_present)].astype(np.float32)
    if predictive:
        pred=FROZEN_PREDICTOR.predict(x[None],e[None])[0]
        assert pred.shape==(6,11,2) and np.isfinite(pred).all()
        out=np.array([pred[h,i,k] for i in CI for h in (2,5) for k in (1,0)],dtype=np.float32)
        base=np.r_[base,np.maximum(out,0.)].astype(np.float32)
    assert base.shape==((105,) if predictive else (65,)) and np.isfinite(base).all()
    return base

def policy_observation(raw,predictive):
    scale=_OBS_SCALE_105 if predictive else _OBS_SCALE_65
    raw=np.asarray(raw,dtype=np.float64)
    assert raw.shape==scale.shape and np.isfinite(raw).all() and np.all(np.delete(raw,62)>=0)
    # Monotone signed log compression; only the load trend may be negative.
    # No feature is discarded or saturated at a hard clipping boundary.
    out=(np.sign(raw)*np.log1p(np.abs(raw)/scale)).astype(np.float32)
    assert np.isfinite(out).all()
    return out
