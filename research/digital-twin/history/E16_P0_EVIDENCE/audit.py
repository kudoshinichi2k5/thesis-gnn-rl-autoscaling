import csv, hashlib, json, math, sys, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parent.parent; OUT=ROOT/'E16_P0_EVIDENCE'; sys.path.insert(0,str(ROOT/'modeling-common'))
import forecast_data as fd
BASE=ROOT/'dataset/digital-twin-calibration-v2-official-v6-2-rsync'
CAL=ROOT/'E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-01_calibration.json'
cal=json.loads(CAL.read_text(encoding='utf8')); fit=cal['fit_ids']; dev=cal['development_ids']; services=fd.SERVICES
inputs=set([CAL,ROOT/'modeling-common/forecast_data.py',ROOT/'load-testing/collect_metrics.py',ROOT/'load-testing/locustfile.py',ROOT/'GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb'])
def write(name, rows):
 pd.DataFrame(rows).to_csv(OUT/name,index=False,encoding='utf-8-sig')
def nn(X,y):
 scale=np.maximum(np.sqrt(np.mean(X*X,axis=0)),1e-9); A=np.vstack([X/scale,.1*np.eye(2)]); b=np.r_[y,[0.,0.]]
 candidates=[np.zeros(2)]
 for j in range(2):
  v=np.zeros(2);v[j]=max(0.,A[:,j]@b/(A[:,j]@A[:,j]));candidates.append(v)
 v=np.linalg.lstsq(A,b,rcond=None)[0]
 if np.all(v>=0):candidates.append(v)
 return min(candidates,key=lambda v:np.sum((A@v-b)**2))/scale
def trailing(a): return np.array([a[max(0,i-3):i+1].mean() for i in range(len(a))])
data={}; inv=[]; demand=[]; sat=[]
for rid in fit+dev:
 p=BASE/rid
 def read(name):
  q=p/name;inputs.add(q);return pd.read_csv(q,low_memory=False)
 mpath=p/'meta.json';inputs.add(mpath);m=json.loads(mpath.read_text(encoding='utf8'));start=m['start']-m['start']%10
 node=read('node_metrics.csv');svc=read('service_metrics.csv');client=read('client_requests.csv'); infl=read('in_flight.csv'); sess=read('sessions.csv'); arrival=read('arrival_trace.csv')
 r={'key':rid,'scenario':m.get('scenario','unknown'),'meta':m,'node':node.copy(),'svc':pd.DataFrame(),'edge':pd.DataFrame(),'locust':pd.DataFrame(),'report':{}}
 fd.prepare_runs([r]); X,_,_,_=fd.build_run_arrays(r,[],False);T=r['T'];te=pd.to_numeric(client.t_end,errors='coerce');ts=pd.to_numeric(client.t_start,errors='coerce');lat=pd.to_numeric(client.latency_ms,errors='coerce');status=pd.to_numeric(client.status,errors='coerce');good=te.notna()&lat.notna()&(status>=200)&(status<400)&client.error.fillna('').eq('')
 bins=((te[good]-start)//10).astype(int).clip(lower=0); completed=np.bincount(bins,minlength=T)[:T].astype(float)/10; rate=trailing(completed[fd.WARMUP_DROP:]); data[rid]=(X,rate)
 split='fit' if rid in fit else 'development'; expected=T
 for s in services:
  n=node[node.service.eq(s)]; v=svc[svc.service.eq(s)]
  for field,unit in [('cpu_cores','cores'),('cpu_throttle_ratio','throttled periods / periods'),('cpu_request_cores','cores deployment total'),('cpu_limit_cores','cores deployment total'),('replicas','available replicas proxy'),('replicas_desired','desired replicas')]:
   x=pd.to_numeric(n[field],errors='coerce'); inv.append(dict(run_id=rid,split=split,service=s,metric=field,nonmissing=int(x.notna().sum()),rows=len(n),expected_10s_bins=expected,observed_zero=int(x.eq(0).sum()),first_epoch=n.timestamp.min(),last_epoch=n.timestamp.max(),unit=unit,window='10s grid; Prometheus rate lookback per collector settings where applicable',source=str((p/'node_metrics.csv').relative_to(ROOT))))
  inv.append(dict(run_id=rid,split=split,service=s,metric='jaeger_sampled_server_spans',nonmissing=int(v.request_count.notna().sum()),rows=len(v),expected_10s_bins=expected,observed_zero=int(v.request_count.eq(0).sum()),first_epoch=v.timestamp.min(),last_epoch=v.timestamp.max(),unit='sampled spans per bin',window='10s span start bins',source=str((p/'service_metrics.csv').relative_to(ROOT))))
  n=n.copy();n['u']=pd.to_numeric(n.cpu_cores,errors='coerce')/pd.to_numeric(n.cpu_limit_cores,errors='coerce').replace(0,np.nan); n['thr']=pd.to_numeric(n.cpu_throttle_ratio,errors='coerce');n['rep']=pd.to_numeric(n.replicas,errors='coerce');n['desired']=pd.to_numeric(n.replicas_desired,errors='coerce'); stable=n[(n.rep==n.desired)&(n.rep>0)];
  stable=stable.sort_values('timestamp').copy(); stable['segment']=(stable.timestamp.diff().ne(10)|stable.rep.ne(stable.rep.shift())).cumsum(); stable=stable[stable.groupby('segment').segment.transform('size')>=3]; near=stable[stable.u>=.9]; nearbins=set(((near.timestamp-start)//10).astype(int)); cb=((te-start)//10); nearlat=lat[good & cb.isin(nearbins)]; nearcount=int((good & cb.isin(nearbins)).sum())
  sat.append(dict(run_id=rid,split=split,service=s,stable_proxy_rows=len(stable),stable_definition='at least 3 consecutive 10s snapshots available=desired and same available',cpu_limit_ratio_p95=stable.u.quantile(.95),near_limit_ge_90pct=len(near),near_limit_success_completions=nearcount,near_limit_completion_rate_per_s=nearcount/(10*len(near)) if len(near) else np.nan,near_limit_client_completion_p95_ms=nearlat.quantile(.95),throttle_observed=int(stable.thr.notna().sum()),throttle_positive=int((stable.thr>0).sum()),throttle_p95=stable.thr.quantile(.95),interpretation='descriptive same-bin association; trailing CPU rate and completion latency differ in timing; no plateau or causal saturation established',source=str((p/'node_metrics.csv').relative_to(ROOT))))
 for col in ['requests_started','requests_completed','requests_in_flight','sessions_started','sessions_completed','sessions_in_flight']:
  inv.append(dict(run_id=rid,split=split,service='client',metric=col,nonmissing=int(infl[col].notna().sum()),rows=len(infl),expected_10s_bins='',observed_zero=int(infl[col].eq(0).sum()),first_epoch=infl.timestamp.min(),last_epoch=infl.timestamp.max(),unit='cumulative count' if 'in_flight' not in col else 'outstanding count',window='driver snapshot',source=str((p/'in_flight.csv').relative_to(ROOT))))
 for typ,col,unit in [('planned_arrival','t','scheduled sessions/events'),('session_start','actual_start_ts','sessions'),('http_operation_start','t_start','client operations'),('http_operation_end','t_end','client operations')]:
  frame=arrival if typ=='planned_arrival' else sess if typ=='session_start' else client
  inv.append(dict(run_id=rid,split=split,service='client',metric=typ,nonmissing=int(frame[col].notna().sum()),rows=len(frame),expected_10s_bins='',observed_zero='',first_epoch=(float(frame[col].min()) if typ!='planned_arrival' else m['start']+float(frame[col].min())),last_epoch=(float(frame[col].max()) if typ!='planned_arrival' else m['start']+float(frame[col].max())),unit=unit,window='event timestamps; planned epoch approximate: actual driver origin may differ from integer meta.start' if typ=='planned_arrival' else 'event timestamps',source=str((p/('arrival_trace.csv' if typ=='planned_arrival' else 'sessions.csv' if typ=='session_start' else 'client_requests.csv')).relative_to(ROOT))))
 for metric in ['cpu_throttled_seconds','cpu_throttled_periods_raw','cpu_total_periods_raw']:
  inv.append(dict(run_id=rid,split=split,service='all',metric=metric,nonmissing=0,rows=0,expected_10s_bins=expected,observed_zero='',first_epoch='',last_epoch='',unit='seconds' if metric.endswith('seconds') else 'periods/s',window='not retained as separate raw fields in node_metrics.csv',source=str((p/'node_metrics.csv').relative_to(ROOT))))
 valid=infl[['requests_started','requests_completed','requests_in_flight']].dropna(); gap=valid.requests_started-valid.requests_completed-valid.requests_in_flight
 both=client[ts.notna() & te.notna()]; negative=int((pd.to_numeric(both.t_end)-pd.to_numeric(both.t_start)<0).sum())
 # Bin all ended operations, including failures, to compare like populations.
 sb=np.bincount(((ts.dropna()-start)//10).astype(int).clip(lower=0),minlength=T)[:T]; eb=np.bincount(((te.dropna()-start)//10).astype(int).clip(lower=0),minlength=T)[:T]
 demand.append(dict(run_id=rid,split=split,planned_trace_rows=len(arrival),session_rows=len(sess),actual_session_starts=int(sess.actual_start_ts.notna().sum()),http_starts=int(ts.notna().sum()),http_ends_all=int(te.notna().sum()),http_success_ends=int(good.sum()),unfinished_or_censored=int((ts.notna()&te.isna()).sum()),inflight_max=valid.requests_in_flight.max(),snapshot_conservation_violations=int((gap!=0).sum()),snapshot_count=len(valid),negative_durations=negative,bins_starts_gt_ends=int((sb>eb).sum()),max_bin_start_minus_end=int((sb-eb).max()),bin_width_sec=10,alignment='timestamps aligned to floor(meta.start/10)*10; equal populations only; boundary inflight changes explain bin gaps',source=str(p.relative_to(ROOT))))
write('metric_inventory.csv',inv);write('demand_measurement_audit.csv',demand);write('saturation_evidence.csv',sat)
rows=[]
for i,s in enumerate(services):
 def xy(ids):
  xx=np.concatenate([data[k][0][:,i,:] for k in ids]); rr=np.concatenate([data[k][1] for k in ids]); return np.column_stack([xx[:,fd.NF.index('replicas')],rr]),xx[:,fd.NF.index('cpu_cores')]
 A,y=xy(fit); coef=nn(A,y); scale=np.maximum(np.sqrt(np.mean(A*A,axis=0)),1e-9); cap=lambda c:(cal['capacity'][i]-c[0])/c[1] if c[1]>1e-12 else np.nan
 loo=[];errs=[]
 for k in fit:
  a,b=xy([j for j in fit if j!=k]); c=nn(a,b); aa,yy=xy([k]);loo.append(c);errs.append(dict(run_id=k,cpu_mae=float(np.mean(abs(aa@c-yy))),capacity_per_replica=cap(c),idle=c[0],work=c[1]))
 obs=A[:,1]/np.maximum(A[:,0],1); original=np.array(cal['cpu'][i]); caps=[cap(c) for c in loo]; v=np.array(loo)
 rows.append(dict(service=s,fit_runs=';'.join(fit),fit_n=len(y),matrix_rank=int(np.linalg.matrix_rank(A)),raw_condition=float(np.linalg.cond(A)),scaled_condition=float(np.linalg.cond(A/scale)),original_idle=original[0],original_work=original[1],reproduced_idle=coef[0],reproduced_work=coef[1],max_abs_coefficient_difference=float(max(abs(coef-original))),fit_cpu_mae_cores=float(np.mean(abs(A@coef-y))),loro_cpu_mae_mean=float(np.mean([x['cpu_mae'] for x in errs])),loro_cpu_mae_max=float(max(x['cpu_mae'] for x in errs)),loro_idle_min=float(v[:,0].min()),loro_idle_max=float(v[:,0].max()),loro_work_min=float(v[:,1].min()),loro_work_max=float(v[:,1].max()),limit_cores=cal['capacity'][i],original_capacity_per_replica=cap(original),refit_capacity_per_replica=cap(coef),loro_capacity_min=float(np.nanmin(caps)),loro_capacity_max=float(np.nanmax(caps)),observed_smoothed_success_completions_per_available_replica_max=float(obs.max()),capacity_over_max_observed=float(cap(original)/max(obs.max(),1e-12)),loro_details_json=json.dumps(errs),support='CPU fit and extrapolation only; maximum observed is not capacity; imputed data caveat'))
write('capacity_identifiability.csv',rows)
continuous=ROOT/'dataset/continuous-intervention-v1/frontend-pilot-20261120-r3-analysis.json'; d3=ROOT/'artifacts/d3/B7_11001/attempt_20261124T034209Z_1271373/D3_ACTION_RESPONSE_ANALYSIS.json';d3pair=d3.parent/'pair_B7_11001_summary.json';d2=ROOT/'system_id_pilot_v2_analysis.zip';d1=ROOT/'D1_VALID_2d98c92cf406e07a4533_EVIDENCE';inputs.update([continuous,d3,d3pair,d2]);c=json.loads(continuous.read_text());d=json.loads(d3.read_text());
actions=[dict(evidence='D1 fit and development',service='all',design='observational scheduled scale; availability snapshots',receipt='capacity_events.jsonl per run',ready='interval censored; available not exact Ready',pretreatment='',post_effect='',limitation='load and actions confounded; no matched causal estimate',source=str(BASE.relative_to(ROOT))),dict(evidence='D2 six pilots',service='frontend,currencyservice',design='AAA, ABA, BAB; development only',receipt='see capacity_events and integrity in archive',ready='snapshot interval censored',pretreatment='',post_effect='',limitation='few periods; workload and period drift; not independent randomized effect',source=str(d2.relative_to(ROOT)))]
with zipfile.ZipFile(d2) as z:
 for name in z.namelist():
  if name.endswith('pilot_phase_summary.csv'):
   import io
   phases=pd.read_csv(io.BytesIO(z.read(name)))
   for row in phases.itertuples():
    actions.append(dict(evidence='D2 phase',service=row.focus_service,design=f'{row.run_id} {row.sequence} phase {row.phase} level {row.level}',receipt='phase summary only; see archive capacity events',ready='stable window per source analysis; inspect raw readiness for exact timing',pretreatment='',post_effect=f'{row.stable_30s_windows} windows; completion mean {row.client_completed_rps_mean:.3f}/s; median window p95 {row.median_window_client_p95_ms:.2f} ms',limitation='median of window p95, not period p95; observational period effects and trace dependence',source=str(d2.relative_to(ROOT))+'!'+name))
for key in ['up_vs_hold_1','down_vs_hold_2']:
 dif=c['start_cohort_p95_differences_ms'][key];actions.append(dict(evidence='continuous pilot',service='frontend',design=key+' matched hold, one trace block',receipt='acknowledged; restore verified in analysis',ready=json.dumps(c['execution_validation']['arms']['UP_1_TO_2' if key.startswith('up') else 'DOWN_2_TO_1']),pretreatment=f"p95 difference {dif['pretreatment']:.3f} ms",post_effect=f"first 30s {dif['first_30s']:.3f}; first 120s {dif['first_120s']:.3f} ms",limitation='one block; pre-period differences and order effects; not general causal response',source=str(continuous.relative_to(ROOT))))
actions.append(dict(evidence='D3 B7_11001',service='recommendationservice',design='one +1 vs matched hold; planned trace identical, actual operations not identical',receipt='ACK; intervention at 240.00045s; restore acknowledged',ready='first observed ready=312.953s from start; post 300s starts before readiness',pretreatment=f"p95 difference {d['descriptive_comparison']['pre']['intervention_minus_hold_p95_ms']:.3f} ms",post_effect=f"300-600s p95 difference {d['descriptive_comparison']['post_300_600']['intervention_minus_hold_p95_ms']:.3f} ms",limitation='one pair; treatment effect disallowed by pair summary; order/carryover; no twin replay',source=str(d3.relative_to(ROOT))))
write('action_response_evidence.csv',actions)
print('coefficient max diff',max(x['max_abs_coefficient_difference'] for x in rows)); print('coverage rows',len(inv),'demand',len(demand),'saturation',len(sat))
manifest={'scope':'offline; D1 TEST not opened; no cluster or training','fit_ids':fit,'development_ids':dev,'split_usage':'fit and leave-one-run-out only; development descriptive coverage only; traces may be shared across runs','execution':{'coefficient_fit':'completed with exact two-variable nonnegative active-set solution of original scaled ridge NNLS','saturation':'descriptive snapshots, plateau not identified','scenario_decision_impact':'not independently evaluated; E13/E14 scenario artifacts not located','candidate_validation':'not run because no supported correction identified'},'files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(inputs) if p.is_file()}}
(OUT/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf8')
