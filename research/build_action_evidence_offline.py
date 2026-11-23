#!/usr/bin/env python3
"""Offline D1/D2 evidence inventory for Kubernetes autoscaling thesis.

NO network, K3s mutation, model fitting, or access to sealed TEST raw files.
Default D1 scope: TRAIN only; optional D2 is development-only Pilot evidence.

Inputs: campaign_order.json and directories <cell_id>/ containing
capacity_events.jsonl, designed_rate.csv, node_metrics.csv,
service_metrics.csv; sessions.csv and client_requests.csv if available.

Outputs: action_event_panel.csv, rps_measurement_contract.csv,
action_support_matrix.csv, tick_panel_train.csv, data_integrity_report.json,
optional pilot_action_evidence.csv.

All pre/post comparisons are descriptive, NOT randomized causal effects.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from pathlib import Path
import json
import math
import hashlib
import zipfile
import numpy as np
import pandas as pd

CONTROLLED = ('frontend', 'cartservice', 'currencyservice', 'productcatalogservice', 'recommendationservice')
SCENARIOS = ('mmpp','nhpp','onoff','pareto')
SCHEMA_VERSION = 'offline_evidence_v1_20261113'
TICK_SEC = 10


def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1<<20),b''):
            h.update(chunk)
    return h.hexdigest()


def rows_jsonl(p):
    with p.open(encoding='utf8') as f:
        for line in f:
            if line.strip(): yield json.loads(line)


def read_csv_if(p, must=()):
    if not p.is_file(): return None
    d=pd.read_csv(p,low_memory=False)
    missing=set(must)-set(d.columns)
    if missing:raise ValueError(f'{p}: missing columns {sorted(missing)}')
    return d


def bucket(t):
    return np.floor(np.asarray(t,dtype=float)/TICK_SEC).astype(np.int64)*TICK_SEC


def numbers(x):
    return pd.to_numeric(x, errors='coerce')


def get_profile(run_dir, order_row):
    event_path=run_dir/'capacity_events.jsonl'
    if not event_path.is_file(): raise ValueError(f'Missing {event_path}')
    journal=list(rows_jsonl(event_path))
    starts=[e for e in journal if e.get('kind')=='start']
    if len(starts)!=1:raise ValueError(f'{run_dir}: expected one start in journal')
    jstart=starts[0]
    p=jstart['profile']
    for key in ('cell_id','scenario','split','seed'):
        if str(p.get(key))!=str(order_row.get(key)):
            raise ValueError(f'{run_dir}: journal vs campaign_order mismatch: {key}')
    if p.get('split')!='train':raise ValueError('TRAIN-only script refused non-TRAIN profile')
    if 'failure' in [x.get('kind') for x in journal]:
        raise ValueError(f'{run_dir}: failure in journal')
    actions=[e for e in journal if e.get('kind')=='action_start']
    commands=[e for e in journal if e.get('kind')=='command']
    snaps=[e for e in journal if e.get('kind')=='snapshot']
    if not snaps:raise ValueError(f'{run_dir}: no READY snapshots')
    return p,journal,actions,commands,snaps,float(jstart['origin'])


def by_tick_counts(df, time_col, field_name):
    if df is None:return None
    vals=numbers(df[time_col]); vals=vals[np.isfinite(vals)]
    if len(vals)==0:return pd.DataFrame(columns=['tick',field_name])
    counts=pd.Series(bucket(vals),name='tick').value_counts().rename(field_name)
    return counts.rename_axis('tick').reset_index()


def rate_panel(run_dir, profile, origin):
    design=read_csv_if(run_dir/'designed_rate.csv',('t','expected_rps'))
    if design is None:raise ValueError('Missing designed_rate.csv')
    design=design.copy()
    design['tick']=bucket(origin+numbers(design.t))
    design['designed_expected_frontend_rps']=numbers(design.expected_rps)
    # This is time-average INTENSITY, not a count of actually started requests.
    if 'state' in design:
        design['on_sources']=numbers(design.state.astype(str).str.extract(r'on=(\d+)',expand=False))
    else: design['on_sources']=np.nan
    g=(design.groupby('tick',as_index=False).agg(
      designed_expected_frontend_rps=('designed_expected_frontend_rps','mean'),
      on_sources_mean=('on_sources','mean'),
      design_seconds=('t','count')))
    req=read_csv_if(run_dir/'client_requests.csv',('t_start','t_end'))
    sessions=read_csv_if(run_dir/'sessions.csv',('scheduled_ts','actual_start_ts'))
    files_present={name:(run_dir/name).is_file() for name in
      ('client_requests.csv','sessions.csv','service_metrics.csv','node_metrics.csv','designed_rate.csv')}
    if req is not None:
        for key,col in (('started_frontend_requests','t_start'),('completed_frontend_requests','t_end')):
            c=by_tick_counts(req,col,key)
            g=g.merge(c,on='tick',how='left')
            g[key]=g[key].fillna(0).astype(int)
            g[key.replace('requests','rps')]=g[key]/TICK_SEC
        # Client p95 here uses completion cohorts (not request-start cohorts),
        # and is strictly separate from the Jaeger-sampled SERVER p95.
        if 'latency_ms' in req:
            q=req.copy()
            q['t_end']=numbers(q.t_end);q['latency_ms']=numbers(q.latency_ms)
            q=q[np.isfinite(q.t_end)&np.isfinite(q.latency_ms)]
            q['tick']=bucket(q.t_end)
            q=q.groupby('tick',as_index=False).agg(client_completed_p95_ms_10s=('latency_ms',lambda s:float(s.quantile(.95))))
            g=g.merge(q,on='tick',how='left')
        else:g['client_completed_p95_ms_10s']=np.nan
        # HTTP response failure is not equivalent to a transport exception.
        if 'status' in req:
            status=numbers(req.status)
            err=req.loc[status>=400, ['t_start']].copy()
            ec=by_tick_counts(err,'t_start','client_http_error_started_count')
            g=g.merge(ec,on='tick',how='left')
            g['client_http_error_started_count']=g.client_http_error_started_count.fillna(0).astype(int)
        else:g['client_http_error_started_count']=np.nan
    else:
        for key in ('started_frontend_requests','completed_frontend_requests',
                    'started_frontend_rps','completed_frontend_rps',
                    'client_completed_p95_ms_10s','client_http_error_started_count'):
            g[key]=np.nan
    if sessions is not None:
        c=by_tick_counts(sessions,'actual_start_ts','started_sessions')
        g=g.merge(c,on='tick',how='left')
        g['started_sessions']=g.started_sessions.fillna(0).astype(int)
    else:g['started_sessions']=np.nan
    svc=read_csv_if(run_dir/'service_metrics.csv',('timestamp','service','request_count','latency_p95_ms'))
    if svc is not None:
        f=svc[svc.service=='frontend'].copy()
        f['tick']=numbers(f.timestamp).astype('int64')
        f['jaeger_sampled_frontend_spans_10s']=numbers(f.request_count)
        f['observed_sampled_server_p95_ms']=numbers(f.latency_p95_ms)
        f=f.groupby('tick',as_index=False).agg(
          jaeger_sampled_frontend_spans_10s=('jaeger_sampled_frontend_spans_10s','sum'),
          observed_sampled_server_p95_ms=('observed_sampled_server_p95_ms','mean'))
        g=g.merge(f,on='tick',how='left')
        # NaN when not sampled != zero requests; HT is estimator, NOT ground truth.
        g['jaeger_ht_frontend_rps_estimate']=g['jaeger_sampled_frontend_spans_10s']/(TICK_SEC*0.10)
    else:
        for key in ('jaeger_sampled_frontend_spans_10s','observed_sampled_server_p95_ms',
                    'jaeger_ht_frontend_rps_estimate'):g[key]=np.nan
    nodes=read_csv_if(run_dir/'node_metrics.csv',('timestamp','service','cpu_cores','replicas'))
    if nodes is not None:
        ff=nodes[nodes.service=='frontend'].copy()
        ff['tick']=numbers(ff.timestamp).astype('int64')
        ff['frontend_cpu_cores']=numbers(ff.cpu_cores)
        ff['frontend_reported_replicas']=numbers(ff.replicas)
        ff=ff.groupby('tick',as_index=False)[['frontend_cpu_cores','frontend_reported_replicas']].mean()
        g=g.merge(ff,on='tick',how='left')
    else:g['frontend_cpu_cores']=g['frontend_reported_replicas']=np.nan
    for key in ('run','scenario','split','source'):
        g[key]={'run':profile['cell_id'],'scenario':profile['scenario'],
                'split':'train','source':'D1'}[key]
    g['p95_observation']='Jaeger sampled server p95, 10-sec buckets (missing means not observed)'
    g['designed_vs_actual']='Designed intensity differs from client starts/completions, especially sessions and bursts'
    return g,files_present


def ready_panel(snapshots, tick_frame, services=CONTROLLED):
    # Asof only: a snapshot after a bucket must NEVER be treated as known earlier.
    rows=[]
    for s in snapshots:
        state=s['state'];r={'epoch':float(s['epoch'])}
        for svc in services:
            if svc not in state:raise ValueError(f'Missing {svc} in a capacity snapshot')
            for col in ('desired','ready','available','pending'):
                r[f'{svc}_{col}']=state[svc].get(col,np.nan)
        rows.append(r)
    snap=pd.DataFrame(rows).sort_values('epoch')
    if snap.epoch.duplicated().any():raise ValueError('Duplicate capacity snapshots')
    p=tick_frame.copy()
    p['tick_epoch']=p.tick.astype(float)
    p=pd.merge_asof(p.sort_values('tick_epoch'),snap,left_on='tick_epoch',
                    right_on='epoch',direction='backward')
    p['snapshot_age_sec']=p.tick_epoch-p.epoch
    p['ready_asof_supported']=p.snapshot_age_sec.between(0,20,inclusive='both')
    for svc in services:
        for col in ('desired','ready','available','pending'):
            k=f'{svc}_{col}'
            p.loc[~p.ready_asof_supported,k]=np.nan
    return p.drop(columns=['tick_epoch'])


def event_panel(profile,actions,commands,snaps,ticks):
    cby=defaultdict(list)
    for c in commands:cby[int(c['index'])].append(c)
    out=[]
    action_starts=sorted([float(e['epoch']) for e in actions])
    end_epoch=float(profile.get('duration_sec',2100))+float(ticks.tick.min())
    for e in actions:
        when=float(e['epoch']);index=int(e['index'])
        changed=[svc for svc in CONTROLLED if
                int(e['before'][svc]['desired'])!=int(e['target'][svc])]
        if not changed:continue
        next_action=min([x for x in action_starts if x>when],default=end_epoch)
        for svc in changed:
            cmds=[c for c in cby[index] if c['service']==svc]
            if len(cmds)!=1:raise ValueError(f'Missing/duplicated command for {index}/{svc}')
            c=cmds[0];target=int(e['target'][svc]);prev=int(e['before'][svc]['ready'])
            ce=float(c['epoch'])
            # The first observed attainment of desired==ready==available (interval-censored).
            after=[s for s in snaps if ce<=float(s['epoch'])<next_action]
            eligible=[s for s in after if all(int(s['state'][svc].get(k,-999))==target
                        for k in ('desired','ready','available'))]
            first=eligible[0] if eligible else None
            if first:
                first_ix=snaps.index(first)
                before_snap=next((snaps[j] for j in range(first_ix-1,-1,-1)
                                  if float(snaps[j]['epoch'])<float(first['epoch'])),None)
                lower=max(0.,float(before_snap['epoch'])-ce) if before_snap else 0.
                upper=float(first['epoch'])-ce
            else:lower=upper=np.nan
            # No look-ahead at action timestamp; post window begins at action+60s
            # and after *observed* READY + 30s, if available; only descriptive.
            pre=ticks[(ticks.tick>=ce-150)&(ticks.tick<ce-30)]
            post_start=max(ce+60,(float(first['epoch'])+30) if first else float('inf'))
            post=ticks[(ticks.tick>=post_start)&(ticks.tick<min(ce+300,next_action-20))]
            def avg(f,key):return float(numbers(f[key]).mean()) if len(f) and key in f and numbers(f[key]).notna().any() else np.nan
            status=('observed_ready_interval_censored' if first else 'no_observed_attainment_before_next_action')
            delta=target-int(e['before'][svc]['desired'])
            row={
                'source':'D1','evidence_role':'TRAIN_OBSERVED_TRANSITION_NOT_RANDOMIZED_CAUSAL_EFFECT',
                'run':profile['cell_id'],'split':'train','scenario':profile['scenario'],
                'seed':profile['seed'],'load_multiplier':profile['load_multiplier'],
                'focus_service':profile.get('focus_service'),'transition_design':profile.get('transition_design'),
                'action_index':index,'action_epoch':when,'command_epoch':ce,
                'planned_action_at_sec':e.get('planned_sec'),'service':svc,
                'from_ready':prev,'from_desired':int(e['before'][svc]['desired']),
                'target_desired':target,'delta_desired':target-int(e['before'][svc]['desired']),
                'action_direction':'scale_up' if delta>0 else 'scale_down' if delta<0 else 'same_ready',
                'joint_action':len(changed)>1,'changed_service_count':len(changed),
                'changed_services':';'.join(changed),'command_count_same_action':len(cby[index]),
                'first_observed_ready_epoch':float(first['epoch']) if first else np.nan,
                'ready_delay_interval_lower_sec':lower,'ready_delay_interval_upper_sec':upper,
                'readiness_status':status,'readiness_interval_censored':True,
                'pre_10s_windows':len(pre),'post_10s_windows':len(post),
                'pre_designed_rps':avg(pre,'designed_expected_frontend_rps'),
                'post_designed_rps':avg(post,'designed_expected_frontend_rps'),
                'pre_client_started_rps':avg(pre,'started_frontend_rps'),
                'post_client_started_rps':avg(post,'started_frontend_rps'),
                'pre_client_completed_rps':avg(pre,'completed_frontend_rps'),
                'post_client_completed_rps':avg(post,'completed_frontend_rps'),
                'pre_client_completed_p95_ms_10s':avg(pre,'client_completed_p95_ms_10s'),
                'post_client_completed_p95_ms_10s':avg(post,'client_completed_p95_ms_10s'),
                'pre_frontend_cpu_cores':avg(pre,'frontend_cpu_cores'),
                'post_frontend_cpu_cores':avg(post,'frontend_cpu_cores'),
                'pre_sampled_server_p95_ms':avg(pre,'observed_sampled_server_p95_ms'),
                'post_sampled_server_p95_ms':avg(post,'observed_sampled_server_p95_ms'),
                'pre_sampled_p95_windows':int(numbers(pre['observed_sampled_server_p95_ms']).notna().sum()),
                'post_sampled_p95_windows':int(numbers(post['observed_sampled_server_p95_ms']).notna().sum()),
                'clock_error_bound_sec':np.nan,
                'causal_effect_identified':False,
                'note':'descriptive before/after, confounded by changing offered load and time; does not identify do(scale)',
            }
            out.append(row)
    return out


def load_pilot_evidence(archive):
    if not archive:return pd.DataFrame()
    if not archive.is_file():raise ValueError(f'Pilot evidence archive not found: {archive}')
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            matches=[name for name in z.namelist() if name.endswith('/pilot_empirical_evidence/action_events.csv')]
            if len(matches)!=1:raise ValueError('Pilot ZIP needs exactly one existing derived pilot action_events.csv')
            with z.open(matches[0]) as f:df=pd.read_csv(f)
    else:df=pd.read_csv(archive)
    required={'run_id','service','action_kind','from_ready','target_ready','action_epoch'}
    if not required.issubset(df.columns):raise ValueError(f'Pilot evidence missing {sorted(required-set(df.columns))}')
    df=df.copy()
    df['source']='D2'
    df['scenario']='mmpp' # Pilot protocol; label only for derived results (not a new randomization).
    df['split']='pilot_development'
    df['causal_effect_identified']=False
    df['independent_holdout']=False
    return df


def support_matrix(events,pilot):
    a=pd.DataFrame(events)
    rows=[]
    for svc in CONTROLLED:
        for sc in SCENARIOS:
            for kind in ('scale_up','scale_down','hold'):
                x=a[(a.service==svc)&(a.scenario==sc)&(a.action_direction==kind)] if len(a) else a
                y=(pilot[(pilot.service==svc)&(pilot.scenario==sc)&
                    (pilot.action_kind==({'scale_up':'scale_up','scale_down':'scale_down','hold':'no_op'}[kind]))]
                    if len(pilot) else pilot)
                rows.append({
                    'service':svc,'scenario':sc,'action':kind,
                    'd1_train_commands':len(x),
                    'd1_train_runs_with_command':x.run.nunique() if len(x) else 0,
                    'd1_observed_ready_attainments':int(x.readiness_status.eq('observed_ready_interval_censored').sum()) if len(x) else 0,
                    'd1_joint_actions':int(x.joint_action.sum()) if len(x) else 0,
                    'd1_pre_post_p95_pairs':int((x.pre_sampled_p95_windows.gt(0)&x.post_sampled_p95_windows.gt(0)).sum()) if len(x) else 0,
                    'd2_pilot_action_events':len(y),
                    'd2_pilot_runs':y.run_id.nunique() if len(y) else 0,
                    'independent_randomized_holdout_count':0,
                    'evidence_label':'DESCRIPTIVE_NOT_CAUSAL',
                    'not_observed_does_not_mean_no_effect':True,
                })
    return pd.DataFrame(rows)


def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--campaign-root',type=Path,required=True,help='Root containing <cell_id>/ raw D1 directories')
    ap.add_argument('--order',type=Path,required=True,help='Frozen campaign_order.json')
    ap.add_argument('--pilot-evidence',type=Path,help='Optional: results (8).zip or action_events.csv, D2 development only')
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--allow-partial',action='store_true',
                    help='Development smoke only: export subset if fewer than 11 TRAIN folders found')
    args=ap.parse_args()
    manifest=json.loads(args.order.read_text(encoding='utf8'))
    if manifest.get('protocol_version')!='collection_v6_2':
        raise ValueError('Expected frozen collection_v6_2; do not mix historical protocol')
    all_runs=manifest['executions']
    ids=[str(r['cell_id']) for r in all_runs]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate cell ID in campaign_order')
    train={str(r['cell_id']):r for r in all_runs if r['split']=='train' and r.get('role')=='study'}
    sealed={str(r['cell_id']) for r in all_runs if r.get('split')=='test'}
    if set(train)&sealed:raise ValueError('Manifest TRAIN/TEST overlap')
    if len(train)!=11:raise ValueError(f'Expected 11 TRAIN runs in campaign, got {len(train)}')
    # Discover only filenames and directory names; NEVER open TEST journal or telemetry.
    roots={}
    for journal in args.campaign_root.rglob('capacity_events.jsonl'):
        cid=journal.parent.name
        if cid not in train:continue
        if cid in roots:raise ValueError(f'Duplicate TRAIN folder {cid}')
        roots[cid]=journal.parent
    if not roots:raise RuntimeError('No D1 TRAIN folders found. Check --campaign-root and folder layout')
    panel=[];tick_tables=[];reports=[]
    for cid,row in sorted(train.items()):
        if cid not in roots:
            reports.append({'run':cid,'status':'MISSING_TRAIN_RAW_FOLDER','split':'train'})
            continue
        folder=roots[cid]
        try:
            p,journal,actions,commands,snaps,origin=get_profile(folder,row)
            if p['cell_id']!=cid:raise ValueError('Profile cell_id differs from folder')
            ticks,files=rate_panel(folder,p,origin)
            ticks=ready_panel(snaps,ticks)
            tick_tables.append(ticks)
            ev=event_panel(p,actions,commands,snaps,ticks)
            panel.extend(ev)
            reports.append({'run':cid,'status':'OK','split':'train', 'scenario':p['scenario'],
                            'action_starts':len(actions),'scaled_services':len(ev),
                            'snapshots':len(snaps),'tick_rows':len(ticks),
                            'file_coverage':files,'journal_sha256':sha256(folder/'capacity_events.jsonl'),
                            'driver_present':(folder/'driver_report.json').is_file()})
        except Exception as exc:
            reports.append({'run':cid,'status':'ERROR','split':'train','error':str(exc)})
    if not tick_tables:
        raise RuntimeError('No valid TRAIN runs could be processed; inspect path and schema')
    pilot=load_pilot_evidence(args.pilot_evidence)
    ticks=pd.concat(tick_tables,ignore_index=True)
    events=pd.DataFrame(panel)
    support=support_matrix(events,pilot)
    args.out.mkdir(parents=True,exist_ok=True)
    events.to_csv(args.out/'action_event_panel.csv',index=False)
    tick_cols=[c for c in ['source','run','scenario','split','tick','designed_expected_frontend_rps',
       'started_frontend_rps','completed_frontend_rps','client_http_error_started_count',
       'client_completed_p95_ms_10s','started_sessions',
       'jaeger_sampled_frontend_spans_10s','jaeger_ht_frontend_rps_estimate',
       'on_sources_mean','design_seconds'] if c in ticks.columns]
    ticks[tick_cols].to_csv(args.out/'rps_measurement_contract.csv',index=False)
    ticks.to_csv(args.out/'tick_panel_train.csv',index=False)
    support.to_csv(args.out/'action_support_matrix.csv',index=False)
    if len(pilot):pilot.to_csv(args.out/'pilot_action_evidence.csv',index=False)
    report={
      'schema_version':SCHEMA_VERSION,'campaign_protocol':'collection_v6_2',
      'campaign_order_sha256':sha256(args.order),
      'train_run_count_manifest':len(train),
      'train_run_count_processed':len(tick_tables),
      'test_run_count_sealed_without_access':len(sealed),
      'validation_used':False,'control_used':False,'test_raw_opened':False,
      'model_fit_performed':False,'network_access_performed':False,
      'd1_action_service_rows':len(events),'d2_pilot_actions':len(pilot),
      'd1_actions_descriptive_not_randomized_causal':True,
      'observed_p95':'Jaeger head-sampled server p95 10s, NOT Locust client p95 30s',
      'rps_semantics':'planned intensity vs client actual starts/completions vs sampled-HT observed; no blending',
      'time_alignment':'Unix seconds floored to global 10-second grid; READY snapshots asof(t) backward, age<=20s',
      'pre_post_windows':'[-150,-30)sec and [max(action+60,first_READY+30),min(action+300,next_action-20))',
      'known_limitations':[
         'Scaling command observations are not randomized or paired causal identification.',
         'Missing Jaeger spans are NaN, not zero service latency.',
         'Designed session mean request rate can differ from actual starts due to in-session closed loops.',
         'READY time is interval censored by Kubernetes polling.',
         'Pilot D2 only development, never automatic independent holdout.'
      ],'runs':reports,
    }
    (args.out/'data_integrity_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print('WROTE:',args.out.resolve())
    print('D1 TRAIN:',len(tick_tables),'/',len(train),'runs; action service rows',len(events),
          '; D2 pilot action rows',len(pilot))
    print('TEST:',len(sealed),'sealed runs NOT OPENED; VALIDATION not read')
    errors=[r for r in reports if r['status']!='OK']
    if errors:
        print('WARNING: missing/problem TRAIN runs:',len(errors),'see data_integrity_report.json')
    print('Decision: descriptive evidence only; do not claim scientific gate PASS from these CSVs')
    if errors and not args.allow_partial:
        raise SystemExit('INCOMPLETE TRAIN evidence; provide all 11 TRAIN folders or use --allow-partial ONLY for local smoke')

if __name__=='__main__':main()
