"""Narrow frozen V42 factual replay. No fit, training, policy evaluation or TEST.
Run from repository root: python artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/factual_detail_replay.py
"""
import ast
import csv
import hashlib
import json
import math
import sys
import tempfile
from collections import defaultdict, deque
from pathlib import Path
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
NOTEBOOK = REPO / 'notebooks/rl/GATGRU10X3_PPO105D_MAIN_ONE_NOTEBOOK.ipynb'
EXPECTED = '86b97108213a08ec47a61d127cf2d8efb13b915dca3f6ae4e728eed63fdfbdec'
SAVED = REPO / 'artifacts/V42_ENV_CONTROL_VALIDATION/raw/notebook_replay'
PKG = Path(tempfile.gettempdir()) / 'v42-d1-train-v5'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    assert sha(NOTEBOOK) == EXPECTED, 'Current notebook changed; review required'
    nb = json.loads(NOTEBOOK.read_text(encoding='utf-8'))
    source = ''.join(nb['cells'][13]['source'])
    tree15 = ast.parse(''.join(nb['cells'][15]['source']))
    assignment = next(n for n in tree15.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'REFERENCE_CALIBRATION' for t in n.targets))
    cal = json.loads(ast.literal_eval(assignment.value.args[0]))
    oldcal = json.loads((SAVED/'reduced_calibration.json').read_text())
    def equal(a,b):
        if isinstance(a,dict): return all(equal(v,b[k]) for k,v in a.items())
        if isinstance(a,list): return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
        if isinstance(a,(int,float)): return bool(np.isclose(a,b,rtol=1e-12,atol=1e-12))
        return a==b
    assert equal(cal,oldcal), 'Saved/current calibration mismatch'
    manifest=json.loads((PKG/'package_manifest.json').read_text())
    policy=manifest['dataset_policy']; ids=set(policy['execution_ids'])
    assert policy['permitted_split']=='D1 TRAIN' and policy['permitted_role']=='study'
    assert not policy['sealed_test_payloads_included'] and not policy['validation_or_test_raw_payloads_included']
    assert set(cal['fit_ids']) | set(cal['development_ids']) == ids and len(ids)==11
    assert not set(cal['fit_ids']) & set(cal['development_ids'])
    campaign=PKG/'dataset/digital-twin-calibration-v2-official-v6-2-rsync'
    files=['meta.json','arrival_trace.csv','node_metrics.csv','service_metrics.csv','edge_metrics.csv','client_requests.csv','capacity_events.jsonl']
    verified={}
    for rid in cal['development_ids']:
        for name in files:
            p=campaign/rid/name; rel=p.relative_to(PKG).as_posix()
            assert sha(p)==manifest['files_sha256'][rel]; verified[rel]=sha(p)
        m=json.loads((campaign/rid/'meta.json').read_text(encoding='utf-8-sig'))
        assert m.get('split','train').lower()=='train' and m.get('role','study').lower()=='study'
    p=PKG/'modeling-common/forecast_data.py'
    assert sha(p)==manifest['files_sha256']['modeling-common/forecast_data.py']
    sys.path.insert(0,str(p.parent))
    import forecast_data as fd
    rep=cal['policy_representation']; S=rep['all_services']; NODE=rep['node_features']; EDGE=rep['edge_features']; edges=[tuple(e) for e in rep['graph_edges']]
    ns=dict(np=np,pd=pd,json=json,csv=csv,math=math,hashlib=hashlib,deque=deque,defaultdict=defaultdict,fd=fd,CAMPAIGN=campaign,
            S=S,NODE=NODE,EDGE=EDGE,SERVICE_EDGES=edges,SI={s:i for i,s in enumerate(S)},DT=10.,K=12)
    ns['EI']=np.array([(S.index(a),S.index(b)) for a,b in edges])
    for key,target in [('lag','LAG'),('rate','RATE'),('edge_rate','EDGE_RATE'),('resource','RESOURCE'),('latency','LAT_COEF')]:
        ns[target]={k:np.array(v) for k,v in cal[key].items()}
    for key,target in [('cpu','CPU_COEF'),('capacity','LIMIT'),('request','REQUEST'),('start','START'),('drain','DRAIN_TIME'),('qos','QCOEF'),('edge_latency','EDGE_LAT')]: ns[target]=np.array(cal[key])
    ns.update(IDLE=ns['CPU_COEF'][:,0],WORK=ns['CPU_COEF'][:,1],POD_BUDGET=cal['pod_budget'],QUEUE_GAIN=cal['queue_delay_gain'])
    names={'event_records','planned_counts','lag_matrix','trailing','read_run','pressure','qos_features','sensors','ReducedCore','replay_recorded'}
    selected=[n for n in ast.parse(source).body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
    assert {n.name for n in selected}==names
    # Execute definitions only. No notebook top-level code, fitting or model imports.
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(NOTEBOOK)+'#cell13-definitions-only','exec'),ns)
    captures=[]; original=ns['ReducedCore'].advance_bin
    def capture(core):
        result=original(core)
        captures.append((core.history[-1].copy(),core.edges[-1].copy(),core.ready.copy(),dict(result)))
        return result
    ns['ReducedCore'].advance_bin=capture
    detail=[]; windows=[]; checks=[]
    saved=pd.read_csv(SAVED/'autonomous_replay_rows.csv')
    conditional_saved=pd.read_csv(SAVED/'conditional_validation.csv')
    for rid in cal['development_ids']:
        root=campaign/rid; m=json.loads((root/'meta.json').read_text()); family=str(m['scenario']).lower().replace('on/off','onoff')
        events=[{'t':float(r['t']),'kind':str(r['kind']).lower(),'source':int(r['source']),'size':int(r['size'])} for r in csv.DictReader((root/'arrival_trace.csv').open())]
        events.sort(key=lambda x:x['t']); item={'id':rid,'events':events,'initial':{**m['profiling']['replicas'],'redis-cart':1}}
        run=ns['read_run'](item,family); captures.clear()
        rows,_=ns['replay_recorded'](run,item,False)
        regenerated=pd.DataFrame(rows); ref=saved[saved.run==rid].reset_index(drop=True)
        assert len(ref)==len(regenerated)
        for col in ['cpu_mae_cores','rps_mae','available_proxy_mae','sim_p95_proxy_ms','real_client_p95_ms','sim_completed','real_successful_completed','sim_backlog','queue_wait_proxy_ms']:
            delta=np.nanmax(abs(regenerated[col]-ref[col])); checks.append({'run':rid,'metric':col,'max_abs_difference':float(delta),'pass':bool(np.allclose(regenerated[col],ref[col],rtol=1e-6,atol=1e-6,equal_nan=True))})
        obs=run['x']; nr=obs[:,:,NODE.index('replicas')]; rr=run['completed']/10.; rates40=ns['trailing'](rr)
        cp=np.minimum(ns['IDLE']*nr+rates40[:,None]*ns['WORK'],ns['LIMIT']*nr)
        cmae=float(np.mean(abs(cp-obs[:,:,NODE.index('cpu_cores')]))); cref=float(conditional_saved.loc[conditional_saved.run==rid,'cpu_mae_cores'].iloc[0])
        checks.append({'run':rid,'metric':'conditional_cpu_mae','max_abs_difference':abs(cmae-cref),'pass':bool(np.isclose(cmae,cref,rtol=1e-6,atol=1e-6))})
        client=pd.read_csv(root/'client_requests.csv',low_memory=False)
        starts=pd.to_numeric(client.t_start,errors='coerce').to_numpy(); ends=pd.to_numeric(client.t_end,errors='coerce').to_numpy()
        origin=float(m['start']-m['start']%10); prev=np.zeros(11)
        for j in range(len(obs)):
            b=j+fd.WARMUP_DROP; begin=origin+b*10; end=begin+10
            cond,_,prev=ns['sensors'](family,rr[j],nr[j],cp[j],rates40[j],prev)
            sim,_,ready,a=captures[b]
            load=float(run['rate'][j]); band=int(load//10)*10
            common={'run':rid,'family':family,'bin':b,'window_start_epoch':begin,'window_end_epoch':end,'real_client_starts_per_sec':load,'load_band_10_ops_s':band}
            finite=np.isfinite(starts)&np.isfinite(ends)
            # Measured client intervals, including errors; never equated to server queue.
            inflight=int(np.sum(finite&(starts<=end)&(ends>end)))
            censored=int(np.sum(np.isfinite(starts)&~np.isfinite(ends)&(starts<=end)))
            windows.append({**common,**ref.iloc[j].drop(labels=['run','family','bin','qfeatures']).to_dict(),'conditional_pre_fit_p95_proxy_ms':float(ns['qos_features'](load,nr[j])@np.array(oldcal['qos_pre_autonomous_fit'])),'real_client_inflight_end_known_intervals':inflight,'real_client_inflight_end_unknown_ends':censored,'real_server_queue':None,'real_service_inflight':None})
            for mode,pred in [('conditional',cond),('autonomous',sim)]:
                for i,service in enumerate(S):
                    d={**common,'mode':mode,'service':service,'observed_available_replicas':float(nr[j,i]),'sim_ready_replicas':float(ready[i]) if mode=='autonomous' else None}
                    for k,n in enumerate(NODE):
                        d['real_'+n]=float(obs[j,i,k]); d['pred_'+n]=float(pred[i,k]);d['abs_error_'+n]=abs(d['pred_'+n]-d['real_'+n])
                    detail.append(d)
        print(rid,family,len(rows),'windows',flush=True)
    df=pd.DataFrame(detail); wf=pd.DataFrame(windows)
    df.to_csv(OUT/'factual_service_window.csv',index=False)
    wf.to_csv(OUT/'factual_client_window.csv',index=False)
    metrics=['abs_error_'+n for n in NODE]
    keys=['mode','family','service','observed_available_replicas','load_band_10_ops_s']
    grouped=df.groupby(keys,dropna=False)
    summary=grouped[metrics].mean().join(grouped.size().rename('windows')).reset_index()
    summary.to_csv(OUT/'factual_service_load_replica_summary.csv',index=False)
    pd.DataFrame(checks).to_csv(OUT/'factual_saved_rows_parity.csv',index=False)
    result={'notebook_sha256':sha(NOTEBOOK),'expected_notebook_sha256':EXPECTED,'source_cell13_sha256':hashlib.sha256(source.encode()).hexdigest(),'script_sha256':sha(Path(__file__)),'calibration_sha256':hashlib.sha256(json.dumps(cal,sort_keys=True).encode()).hexdigest(),'calibration_matches_saved':True,'definition_names':sorted(names),'development_ids':cal['development_ids'],'allowlist':sorted(ids),'verified_input_sha256':verified,'forecast_data_sha256':sha(p),'training_performed':False,'fitting_performed':False,'policy_episodes':0,'test_accessed':False,'service_window_rows':len(df),'client_windows':len(wf),'parity_checks':len(checks),'parity_pass':all(c['pass'] for c in checks),'notebook_unchanged':sha(NOTEBOOK)==EXPECTED}
    (OUT/'factual_provenance.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    assert result['parity_pass'] and result['notebook_unchanged']
    print(json.dumps({k:v for k,v in result.items() if k not in ['verified_input_sha256','allowlist','definition_names']}),flush=True)

if __name__=='__main__': main()
