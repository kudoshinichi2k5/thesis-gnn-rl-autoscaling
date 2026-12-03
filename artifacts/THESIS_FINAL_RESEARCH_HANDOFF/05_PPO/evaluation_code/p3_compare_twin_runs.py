#!/usr/bin/env python3
"""Read-only P3 comparison of frozen v11.9 vs structural-fix v11.9.1 results.
Uses existing validation diagnostic summaries ONLY; this is NOT model selection.
The script refuses missing gates, missing readiness evidence, and PPO/TEST breaches.
Python 3.8+, stdlib+pandas. Never touches K3s or Kaggle.
"""
import argparse,json,zipfile
from pathlib import Path
import pandas as pd

NAMES = {'gates':'digital_twin_gates.csv',
         'scenarios':'conditional_validation_by_scenario.csv',
         'training':'v11_training_authorization.json'}
EXPECTED_SCENARIOS={'mmpp','nhpp','onoff','pareto'}
KNOWN_GATES={'replica_support','startup_support','capacity_onset_observed',
             'capacity_support_train','graph_fanout_support',
             'workload_support_identified','cluster_interaction_support',
             'graph_load_accuracy','finite_nll','interval_coverage','latency_skill',
             'frontend_slo_calibration','conditional_rollout_skill',
             'conditional_rollout_slo_calibration','autonomous_finite',
             'replica_action_sensitivity','randomized_intervention_evidence'}

def load_zip(path,structural):
    z=zipfile.ZipFile(path)
    names=z.namelist()
    def csv(suffix):
        hits=[n for n in names if n.endswith('/'+suffix) or n==suffix]
        if len(hits)!=1:raise RuntimeError(f'{path}: {suffix} missing or duplicated: {hits}')
        return pd.read_csv(z.open(hits[0]))
    def js(suffix):
        hits=[n for n in names if n.endswith('/'+suffix) or n==suffix]
        if len(hits)!=1: raise RuntimeError(f'{path}: {suffix} missing/duplicate')
        return json.loads(z.read(hits[0]))
    gates=csv(NAMES['gates'])
    if gates.shape[1]!=2: raise RuntimeError('Unexpected gate schema '+str(gates.columns.tolist()))
    gates.columns=['name','passed']
    truth={'true':True,'false':False,'1':True,'0':False}
    g={str(k): truth.get(str(v).strip().lower()) for k,v in gates.itertuples(index=False,name=None)}
    if set(g)!=KNOWN_GATES or None in g.values(): raise RuntimeError('Gate names/types unexpectedly changed')
    sc=csv(NAMES['scenarios'])
    if set(sc['scenario'])!=EXPECTED_SCENARIOS: raise RuntimeError('Missing/duplicate scenarios')
    for c in ('mae_ms','baseline_mae_ms','slo_rate_error','samples'):
        if c not in sc.columns: raise RuntimeError('Scenario metric missing: '+c)
    auth=js(NAMES['training'])
    if auth.get('sealed_test_opened') is not False or auth.get('policy_training_executed') is not False:
        raise RuntimeError('FAIL-CLOSED: sealed TEST was opened or PPO trained')
    ready=csv('p2b_episode_initial_ready_evidence.csv') if structural else None
    if structural:
        if ready.empty: raise RuntimeError('No P2B READY evidence generated')
        # This table is required for inspection, and we never assume its row schema.
    z.close()
    return g,sc,auth,ready


def main(base,new,out):
    baseg,basesc,_,_=load_zip(base,False)
    newg,newsc,auth,ready=load_zip(new,True)
    compare=basesc.merge(newsc,on='scenario',suffixes=('_v119','_v1191'),validate='one_to_one')
    compare['delta_mae_ms']=compare['mae_ms_v1191']-compare['mae_ms_v119']
    compare['delta_slo_error']=compare['slo_rate_error_v1191']-compare['slo_rate_error_v119']
    gatecomp=pd.DataFrame([{'gate':k,'v119':baseg[k],'v1191':newg[k],'changed':baseg[k]!=newg[k]} for k in sorted(KNOWN_GATES)])
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    compare.to_csv(out/'p3_scenario_comparison.csv',index=False)
    gatecomp.to_csv(out/'p3_gate_comparison.csv',index=False)
    ready.to_csv(out/'p3_initial_ready_evidence.csv',index=False)
    conclusion={
        'method':'Descriptive repeat of ALREADY-REVIEWED validation; no selection or independent generalization claim',
        'old_pass_count':sum(baseg.values()),'new_pass_count':sum(newg.values()),
        'changed_gates':gatecomp.loc[gatecomp.changed,'gate'].tolist(),
        'seal_test_unopened':True,'ppo_not_executed':True,
        'structural_evidence_rows':len(ready),
        'onoff_mae_v119_ms':float(compare.loc[compare.scenario=='onoff','mae_ms_v119'].iloc[0]),
        'onoff_mae_v1191_ms':float(compare.loc[compare.scenario=='onoff','mae_ms_v1191'].iloc[0]),
        'onoff_slo_error_v119':float(compare.loc[compare.scenario=='onoff','slo_rate_error_v119'].iloc[0]),
        'onoff_slo_error_v1191':float(compare.loc[compare.scenario=='onoff','slo_rate_error_v1191'].iloc[0]),
        'no_scientific_pass_claim':True,
        'next':'Review autonomous action-conditioned validity and training support; do not open TEST or enable PPO because this comparison alone looks better.',
    }
    (out/'p3_comparison_decision.json').write_text(json.dumps(conclusion,indent=2,ensure_ascii=False)+'\n')
    print('PASS: required output files found; TEST sealed; PPO locked')
    print(f'Gates: v11.9={sum(baseg.values())}/17 ; v11.9.1={sum(newg.values())}/17')
    print(compare[['scenario','mae_ms_v119','mae_ms_v1191','delta_mae_ms','slo_rate_error_v119','slo_rate_error_v1191','delta_slo_error']].to_string(index=False))
    print('Report:',out)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--old',required=True,help='results (8).zip (v11.9)')
    p.add_argument('--new',required=True,help='twin_v11_9_1_P2B_STRUCTURAL_REVIEW.zip')
    p.add_argument('--out',required=True)
    a=p.parse_args(); main(a.old,a.new,a.out)
