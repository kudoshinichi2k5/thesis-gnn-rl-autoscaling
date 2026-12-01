#!/usr/bin/env python3
"""E44 bounded offline operation-start SLO/action-response audit.

Reads only committed D2/D3/continuous-pilot-v5 artifacts. It does not fit,
collect, train, load a checkpoint, or access a cluster.
"""
from __future__ import annotations
import csv, hashlib, json, math, zipfile, tempfile, shutil
from pathlib import Path
from collections import defaultdict

SLO=500.0
ROOT=Path(__file__).resolve().parents[2]

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def rows(path):
    with open(path,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def metric(rs):
    starts=len(rs); complete=[]; errors=0; unresolved=0
    for r in rs:
        try: lat=float(r.get('latency_ms',''))
        except: lat=None
        cens=bool(r.get('censored_at'))
        try: end=float(r.get('t_end','')); start=float(r.get('t_start',''))
        except: end=start=math.nan
        if cens or not math.isfinite(end) or not math.isfinite(start): unresolved+=1; continue
        complete.append(lat)
        try: status=int(float(r.get('status') or 0))
        except: status=0
        if status>=400 or r.get('error'): errors+=1
    violations=sum(x>SLO for x in complete if x is not None)
    return {'operation_starts':starts,'completed_resolved':len(complete),'slo_violations_500ms':violations,
            'slo_violation_fraction_resolved':violations/len(complete) if complete else None,
            'errors':errors,'unresolved_operations':unresolved,
            'p95_ms':sorted(complete)[int(.95*(len(complete)-1))] if complete else None}

def window(rs,lo,hi):
    out=[]
    for r in rs:
        try:t=float(r['t_start'])
        except:continue
        if lo<=t<hi:out.append(r)
    return out

def cpu_cost(path,lo=None,hi=None,service='frontend'):
    if not path or not Path(path).exists(): return {'cpu_core_seconds':None,'replica_seconds':None,'samples':0}
    x=[]
    for r in rows(Path(path)):
        if r.get('service')!=service:continue
        try:t=float(r['timestamp']); cpu=float(r['cpu_cores']); rep=float(r.get('replicas') or r.get('replicas_desired') or 'nan')
        except:continue
        if lo is None or (lo<=t<hi):x.append((t,cpu,rep))
    if len(x)<2:return {'cpu_core_seconds':None,'replica_seconds':None,'samples':len(x)}
    x.sort(); c=r=0.0
    for (t,a,p),(u,_,_) in zip(x,x[1:]):
        dt=max(0,min(u,hi if hi is not None else u)-max(t,lo if lo is not None else t))
        c+=a*dt;r+=p*dt
    return {'cpu_core_seconds':c,'replica_seconds':r,'samples':len(x)}

def add_phase(out,source,arm,phase,rs,lo,hi,cost):
    m=metric(window(rs,lo,hi))
    m.update({'source':source,'arm':arm,'phase':phase,'window_start':lo,'window_end':hi,**cost})
    out.append(m)

def continuous(out,work):
    z=zipfile.ZipFile(ROOT/'dataset/continuous-intervention-v1/frontend-pilot-20261120-r3.zip')
    analysis=json.loads((ROOT/'dataset/continuous-intervention-v1/frontend-pilot-20261120-r3-analysis.json').read_text())
    manifest=json.loads(z.read('frontend-pilot-20261120-r3/execution_manifest.json'))
    for a in manifest['arms']:
        arm=a['arm']; prefix='frontend-pilot-20261120-r3/'+a['journal'].replace('.execution.jsonl','')
        base=prefix+'/'
        def read(name):
            p=work/(arm+name);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(base+name));return p
        req=rows(read('client_requests.csv')); node=read('node_metrics.csv')
        info=analysis['execution_validation']['arms'][arm]; accepted=float(info['action_accepted_epoch_controller']); ready=info.get('first_observed_target_ready_epoch_controller'); ready=float(ready) if ready else None
        origin=min(float(r['t_start']) for r in req if r.get('t_start'))
        add_phase(out,'continuous_v5',arm,'full',req,origin,origin+420,cpu_cost(node,origin,origin+420))
        add_phase(out,'continuous_v5',arm,'pre_action_60s',req,accepted-60,accepted,cpu_cost(node,accepted-60,accepted))
        if ready:
            add_phase(out,'continuous_v5',arm,'post_ready_120s',req,ready,ready+120,cpu_cost(node,ready,ready+120))
    z.close()

def d2(out):
    event={}
    for r in rows(ROOT/'research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I05_d2_action_events.csv'):
        event.setdefault(r['run_id'],[]).append(r)
    for p in sorted((ROOT/'research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION').glob('pilot_*_client_requests.csv')):
        arm=p.stem.replace('_client_requests',''); rs=rows(p); ev=event.get(arm,[])
        erows=[r for r in rows(ROOT/'research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I05_d2_pilot_windows_enriched.csv') if r['run_id']==arm]
        def ecost(lo,hi):
            c=r=sec=0.0
            for x in erows:
                try:a=float(x['window_start_epoch']);b=float(x['window_end_epoch']);cpu=float(x['focus_cpu_cores']);rep=float(x['replicas_focus_target'])
                except:continue
                dt=max(0,min(b,hi)-max(a,lo))
                if dt>0:c+=cpu*dt;r+=rep*dt;sec+=dt
            return {'cpu_core_seconds':c if sec else None,'replica_seconds':r if sec else None,'samples':len(erows)}
        full_lo=min(float(r['t_start']) for r in rs);full_hi=max(float(r['t_end']) for r in rs)
        add_phase(out,'D2',arm,'full',rs,full_lo,full_hi,ecost(full_lo,full_hi))
        for e in ev:
            t=float(e['action_epoch']); ready=float(e['first_converged_epoch']);
            add_phase(out,'D2',arm,f"pre_action_60s_{e['action_index']}",rs,t-60,t,ecost(t-60,t))
            add_phase(out,'D2',arm,f"post_ready_60s_{e['action_index']}",rs,ready,ready+60,ecost(ready,ready+60))

def d3(out):
    for arm,p in [('INTERVENTION','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I01_INTERVENTION_raw.csv'),('MATCHED_HOLD','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I01_MATCHED_HOLD_raw.csv')]:
        rs=rows(ROOT/p); lo=min(float(r['t_start']) for r in rs); hi=max(float(r['t_end']) for r in rs)
        cost={'cpu_core_seconds':None,'replica_seconds':None,'samples':0}
        # The intervention telemetry has Prometheus frontend CPU and deployment
        # snapshots; matched-HOLD has no equivalent normalized resource stream.
        if arm=='INTERVENTION':
            samples=[]
            with (ROOT/'research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/D3_INTERVENTION_telemetry.jsonl').open(encoding='utf8') as f:
                for line in f:
                    try:x=json.loads(line); t=float(x['clock']['wall_time_ns'])/1e9; pm=x.get('telemetry',{}).get('prometheus',{}).get('metrics',{}).get('frontend',{}); vals=pm.get('cpu_cores',[]); cpu=sum(float(v['value'][1]) for v in vals); reps=x.get('deployments',{}).get('frontend',{}).get('available_replicas')
                    except Exception:continue
                    if lo<=t<hi and vals and reps is not None:samples.append((t,cpu,float(reps)))
            samples.sort(); c=r=0.0
            for (t,a,pod),(u,_,_) in zip(samples,samples[1:]):
                dt=min(u,hi)-t
                if dt>0:c+=a*dt;r+=pod*dt
            cost={'cpu_core_seconds':c,'replica_seconds':r,'samples':len(samples)}
        add_phase(out,'D3',arm,'full',rs,lo,hi,cost)
    # D3 has observed-ready offset but no separately recorded API-write timestamp.
    for r in rows(ROOT/'research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I02_cohorts.csv'):
        if r['arm'] in ('INTERVENTION','MATCHED_HOLD'):
            pass

def main():
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='e44_'));out=[]
    try:
        continuous(out,work);d2(out);d3(out)
        fields=list(out[0])
        with (a.out/'operation_start_slo_resource_ledger.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(out)
        by={(r['source'],r['arm'],r['phase']):r for r in out}
        effects=[]
        for treated,control,label in [('UP_1_TO_2','HOLD_1','UP_vs_HOLD1'),('DOWN_2_TO_1','HOLD_2','DOWN_vs_HOLD2')]:
            for phase in ['pre_action_60s','post_ready_120s']:
                t=by.get(('continuous_v5',treated,phase)); c=by.get(('continuous_v5',control,phase))
                if not t or not c: continue
                effects.append({'source':'continuous_v5','comparison':label,'phase':phase,
                                'treated_slo_fraction':t['slo_violation_fraction_resolved'],'control_slo_fraction':c['slo_violation_fraction_resolved'],
                                'difference_slo_fraction':t['slo_violation_fraction_resolved']-c['slo_violation_fraction_resolved'],
                                'treated_errors':t['errors'],'control_errors':c['errors'],'treated_unresolved':t['unresolved_operations'],'control_unresolved':c['unresolved_operations'],
                                'treated_cpu_core_seconds':t['cpu_core_seconds'],'control_cpu_core_seconds':c['cpu_core_seconds'],
                                'identification_status':'bounded descriptive matched arm; not causal'})
        with (a.out/'matched_action_effects_descriptive.csv').open('w',newline='',encoding='utf8') as f:
            w=csv.DictWriter(f,fieldnames=list(effects[0]));w.writeheader();w.writerows(effects)
        # Reuse and copy existing bounded evidence tables, never recompute capacity fits.
        for src in ['research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I02_cohorts.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I04_DiD.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-09_D2_lifecycle_derived.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-11_D3_lifecycle.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-12_D3_DiD.csv']:
            p=ROOT/src; (a.out/Path(src).name).write_bytes(p.read_bytes())
        inputs=['dataset/continuous-intervention-v1/frontend-pilot-20261120-r3.zip','dataset/continuous-intervention-v1/frontend-pilot-20261120-r3-analysis.json','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I01_INTERVENTION_raw.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I01_MATCHED_HOLD_raw.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I02_cohorts.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I04_DiD.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I05_d2_action_events.csv','research/digital-twin/history/E11_COMPLETION_EVIDENCE/E11C-I05_d2_pilot_windows_enriched.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-09_D2_lifecycle_derived.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-11_D3_lifecycle.csv','research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION/D3_INTERVENTION_telemetry.jsonl']
        inputs += [str(p.relative_to(ROOT)).replace('\\','/') for p in sorted((ROOT/'research/digital-twin/history/E11_OFFLINE_ENVIRONMENT_COMPLETION').glob('pilot_*_client_requests.csv'))]
        manifest={'schema':'e44_existing_intervention_slo_evidence_v1','scope':'offline existing D2, continuous pilot v5, D3 only','slo_ms':500,'fit_or_training_performed':False,'cluster_access':False,'sealed_test_accessed':False,'inputs_sha256':{x:sha(ROOT/x) for x in inputs},'rows':len(out)}
        (a.out/'reproducibility_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    finally: shutil.rmtree(work,ignore_errors=True)

if __name__=='__main__':main()
