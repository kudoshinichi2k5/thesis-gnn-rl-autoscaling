#!/usr/bin/env python3
"""M7.3-B3: TRAIN/VALID-only, read-only diagnostic of D1 time semantics,
workflow observation and post-action READY/available discrepancies.

Never modifies simulator/data, fits a clock correction, or authorizes 105D.
Run from WSL repo root after M7.3-A3/B1/B2:
 python3 M73_B3_TIMING_READY_TRIAGE.py \
   --repo . --evidence artifacts/handoffs/m7-3/M73_FULL2100_EVIDENCE.zip \
   --probe artifacts/m73_b2_root_cause_probe.json \
   --out artifacts/m73_b3_timing_ready_report.json
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
import io
import json
import math
from pathlib import Path
from statistics import mean, median
from zipfile import ZipFile

RUNS = {
    'train': ('dataset/digital-twin-calibration-v2-official-v6-2-rsync/294e916740b8975d3498','train'),
    'valid': ('artifacts/handoffs/gatgru-ppo105d/D1_VALID_2d98c92cf406e07a4533_EVIDENCE/2d98c92cf406e07a4533','validation'),
}

def scalar(s):
    if s in (None, ''): return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError): return None

def pearson(a, b):
    if len(a)<8: return None
    ma,mb=mean(a),mean(b)
    dx=sum((x-ma)**2 for x in a)
    dy=sum((y-mb)**2 for y in b)
    if dx<=0 or dy<=0: return None
    return sum((x-ma)*(y-mb) for x,y in zip(a,b))/(dx*dy)**0.5

def edge_stats(rows, shift_s=0, group_s=10):
    """Sim shift only for hypothesis testing; never mutate input or model data.

    A simulated bin originally starting t is indexed at t+shift_s.
    All summary windows must have complete paired 10s data.
    """
    byedge = defaultdict(lambda:{'r':{},'s':{}})
    for r in rows:
        k=f"{r['source']}->{r['target']}"
        t=int(float(r['start_sec']))
        v=scalar(r.get('real_Jaeger_sampled_call_count'))
        w=scalar(r.get('declared_stage_starts_DIAGNOSTIC_NOT_JAEGER'))
        if v is not None: byedge[k]['r'][t]=v
        if w is not None: byedge[k]['s'][t+shift_s]=w
    result={}
    n=group_s//10
    for edge,p in sorted(byedge.items()):
        tr,ts=p['r'],p['s'];obs=[];sim=[]
        for start in range(0,2100,group_s):
            grid=[start+10*i for i in range(n)]
            if all(t in tr and t in ts for t in grid):
                obs.append(sum(tr[t] for t in grid))
                sim.append(sum(ts[t] for t in grid))
        corr=pearson(sim,obs)
        result[edge]={'paired_windows':len(obs),'correlation':corr}
    good=[v['correlation'] for v in result.values() if v['correlation'] is not None]
    return {'median_within_edge_correlation':median(good) if good else None,
            'n_correlated_edges':len(good),'by_edge':result}

def read_csv_zip(z, path):
    return list(csv.DictReader(io.StringIO(z.read(path).decode('utf-8-sig'))))

def raw_run_inventory(path, expected_split):
    """Read metadata and schemas only; never access TEST or copy raw client payloads."""
    if not path.is_dir(): return {'available':False}
    mp=path/'meta.json'
    if not mp.is_file():return {'available':False, 'reason':'meta.json missing'}
    meta=json.loads(mp.read_text(encoding='utf-8-sig'))
    split=meta.get('profiling',{}).get('split')
    if split!=expected_split:raise PermissionError(f'Refuse non-{expected_split} run: {path} split={split}')
    actions=[]
    prev=meta.get('profiling',{}).get('replicas',{})
    for e in meta.get('replica_schedule',[]):
        now=e.get('replicas',{})
        changes={s:{'from':prev.get(s),'to':v} for s,v in now.items() if prev.get(s)!=v}
        actions.append({'at_sec':e['at_sec'],'changed_services':changes})
        prev=now
    schemas={}
    for filename in ('arrival_trace.csv','client_requests.csv','node_metrics.csv',
                     'service_metrics.csv','edge_metrics.csv'):
        f=path/filename
        if f.is_file():
            with f.open(newline='',encoding='utf-8-sig') as fp:
                rdr=csv.DictReader(fp)
                headers=rdr.fieldnames or []
                first=next(rdr,None)
            schemas[filename]={'present':True,'columns':headers,
                'first_timestamp_field_values':{k:first[k] for k in ('timestamp','t','start_time','start','time')
                     if first and k in first}}
        else: schemas[filename]={'present':False}
    return {'available':True,'run_id':meta.get('run_id'),'split':split,
            'actions':actions,'file_schemas':schemas}

def analyze(evidence, probe, repo):
    report={'schema':'m73_b3_time_workflow_ready_triage_v1',
       'training_authorized':False,'analysis_type':'READ_ONLY_DIAGNOSTIC',
       'limitations':[
          'One Pareto TRAIN and VALID execution; no new causal intervention data',
          'Lag scanning is descriptive and not a clock calibration or an allowed feature transformation',
          'Real K3s replicas are available replicas, not necessarily Pod Ready count',
          'Source-guided simulated stages are not sampled Jaeger spans',
          'Client operation logs, if present, are diagnostic only, never exogenous RL inputs',
       ],'splits':{}}
    with ZipFile(evidence) as z:
        root=json.loads(z.read('m73_b_train_valid_report.json'))
        if root.get('ppo_105d_training_authorized') is not False:
            raise ValueError('Expected unchanged 105D NO-GO')
        for key,(rel,split) in RUNS.items():
            raw=json.loads(z.read(f'{key}/replay_report.json'))
            if raw.get('split')!=split: raise PermissionError(f'Refuse split: {key}')
            if raw.get('run_id')!=probe[key]['run_id']:raise ValueError('Run identity drift')
            edges=read_csv_zip(z,f'{key}/real_edge_telemetry_separate_domain.csv')
            nodes=read_csv_zip(z,f'{key}/observation_windows.csv')
            normal=edge_stats(edges,0,10)
            shifted=edge_stats(edges,-20,10)
            smooth30=edge_stats(edges,0,30)
            smooth60=edge_stats(edges,0,60)
            byedge=[]
            for edge,a in normal['by_edge'].items():
                b=shifted['by_edge'].get(edge,{})
                x,y=a['correlation'],b.get('correlation')
                byedge.append({'edge':edge,'corr_lag_0':x,'corr_shift_minus20':y,
                    'delta':y-x if x is not None and y is not None else None,
                    'n_lag0':a['paired_windows'],'n_shifted':b.get('paired_windows',0)})
            lag_delta=[x for x in byedge if x['delta'] is not None]
            node_idx={(r['service'],int(float(r['start_sec']))):r for r in nodes}
            mismatch=[]
            for item in probe[key]['ready_mismatches']:
                name=item['service'];t=item['start_sec'];r=node_idx.get((name,t))
                if r is None: continue
                sim_end=scalar(r.get('end_sec'))
                raw_epoch=scalar(r.get('real_timestamp'))
                sample_offset=scalar(r.get('real_timestamp_offset_sec'))
                actions=[a for a in raw.get('action_times_within_replay',[]) if a<=sim_end]
                latest=max(actions) if actions else None
                mismatch.append({**item,'simulated_bin_end_seconds':sim_end,
                     'real_sample_offset_from_sim_bin_end_seconds':sample_offset,
                     'real_sample_seconds_since_meta_start': (raw_epoch - probe[key]['raw_clocks']['meta_start_epoch'])
                         if raw_epoch is not None and probe[key]['raw_clocks']['available'] else None,
                     'seconds_after_latest_recorded_action_at_sim_end':sim_end-latest if latest is not None else None})
            report['splits'][key]={
               'run_id':raw['run_id'],'scenario':raw.get('source_scenario'),
               'n_ready_mismatches':len(mismatch),
               'mismatch_by_service':dict(Counter(x['service'] for x in mismatch)),
               'ready_mismatch_timing':mismatch,
               'raw_source_clocks':probe[key].get('raw_clocks'),
               'raw_run_inventory':raw_run_inventory(repo/rel,split),
               'edge_count_correlation_by_bin':{
                   '10s_nominal':{k:v for k,v in normal.items() if k!='by_edge'},
                   '10s_shift_minus20_diagnostic_only':{k:v for k,v in shifted.items() if k!='by_edge'},
                   '30s_nominal':{k:v for k,v in smooth30.items() if k!='by_edge'},
                   '60s_nominal':{k:v for k,v in smooth60.items() if k!='by_edge'},
                   'num_edges_where_shift_improves':sum(x['delta']>0 for x in lag_delta),
                   'num_edges_compared':len(lag_delta),
                   'per_edge':byedge,
               },
            }
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo',type=Path,default=Path('.'))
    ap.add_argument('--evidence',type=Path,required=True)
    ap.add_argument('--probe',type=Path,required=True)
    ap.add_argument('--out',type=Path,default=Path('artifacts/m73_b3_timing_ready_report.json'))
    a=ap.parse_args()
    probe=json.loads(a.probe.read_text(encoding='utf-8'))
    result=analyze(a.evidence,probe,a.repo)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    for key,item in result['splits'].items():
        corr=item['edge_count_correlation_by_bin']
        print(key.upper(), 'READY mismatch=',item['n_ready_mismatches'],
              'raw_run_found=',item['raw_run_inventory']['available'])
        print(' nominal 10s=',round(corr['10s_nominal']['median_within_edge_correlation'],3),
              'smoothed 30s=',round(corr['30s_nominal']['median_within_edge_correlation'],3),
              'smoothed 60s=',round(corr['60s_nominal']['median_within_edge_correlation'],3))
        print(' shift -20 improves edges:',corr['num_edges_where_shift_improves'],'/',corr['num_edges_compared'])
    print('WROTE:',a.out)
    print('PPO_105D_TRAINING_AUTHORIZED: False')
if __name__=='__main__':main()
