#!/usr/bin/env python3
"""P2 decision diagnostics for pre-existing D1 TRAIN / D2 PILOT evidence.

NO K3s, model training, validation/test reads, parameter fitting, or causal identification.
Can read the exact P1 output ZIP or its extracted directory.
"""
import argparse
import hashlib
import io
import json
import math
import pathlib
import zipfile
import pandas as pd
import numpy as np

REQUIRED=['action_event_panel.csv','action_support_matrix.csv','data_integrity_report.json',
          'pilot_action_evidence.csv','rps_measurement_contract.csv','tick_panel_train.csv']

class InputFiles:
    def __init__(self,path):
        self.path=pathlib.Path(path)
        if self.path.suffix=='.zip':
            self.zip=zipfile.ZipFile(self.path)
            names={p.split('/')[-1]:p for p in self.zip.namelist() if not p.endswith('/')}
            missing=[p for p in REQUIRED if p not in names]
            if missing: raise ValueError('P1 ZIP missing: '+', '.join(missing))
            self.paths=names
        elif self.path.is_dir():
            self.zip=None
            self.paths={p: str(next(self.path.rglob(p))) for p in REQUIRED
                        if list(self.path.rglob(p))}
            missing=[p for p in REQUIRED if p not in self.paths]
            if missing: raise ValueError('P1 directory missing: '+', '.join(missing))
        else: raise FileNotFoundError(path)
    def read(self,name):
        if self.zip:
            return self.zip.read(self.paths[name])
        return pathlib.Path(self.paths[name]).read_bytes()
    def csv(self,name):return pd.read_csv(io.BytesIO(self.read(name)),low_memory=False)


def median_finite(seq):
    vals=[float(v) for v in seq if math.isfinite(float(v))]
    return float(np.median(vals)) if vals else None


def compute(src,out):
    evidence=InputFiles(src)
    report=json.loads(evidence.read('data_integrity_report.json'))
    checks={'train_run_count_processed':11,'test_raw_opened':False,'validation_used':False,
            'model_fit_performed':False,'network_access_performed':False}
    for k,v in checks.items():
        if report.get(k)!=v:raise ValueError(f'Fail-closed P1 integrity {k}={report.get(k)!r}, expected={v!r}')
    tick=evidence.csv('tick_panel_train.csv')
    actions=evidence.csv('action_event_panel.csv')
    support=evidence.csv('action_support_matrix.csv')
    pilot=evidence.csv('pilot_action_evidence.csv')
    if tick['split'].dropna().nunique()!=1 or set(tick['split'].dropna())!={'train'}:
        raise ValueError('TRAIN-only contract violated by tick panel')
    if actions['split'].dropna().nunique()!=1 or set(actions['split'].dropna())!={'train'}:
        raise ValueError('TRAIN-only contract violated by action panel')
    if tick['run'].nunique()!=11 or actions['run'].nunique()!=11:
        raise ValueError('TRAIN runs missing in P1 panels')
    if not set(pilot['evidence_role'].astype(str).unique())<= {'pilot_development_not_holdout'}:
        raise ValueError('Unexpected pilot evidence role')
    out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True)
    # Within-run correlations; no pseudoreplication: aggregate at run level.
    lag_records=[]
    for (name,scenario),g in tick.groupby(['run','scenario'],sort=True):
        g=g.sort_values('tick').reset_index(drop=True)
        valid_rate=g['design_seconds'].eq(10)
        p95=pd.to_numeric(g['observed_sampled_server_p95_ms'],errors='coerce')
        client=pd.to_numeric(g['client_completed_p95_ms_10s'],errors='coerce')
        rate=pd.to_numeric(g['designed_expected_frontend_rps'],errors='coerce')
        ready=pd.to_numeric(g['frontend_ready'],errors='coerce')
        for lag in (0,1,2,3,6):
            # lag>=0: only PAST rate can explain CURRENT p95; never future.
            shifted=rate.shift(lag)
            shifted_valid=valid_rate & valid_rate.shift(lag,fill_value=False)
            if lag: shifted_valid &= (g['tick']-g['tick'].shift(lag)).eq(lag*10)
            for target,target_name in [(p95,'sampled_server_p95_10s'),(client,'client_completed_p95_10s')]:
                mask=shifted_valid&shifted.notna()&target.notna()&ready.notna()
                corr=(shifted[mask].rank(method='average').corr(target[mask].rank(method='average'),method='pearson') if mask.sum()>=30
                      and shifted[mask].nunique()>2 and target[mask].nunique()>2 else np.nan)
                lag_records.append(dict(run=name,scenario=scenario,lag_ticks=lag,lag_seconds=lag*10,
                                        target=target_name,samples=int(mask.sum()),
                                        spearman=float(corr) if pd.notna(corr) else np.nan))
    lag=pd.DataFrame(lag_records)
    lag.to_csv(out/'p2_lag_by_run.csv',index=False)
    lag_summary=lag.groupby(['scenario','target','lag_seconds'],as_index=False).agg(
        runs=('spearman','count'),run_median_spearman=('spearman','median'),
        run_min_spearman=('spearman','min'),run_max_spearman=('spearman','max'))
    lag_summary.to_csv(out/'p2_lag_summary.csv',index=False)
    # Scientific support is recorded as provenance, not as a causal confidence probability.
    ctl=('frontend','cartservice','currencyservice','productcatalogservice','recommendationservice')
    coverage=[]
    for service in ctl:
        a=actions[actions['service']==service]
        p=pilot[pilot['service']==service]
        coverage.append(dict(service=service,d1_train_focus_runs=int(a['run'].nunique()),
              d1_plus_one=int((a['delta_desired']==1).sum()),
              d1_minus_one=int((a['delta_desired']==-1).sum()),
              d1_minus_two=int((a['delta_desired']==-2).sum()),
              d1_joint=int(a['joint_action'].fillna(False).astype(bool).sum()),
              d2_plus_one=int((p['delta']==1).sum()),
              d2_minus_one=int((p['delta']==-1).sum()),
              d2_hold=int((p['delta']==0).sum()),
              independently_randomized_holdout=0,
              action_extrapolation_warning='D1 single focus only; unknown joint policy effects'))
    coverage=pd.DataFrame(coverage)
    coverage.to_csv(out/'p2_action_support_verified.csv',index=False)
    # Demand and tail diagnostic; full 10s windows and grouped by run only.
    t=tick[tick['design_seconds'].eq(10)].copy()
    t['rps_error']=(t['started_frontend_rps']-t['designed_expected_frontend_rps']).abs()
    t['rps_ratio']=t['started_frontend_rps']/t['designed_expected_frontend_rps'].replace(0,np.nan)
    t['frontend_load_per_ready']=t['designed_expected_frontend_rps']/t['frontend_ready'].clip(lower=1)
    runs=t.groupby(['run','scenario'],as_index=False).agg(
        full_ticks=('tick','size'),rps_abs_error_mean=('rps_error','mean'),
        planned_rps_mean=('designed_expected_frontend_rps','mean'),
        started_rps_mean=('started_frontend_rps','mean'),
        frontend_load_per_ready_q90=('frontend_load_per_ready',lambda x:x.quantile(.9)),
        observed_server_p95_median=('observed_sampled_server_p95_ms','median'),
        observed_server_p95_q90=('observed_sampled_server_p95_ms',lambda x:x.quantile(.9)),
        client_completed_p95_median=('client_completed_p95_ms_10s','median'))
    runs.to_csv(out/'p2_workload_by_run.csv',index=False)
    # Check observation availability for operational policy deployment (does NOT certify parity).
    readiness=float(tick['ready_asof_supported'].astype(bool).mean())
    summaries={
       'source_p1_sha256':hashlib.sha256(pathlib.Path(src).read_bytes()).hexdigest() if pathlib.Path(src).is_file() else None,
       'purpose':'TRAIN-only DESCRIPTIVE decision diagnostic, no model fitted',
       'train_runs':int(tick['run'].nunique()), 'train_ticks':int(len(tick)),
       'd1_train_action_records':int(len(actions)), 'd2_pilot_action_records':int(len(pilot)),
       'ready_asof_supported_fraction':readiness,
       'no_validation_test_read':True,'randomized_holdout_evidence_count':0,
       'trust_limitations':[
         'Run-level seed reuse: do not treat time windows as independent trials',
         'D1 has no single-replica downscaling (minus-one) or joint action exposure',
         'D2 is development-only and only two services under MMPP',
         'P95 labels are Jaeger server 10s and Locust client completed 10s; not interchangeable',
         'Capacity q99 observed is throughput support, not physical service capacity',
         'Designed-vs-started near-equality of mean does not establish 10s dynamic parity',
         'READY snapshot is interval censored; no measured traffic draining',
         'Spearman lags are descriptive and not independent causal discoveries',
         'No held-out TRAIN change is proof of ON/OFF validation or 17/17 gates',
       ],
       'recommended_p2_code_sequence':[
         'Freeze workload/service-span estimand and run-grouped TRAIN CV protocol',
         'Recompute pressure as observed load/READY with onset separate from throughput support; no invented mu',
         'Add explicit startup pending and unknown drain limitation; preserve queue conservation',
         'Test autoregressive ON/OFF phase features using TRAIN runs ONLY; compare against legacy fallback',
         'Check conditional and autonomous rollouts separately',
         'Only then consider constrained PPO simulation study and independent gate evidence'
       ]
    }
    (out/'p2_research_decision.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf-8')
    onoff=lag_summary[(lag_summary.scenario=='onoff')&(lag_summary.target=='sampled_server_p95_10s')]
    with (out/'P2_READ_ME_FIRST.md').open('w',encoding='utf-8') as f:
        f.write('# P2 — TRAIN-only diagnostics (NOT a gate PASS)\n\n')
        f.write(f'- TRAIN: {summaries["train_runs"]} runs / {summaries["train_ticks"]} ticks; D1 actions: {len(actions)}, D2 Pilot actions: {len(pilot)}.\n')
        f.write(f'- Snapshot availability: {readiness:.1%}; requires freshness/clock review before policy deployment.\n')
        f.write('- TEST/VALIDATION source files not read. No parameters were fitted.\n\n')
        f.write('## Lag diagnostics: ON/OFF server-p95\n\n')
        f.write('| Past RPS lag | Median Spearman (run-wise) | Independent runs |\n|---|---:|---:|\n')
        for r in onoff.itertuples():
            f.write(f'| {r.lag_seconds}s | {r.run_median_spearman:.3f} | {r.runs} |\n')
        f.write('\nSpearman associations are not causal and do not prove a new model improves SLO.\n\n')
        f.write('## Next implementation gate\n\n')
        f.write('Use TRAIN grouped cross-validation, estimate measurement alignment, then patch dynamics/latency. '
                'Preserve original validation thresholds and sealed TEST; compare the frozen candidate once.\n')
    print('WROTE:',out)
    print('TRAIN:',summaries['train_runs'],'runs;',summaries['train_ticks'],'ticks')
    print('D1:',len(actions),'actions; D2:',len(pilot),'events')
    print('ONOFF LAGS (descriptive):')
    print(onoff[['lag_seconds','run_median_spearman','runs']].to_string(index=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--p1',required=True,help='P1 ZIP or extracted P1 directory')
    p.add_argument('--out',required=True)
    args=p.parse_args();compute(args.p1,args.out)
