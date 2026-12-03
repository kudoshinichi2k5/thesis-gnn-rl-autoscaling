"""Chẩn đoán E11 độc lập, chỉ TRAIN và development; không huấn luyện/cluster."""
import sys,json,io,copy,itertools,hashlib,zipfile,tempfile,shutil,time
from pathlib import Path
import numpy as np,pandas as pd
def nnls(X,y):
 candidates=[np.maximum(np.linalg.lstsq(X,y,rcond=None)[0],0),np.zeros(2)]
 for i in range(2):
  c=np.zeros(2);c[i]=max(0,float(X[:,i]@y)/max(float(X[:,i]@X[:,i]),1e-30));candidates.append(c)
 best=min(candidates,key=lambda c:np.sum((X@c-y)**2));return best,np.linalg.norm(X@best-y)
ROOT=Path(__file__).resolve().parent
O=ROOT/'E11_COMPLETION_EVIDENCE';O.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT/'artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/REPRODUCIBLE_SCRIPTS'))
from focused_535556_runtime import Runtime
r=Runtime();g=r.g
def csv(name,x):pd.DataFrame(x).to_csv(O/name,index=False)
def js(name,x):(O/name).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def md(name,x):(O/name).write_text(x,encoding='utf-8')
panels=[]
for rid in r.items:
 n=pd.read_csv(io.BytesIO(r.read(rid,'node_metrics.csv')))
 c=pd.read_csv(io.BytesIO(r.read(rid,'client_requests.csv')))
 n['run_id']=rid;n['role']='fit' if rid in r.cal['fit_ids'] else 'development'
 # Completion throughput causal, fenêtre rétrospective de 10s.
 ends=np.sort(pd.to_numeric(c.t_end,errors='coerce').dropna())
 ts=pd.to_numeric(n.timestamp,errors='coerce').values
 if np.isnan(ts).any():ts=pd.to_datetime(n.timestamp,utc=True).astype('int64').values/1e9
 n['client_completion_rps_10s']=(np.searchsorted(ends,ts,side='right')-np.searchsorted(ends,ts-10,side='right'))/10
 panels.append(n)
p=pd.concat(panels,ignore_index=True);csv('E11C-B01_raw_train_node_completion.csv',p)
fits=[];res=[];rng=np.random.default_rng(20261126)
for service,v in p.groupby('service'):
 v=v.dropna(subset=['cpu_cores','replicas','client_completion_rps_10s'])
 a=v[v.role=='fit'];b=v[v.role=='development'];X=a[['replicas','client_completion_rps_10s']].values;y=a.cpu_cores.values
 coef=nnls(X,y)[0];pred=X@coef;boot=[]
 ids=a.run_id.unique()
 for _ in range(200):
  z=pd.concat([a[a.run_id==i] for i in rng.choice(ids,len(ids),replace=True)])
  boot.append(nnls(z[['replicas','client_completion_rps_10s']].values,z.cpu_cores.values)[0])
 lo,hi=np.quantile(boot,[.025,.975],axis=0)
 bp=b[['replicas','client_completion_rps_10s']].values@coef
 fits.append(dict(service=service,n=len(a),runs=len(ids),idle=coef[0],demand=coef[1],idle_lo=lo[0],idle_hi=hi[0],demand_lo=lo[1],demand_hi=hi[1],mae=np.mean(abs(pred-y)),r2=1-np.sum((pred-y)**2)/np.sum((y-y.mean())**2),validation_n=len(b),validation_mae=np.mean(abs(bp-b.cpu_cores)),max_completion_rps=a.client_completion_rps_10s.max(),throttle_nonmissing=a.cpu_throttle_ratio.count(),throttle_max=a.cpu_throttle_ratio.max(),classification='model-estimated; maximum measured throughput, not saturation'))
 z=a[['run_id','timestamp','service','cpu_cores']].copy();z['prediction']=pred;z['residual']=y-pred;res.append(z)
csv('E11C-B02_cpu_fits.csv',fits);csv('E11C-B03_residuals.csv',pd.concat(res))
md('E11C-B04_SEMANTICS_VI.md','CPU app cores đo raw; sidecar không gộp. Fit NNLS CPU=idle*replicas+demand*client completed RPS, window hồi cứu 10s. Demand có đơn vị core/(operation/s); completion HTTP row không nhất thiết bằng scheduled session hoặc Jaeger span. Chỉ 7 fit run TRAIN, validation 4 development run TRAIN; bootstrap 200 lần theo run, không theo row. CI là uncertainty nội bộ dữ liệu nhỏ, không đảm bảo ngoài phân bố. Không dùng max throughput như saturation capacity. Chưa có load sweep độc lập để chứng minh plateau; CPU request không phải CPU limit. Timestamp/telemetry window mismatch có thể làm tăng residual. Không đưa tham số fit mới vào simulator.')
# D3 raw client cohorts.
base=ROOT/'artifacts/d3/B7_11001/attempt_20261124T034209Z_1271373'
old=json.loads((base/'D3_ACTION_RESPONSE_ANALYSIS.json').read_text());effects=[];life=[]
for arm in ['INTERVENTION','MATCHED_HOLD']:
 folder=next(base.glob('*'+arm+'-*'));c=pd.read_csv(folder/'client_requests.csv');csv('E11C-I01_'+arm+'_raw.csv',c)
 anchor=pd.Timestamp(old['runs'][arm]['start_anchor_utc']).timestamp()
 telemetry=[json.loads(x) for x in (folder/'telemetry.jsonl').read_text().splitlines()]
 ready=[t for t in telemetry if t.get('deployments',{}).get('recommendationservice',{}).get('ready_replicas',0)>=2]
 ready_s=(pd.Timestamp(ready[0]['clock']['utc']).timestamp()-anchor) if ready else None
 life.append(dict(arm=arm,first_observed_ready_s=ready_s,samples=len(telemetry)))
 for label,start,end in [('pre',0,240),('transition',240,ready_s or 313),('post_ready',ready_s or 313,600),('post_nominal',300,600)]:
  z=c[(c.t_start>=anchor+start)&(c.t_start<anchor+end)];ok=z[z.t_end.notna()&z.censored_at.isna()]
  effects.append(dict(arm=arm,window=label,start=start,end=end,n=len(z),completed=len(ok),p95_ms=ok.latency_ms.quantile(.95),mean_ms=ok.latency_ms.mean(),errors=int((z.status>=400).sum()+z.status.isna().sum()),completion_rate=len(ok)/(end-start)))
 if arm=='INTERVENTION':js('E11C-K02_historical_deployments.json',telemetry[0]['deployments'])
csv('E11C-I02_cohorts.csv',effects);csv('E11C-I03_lifecycle.csv',life)
e=pd.DataFrame(effects).pivot(index='window',columns='arm',values=['p95_ms','mean_ms','completion_rate']);delta=e.xs('INTERVENTION',axis=1,level=1)-e.xs('MATCHED_HOLD',axis=1,level=1);delta=delta-delta.loc['pre'];delta.to_csv(O/'E11C-I04_DiD.csv')
for name in ['d2_action_events.csv','d2_pilot_windows_enriched.csv']:
 shutil.copy2(ROOT/'research/thesis_dynamics_development_v1'/name,O/('E11C-I05_'+name))
# Isolated transaction on actual ReducedCore. Never changes production class.
def transaction(core,vector,reverse=False,fail_after=None):
 if len(vector)!=10 or any(a not in (-1,0,1) for a in vector):return False
 acts=[1+2*j+(a==1) for j,a in enumerate(vector) if a]
 if not all(core.mask()[a] for a in acts):return False
 if int(core.physical.sum())+sum(a==1 for a in vector)>g['POD_BUDGET']:return False
 candidate=copy.deepcopy(core)
 try:
  for j,a in enumerate(reversed(acts) if reverse else acts):
   if fail_after==j:raise RuntimeError('injected')
   if not candidate.apply(a):return False
 except RuntimeError:return False
 core.__dict__.clear();core.__dict__.update(candidate.__dict__);return True
def state(c):return (c.ready.tolist(),c.desired.tolist(),c.physical.tolist(),c.last.tolist(),sorted(c.transitions),c.time,c.backlog)
item=next(iter(r.items.values()));checks=[];start=time.perf_counter()
for case in ['pending','terminating','cooldown_before','cooldown_equal']:
 c=r.core(item,'minimum');i=g['CI'][0]
 if case=='terminating':c.ready[i]=c.desired[i]=c.physical[i]=2;c.apply(1)
 elif case=='pending':c.apply(2)
 else:c.last[i]=c.time-90+(1e-6 if case=='cooldown_before' else 0)
 accepted=0;rejected=0;permutations=0
 for vector in itertools.product((-1,0,1),repeat=10):
  # Cheap exact prestate screening; execute all feasible vectors both orders.
  acts=[1+2*j+(a==1) for j,a in enumerate(vector) if a]
  expected=all(c.mask()[a] for a in acts) and c.physical.sum()+sum(a==1 for a in vector)<=g['POD_BUDGET']
  if not expected:rejected+=1;continue
  a=copy.deepcopy(c);b=copy.deepcopy(c)
  assert transaction(a,vector) and transaction(b,vector,True)
  assert state(a)==state(b);assert a.physical.sum()<=g['POD_BUDGET'];accepted+=1;permutations+=1
 # Explicit invalid/rollback and 30s capacity/cost checks.
 a=copy.deepcopy(c);before=state(a);assert not transaction(a,[1]*10);assert state(a)==before
 a=copy.deepcopy(c);before=state(a);v=[0]*10;v[1]=1
 assert not transaction(a,v,fail_after=0);assert state(a)==before
 a=copy.deepcopy(c);assert transaction(a,v);physical=a.physical.copy();x=a.interval(30)
 assert x['cost']>=0 and abs(a.total_arrived-a.total_done-a.backlog)<1e-5*max(1,a.total_arrived)
 checks.append(dict(case=case,total=59049,accepted=accepted,rejected=rejected,forward_reverse_pass=permutations,rollback=True,transition_conservation=True))
csv('E11C-E01_transaction_tests.csv',checks);js('E11C-E02_runtime.json',dict(seconds=time.perf_counter()-start,source_hashes=r.inputs,scope='Physical pod semantics only; CPU/memory placement not represented by ReducedCore'))
js('E11C-X01_supervisor.json',dict(provenance='[7] người dùng cung cấp, không tái chạy',replays=3840,reward_max_residual=4.44e-16,stable_states=35,feasible_permutation_checks=20086,coupled_budget_rejections=21770,transition_checks=223))
md('E11C-K01_PREFLIGHT_VI.md','Ngày 26/11/2026: SSH BatchMode, StrictHostKeyChecking=yes tới thesis node-app 192.168.120.242 với identity lịch sử trả Permission denied (publickey). Chưa xác minh live context/namespace/node allocatable/metrics. Không thử AKS hay thay SSH trust. File historical_deployments là snapshot raw D3 ngày 24/11, không phải trạng thái hiện tại. BLOCKED do xác thực; cần đường truy cập hợp lệ.')
shutil.copy2(__file__,O/'e11_completion.py');shutil.copy2(ROOT/'artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/REPRODUCIBLE_SCRIPTS/focused_535556_runtime.py',O/'focused_535556_runtime.py')
md('README_VI.md','E11 completion: kết quả numerical ở B02, I02/I04, E01. Provenance raw D1/D3 [1]; fit/DiD [2]; transaction [4]/fixture [5]; supervisor [7]. NO_GO cho joint PPO cuối cùng: thiếu real joint response, saturation và placement. Giữ global-min làm baseline giả thuyết, lifecycle pending/ready/terminating và physical reservation; không cho DOWN giải phóng ngân sách ngay. Prototype transaction chỉ trên bản sao, không sửa production. D3 chỉ một cặp, không suy diễn CI nhân quả từ hàng request. CPU refit không được tự động dùng để đổi calibration. Script cần checkout nguồn cùng TRAIN-only package để chạy lại; gói chứa các hàng raw đã phân tích, không chứa checkpoint/TEST/secrets.')
manifest={str(p.relative_to(O)):hashlib.sha256(p.read_bytes()).hexdigest() for p in O.rglob('*') if p.is_file() and p.name!='SHA256_MANIFEST.json'};js('SHA256_MANIFEST.json',manifest)
zpath=ROOT/'E11_COMPLETION_EVIDENCE.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
 for p in O.rglob('*'):
  if p.is_file():z.write(p,p.relative_to(O))
with zipfile.ZipFile(zpath) as z,tempfile.TemporaryDirectory() as tmp:
 assert z.testzip() is None;assert all('..' not in Path(n).parts and not Path(n).is_absolute() for n in z.namelist());z.extractall(tmp)
 assert all(hashlib.sha256((Path(tmp)/k).read_bytes()).hexdigest()==v for k,v in manifest.items())
print(json.dumps(dict(fits=len(fits),raw_rows=len(panels[0]),checks=checks,zip_verified=True),default=str))
