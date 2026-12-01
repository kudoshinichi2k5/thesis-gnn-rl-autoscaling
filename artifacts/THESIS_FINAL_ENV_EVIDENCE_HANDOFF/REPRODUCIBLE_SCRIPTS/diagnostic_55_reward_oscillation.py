"""Replay all prior nominal action sequences on current exact core; no policy learning."""
from focused_535556_runtime import *

def main():
    rt=Runtime();g=rt.g;out=OUT/'diagnostic_55_reward_oscillation';out.mkdir(parents=True,exist_ok=True)
    source=PRIOR/'action_reward_step_ledger.csv';rt.inputs[str(source.relative_to(ROOT))]=sha(source)
    old=pd.read_csv(source);old=old[old.scenario=='nominal']
    rows=[];episodes=[];reversals=[];max_gap=0.
    for key,df in old.groupby(['policy','family','trace_id','mode'],sort=True):
        policy,f,rid,mode=key;df=df.sort_values('time_sec');assert len(df)==g['EPISODE_STEPS']
        c=rt.core(rt.items[rid],mode);initial_backlog=c.backlog;last={};er=[]
        for j,r in enumerate(df.itertuples()):
            a=int(r.action);t=c.time;mask=c.mask().copy();assert mask[a]
            before=dict(ready=c.ready.tolist(),desired=c.desired.tolist(),physical=c.physical.tolist(),backlog=c.backlog)
            reversal=False;dt=None
            if a:
                svc=g['C'][(a-1)//2];sign=1 if a%2==0 else -1
                if svc in last:
                    dt=t-last[svc][1];reversal=sign!=last[svc][0]
                if reversal:reversals.append(dict(policy=policy,family=f,trace_id=rid,mode=mode,service=svc,time=t,previous_time=last[svc][1],gap_seconds=dt,at_cooldown=bool(np.isclose(dt,g['SCALE_COOLDOWN_SECONDS'])),direction=sign))
                last[svc]=(sign,t)
            else:svc='HOLD';sign=0
            assert c.apply(a);x=c.interval(g['CONTROL_SECONDS']);terms=rt.reward(x,[a] if a else [])
            gap=abs(terms['reward']-r.reward);max_gap=max(max_gap,gap);assert gap<1e-9,(key,j,gap)
            row=dict(policy=policy,family=f,trace_id=rid,mode=mode,decision=j,time_start=t,time_end=c.time,action=a,service=svc,direction=sign,reversal=reversal,gap_since_same_service_action=dt,mask=''.join(map(lambda v:str(int(v)),mask)),**terms,completed=x['completed'],offered=x['rate']*g['CONTROL_SECONDS'],p95_proxy_ms=x['p95_proxy_ms'],cpu_request_core_seconds=x['cost'],terminal_backlog=c.backlog,conservation_residual=c.total_arrived-c.total_done-c.backlog,ready=json.dumps(c.ready.tolist()),desired=json.dumps(c.desired.tolist()),physical=json.dumps(c.physical.tolist()),before=json.dumps(before),pending_transitions=json.dumps(c.transitions),prior_reward=r.reward,reward_replay_abs_error=gap,truncated=j==g['EPISODE_STEPS']-1,terminated=False)
            rows.append(row);er.append(row)
        episodes.append(dict(policy=policy,family=f,trace_id=rid,mode=mode,steps=len(er),initial_backlog=initial_backlog,terminal_backlog=c.backlog,pending_transitions_at_tail=len(c.transitions),episode_return=sum(r['reward'] for r in er),**{k:sum(r[k] for r in er) for k in ['latency_penalty','backlog_penalty','resource_penalty','churn_penalty','cpu_request_core_seconds','completed','offered']},mean_backlog=np.mean([r['mean_backlog'] for r in er]),mean_p95_proxy_ms=np.mean([r['p95_proxy_ms'] for r in er]),up=sum(r['direction']==1 for r in er),down=sum(r['direction']==-1 for r in er),reversals=sum(r['reversal'] for r in er),reversals_at_90s=sum(r['reversal'] and np.isclose(r['gap_since_same_service_action'],90) for r in er)))
    csvout(out/'full_step_ledger.csv',rows);csvout(out/'episode_ledger.csv',episodes);csvout(out/'reversal_events.csv',reversals)
    ep=pd.DataFrame(episodes)
    summary=ep.groupby('policy').agg(episodes=('episode_return','size'),mean_return=('episode_return','mean'),mean_terminal_backlog=('terminal_backlog','mean'),max_terminal_backlog=('terminal_backlog','max'),up=('up','sum'),down=('down','sum'),reversals=('reversals','sum'),reversals_at_90s=('reversals_at_90s','sum'),latency_penalty=('latency_penalty','sum'),backlog_penalty=('backlog_penalty','sum'),resource_penalty=('resource_penalty','sum'),churn_penalty=('churn_penalty','sum'))
    summary.to_csv(out/'policy_summary.csv')
    save(out/'checks.json',dict(steps=len(rows),episodes=len(episodes),max_reward_replay_abs_error=max_gap,all_steps_reconciled=True,scope='All 7 prior nominal policies/baselines, 4 D1 TRAIN development traces, 2 initial modes; historical deterministic actions replayed, no fresh inference or training',tail='Time-limit truncation adds no terminal backlog charge. Finite evaluation omits future liability; terminal backlog and pending transitions are reported separately; no claim that the finite return accounts for all future cost.',penalty_units='latency and backlog share BASE_OPS; backlog is time-averaged client-equivalent work, not backlog integral seconds; correlated with queue contribution in latency proxy',stress_scenarios='Not replayed here; nominal exact frozen definitions only'))
    rt.provenance(out);print(summary.to_string())

if __name__=='__main__':main()
