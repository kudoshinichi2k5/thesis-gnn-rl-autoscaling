"""Privileged scripted pair diagnostic, not a trained or deployable joint policy."""
import copy
import itertools
from focused_535556_runtime import *

def atomic(core,actions,g):
    """Validate full batch on pre-state, then commit through exact core.apply.

    At most two distinct services. Physical post admission = physical + UP;
    DOWN gives no budget credit before drain. All-or-none on rejection.
    """
    actions=list(actions)
    if not 1<=len(actions)<=2 or any(a<=0 or a>=21 for a in actions):return False,'domain'
    services=[(a-1)//2 for a in actions]
    if len(set(services))!=len(services):return False,'duplicate_service'
    if not all(core.mask()[a] for a in actions):return False,'prestate_mask'
    if int(core.physical.sum())+sum(a%2==0 for a in actions)>g['POD_BUDGET']:return False,'physical_budget_no_down_credit'
    # Work on a private transaction copy; no partial commit on any exception.
    candidate=copy.deepcopy(core)
    for a in actions:
        assert candidate.apply(a)
    assert candidate.physical.sum()<=g['POD_BUDGET']
    core.__dict__.clear();core.__dict__.update(candidate.__dict__)
    return True,'admitted'

def state(c):
    return dict(ready=c.ready.tolist(),desired=c.desired.tolist(),physical=c.physical.tolist(),last=c.last.tolist(),transitions=c.transitions,time=c.time,backlog=c.backlog)

def main():
    rt=Runtime();g=rt.g;out=OUT/'diagnostic_56_atomic_vs_serialized';out.mkdir(parents=True,exist_ok=True)
    fixtures=[];item=rt.items[rt.cal['development_ids'][0]]
    # All permutations of a mixed batch at the full physical budget must reject.
    c=rt.core(item,'minimum');i=g['SI']['frontend'];c.ready[i]+=g['POD_BUDGET']-11;c.desired=c.ready.copy();c.physical=c.ready.copy()
    down=1+2*g['C'].index('frontend');up=2+2*g['C'].index('currencyservice')
    for acts in itertools.permutations([down,up]):
        test=copy.deepcopy(c);before=state(test);ok,why=atomic(test,acts,g)
        assert not ok and state(test)==before
        fixtures.append(dict(case='full_budget_mixed_no_credit',actions=list(acts),accepted=ok,reason=why,unchanged=True))
    serial=copy.deepcopy(c);assert serial.apply(down);assert not serial.apply(up)
    physical_before=int(serial.physical.sum());serial.interval(g['CONTROL_SECONDS']);assert serial.apply(up)
    fixtures.append(dict(case='serialized_down_then_up_after_drain',accepted=True,physical_immediately_after_down=physical_before,up_admitted_after_seconds=g['CONTROL_SECONDS']))
    # One free slot is insufficient for two UP, even though each marginal mask allows UP.
    c=rt.core(item,'minimum');c.ready[i]+=g['POD_BUDGET']-12;c.desired=c.ready.copy();c.physical=c.ready.copy()
    pair=[2+2*g['C'].index(s) for s in ('currencyservice','cartservice')]
    assert all(c.mask()[a] for a in pair)
    before=state(c);ok,why=atomic(c,pair,g);assert not ok and state(c)==before
    fixtures.append(dict(case='two_up_one_slot',accepted=ok,reason=why,unchanged=True))
    # A feasible mixed batch has identical immediate state in either service order.
    c=rt.core(item,'minimum');c.ready[i]=2;c.desired=c.ready.copy();c.physical=c.ready.copy()
    a=copy.deepcopy(c);b=copy.deepcopy(c);assert atomic(a,[down,up],g)[0] and atomic(b,[up,down],g)[0]
    sa=state(a);sb=state(b);sa['transitions']=sorted(sa['transitions']);sb['transitions']=sorted(sb['transitions']);assert sa==sb
    fixtures.append(dict(case='feasible_mixed_permutation',accepted=True,order_invariant=True))
    rows=[];episodes=[];schedules=[]
    for rid in rt.cal['development_ids']:
        item=rt.items[rid]
        for mode in ('recorded','minimum'):
            origin=rt.core(item,mode)
            capacities=np.divide((g['LIMIT']-g['IDLE'])*origin.ready,g['WORK'],out=np.full(11,np.inf),where=g['WORK']>1e-12)
            ranked=[int(i) for i in np.argsort(capacities) if i in g['CI']][:2]
            ups=[2+2*list(g['CI']).index(i) for i in ranked]
            # Identical predeclared request stream; privileged bottleneck choice at reset.
            schedule={0:ups,15:[a-1 for a in ups],30:ups,45:[a-1 for a in ups]}
            for j,acts in schedule.items():schedules.append(dict(trace_id=rid,mode=mode,decision=j,actions=acts,services=[g['S'][i] for i in ranked]))
            for arm in ('serialized_one_per_30s','atomic_bounded_two'):
                c=copy.deepcopy(origin);pending=[];er=[];rejected=0;applied_count=0;last={}
                for j in range(g['EPISODE_STEPS']):
                    if j in schedule:
                        assert not pending,'Request batch did not finish before next schedule'
                        pending=list(schedule[j])
                    t=c.time;before=state(c);applied=[];reason='no_pending';requested=list(pending)
                    if pending:
                        if arm=='atomic_bounded_two':
                            ok,reason=atomic(c,pending,g)
                            if ok:applied=list(pending);pending=[]
                            else:rejected+=1
                        else:
                            # FIFO queue; blocked first item retries next decision, no reorder.
                            if c.apply(pending[0]):applied=[pending.pop(0)];reason='admitted_one'
                            else:rejected+=1;reason='blocked_retry'
                    reversals=0
                    for act in applied:
                        svc=(act-1)//2;sign=1 if act%2==0 else -1
                        reversals+=int(svc in last and last[svc]!=sign);last[svc]=sign
                    x=c.interval(g['CONTROL_SECONDS']);terms=rt.reward(x,applied);applied_count+=len(applied)
                    row=dict(trace_id=rid,family=item['family'],mode=mode,arm=arm,decision=j,time=t,requested=json.dumps(requested),applied=json.dumps(applied),pending=json.dumps(pending),admission=reason,**terms,terminal_backlog=c.backlog,cpu_request_core_seconds=x['cost'],p95_proxy_ms=x['p95_proxy_ms'],completed=x['completed'],offered=x['rate']*g['CONTROL_SECONDS'],reversals=reversals,before=json.dumps(before),after=json.dumps(state(c)),conservation_residual=c.total_arrived-c.total_done-c.backlog)
                    rows.append(row);er.append(row)
                episodes.append(dict(trace_id=rid,family=item['family'],mode=mode,arm=arm,episode_return=sum(r['reward'] for r in er),terminal_backlog=c.backlog,pending_requests=len(pending),pending_transitions=len(c.transitions),initial_backlog=origin.backlog,applied_operations=applied_count,rejected_decisions=rejected,mean_p95_proxy_ms=np.mean([r['p95_proxy_ms'] for r in er]),mean_backlog=np.mean([r['mean_backlog'] for r in er]),**{k:sum(r[k] for r in er) for k in ['latency_penalty','backlog_penalty','resource_penalty','churn_penalty','cpu_request_core_seconds','completed','offered','reversals']}))
    csvout(out/'step_ledger.csv',rows);csvout(out/'episodes.csv',episodes);save(out/'requested_schedule.json',schedules);save(out/'admission_fixtures.json',fixtures)
    ep=pd.DataFrame(episodes);metrics=['episode_return','terminal_backlog','mean_backlog','mean_p95_proxy_ms','cpu_request_core_seconds','completed','applied_operations']
    pivot=ep.pivot(index=['trace_id','family','mode'],columns='arm',values=metrics)
    delta=pivot.xs('atomic_bounded_two',level='arm',axis=1)-pivot.xs('serialized_one_per_30s',level='arm',axis=1);delta.to_csv(out/'paired_atomic_minus_serialized.csv')
    save(out/'scope.json',dict(privileged=True,hypothetical=True,trained_policy=False,batch_bound=2,admission='All-or-none, distinct services, prestate masks, physical.sum + number_UP <= budget; no DOWN credit before drain',joint_reward='Hypothetical extension: exact QoS/cost terms and churn=number applied services/10; current notebook only supports one action',schedule='Two lowest modeled per-service capacities at reset; UP at decisions 0,30 and inverse DOWN at 15,45; same requests in both arms, FIFO serialized one action per 30s; blocked batch retried',tail='Terminal backlog and transitions separate; no future-liability accounting beyond 60 decisions',causal_claim=False,fixtures_passed=len(fixtures),episodes=len(episodes)))
    rt.provenance(out);print(delta.to_string())

if __name__=='__main__':main()
