"""E11 offline: source exact, fixed counterfactuals, no training/network/TEST."""
import ast,copy,hashlib,io,json,shutil,sys,tempfile,zipfile
from pathlib import Path
import numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parent
O=ROOT/'E11_OFFLINE_ENVIRONMENT_COMPLETION';O.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT/'artifacts/THESIS_FINAL_ENV_EVIDENCE_HANDOFF/REPRODUCIBLE_SCRIPTS'))
from focused_535556_runtime import Runtime
r=Runtime();g=r.g
def csv(n,x):pd.DataFrame(x).to_csv(O/n,index=False)
def js(n,x):(O/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def md(n,x):(O/n).write_text(x,encoding='utf-8')
for p in (ROOT/'E11_COMPLETION_EVIDENCE').glob('E11C-B*'):shutil.copy2(p,O/p.name)
shutil.copy2(ROOT/'V42_SHADOW_HANDOFF/reduced_calibration.json',O/'E11O-01_calibration.json')
shutil.copy2(ROOT/'E11_COMPLETION_EVIDENCE/E11C-X01_supervisor.json',O/'E11O-02_external_history.json')
# Export exact runtime ingredients; standalone loader needs no repo or model checkpoint.
nb=json.loads((ROOT/'GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb').read_text(encoding='utf-8'))
tree=ast.parse(''.join(nb['cells'][13]['source']))
defs=[n for n in tree.body if getattr(n,'name',None) in {'planned_counts','lag_matrix','pressure','qos_features','sensors','ReducedCore','build_action_mask'}]
source='\n\n'.join(ast.unparse(n) for n in defs)
md('exact_core.py',source)
constants={k:v for k,v in g.items() if isinstance(v,(str,int,float,bool)) and not k.startswith('__')}
js('constants.json',constants);js('events.json',r.items)
loader='''import json,numpy as np
from collections import deque
from pathlib import Path
P=Path(__file__).resolve().parent
cal=json.loads((P/'E11O-01_calibration.json').read_text());g=json.loads((P/'constants.json').read_text());g.update(np=np,deque=deque)
rep=cal['policy_representation'];g.update(S=rep['all_services'],C=rep['service_order'],NODE=rep['node_features'],EDGE=rep['edge_features']);g['SI']={s:i for i,s in enumerate(g['S'])};g['CI']=np.array([g['SI'][s] for s in g['C']]);g['EI']=np.array([(g['SI'][a],g['SI'][b]) for a,b in rep['graph_edges']])
for var,key in [('LAG','lag'),('RATE','rate'),('EDGE_RATE','edge_rate'),('RESOURCE','resource'),('LAT_COEF','latency')]:g[var]={k:np.array(v) for k,v in cal[key].items()}
for var,key in [('CPU_COEF','cpu'),('EDGE_LAT','edge_latency'),('QCOEF','qos'),('START','start'),('DRAIN_TIME','drain'),('LIMIT','capacity'),('REQUEST','request')]:g[var]=np.array(cal[key])
g.update(IDLE=g['CPU_COEF'][:,0],WORK=g['CPU_COEF'][:,1],QUEUE_GAIN=cal['queue_delay_gain'],DEADLINE_MS=cal['deadline_ms'],BASE_OPS=cal['base_ops'],POD_BUDGET=cal['pod_budget'],SIM_MAX_PER_SERVICE=None)
exec((P/'exact_core.py').read_text(),g)
'''
md('portable_runtime.py',loader)
# Concrete numerical approximation: initial queue wait held constant for whole subinterval.
old='wait_ms = 1000.0 * self.backlog / max(throughput, 1e-06)'
new='''q_start = self.backlog
            q_end = max(0.0, q_start + (rate - throughput) * dt)
            if q_start > 0 and q_end == 0 and throughput > rate:
                q_area = 0.5 * q_start * min(dt, q_start / (throughput - rate))
            else:
                q_area = 0.5 * (q_start + q_end) * dt
            wait_ms = 1000.0 * q_area / (dt * max(throughput, 1e-06))'''
assert source.count(old)==1
corrected=source.replace(old,new);md('corrected_core.py',corrected)
cg=dict(g);exec(corrected,cg)
reg=[]
for q,rate,cap,dt,expected in [(0,20,10,10,5000),(100,0,10,10,5000),(50,0,10,10,1250),(0,5,10,10,0)]:
 end=max(0,q+(rate-cap)*dt)
 area=.5*q*min(dt,q/(cap-rate)) if q>0 and end==0 and cap>rate else .5*(q+end)*dt
 result=1000*area/(dt*cap);assert abs(result-expected)<1e-10
 reg.append(dict(q=q,rate=rate,capacity=cap,dt=dt,original_ms=1000*q/cap,corrected_ms=result,analytic_ms=expected,pass_test=True))
csv('E11O-03_quadrature_regression.csv',reg)
rows=[];eps=[]
for rid in r.cal['development_ids']:
 item=r.items[rid]
 for mode in ['minimum','recorded']:
  for schedule in ['HOLD','F_UP_HOLD','C_UP_HOLD','FC_UP_HOLD','cycle180']:
   for version,cls in [('original',g['ReducedCore']),('corrected',cg['ReducedCore'])]:
    init=item['initial'] if mode=='recorded' else dict.fromkeys(g['S'],1)
    c=cls(item['family'],item['events'],17000,initial=init);c.interval(180)
    episode=[]
    for j in range(60):
     act=0;f=2+2*g['C'].index('frontend');cu=2+2*g['C'].index('currencyservice')
     if schedule=='F_UP_HOLD' and j==0:act=f
     if schedule=='C_UP_HOLD' and j==0:act=cu
     if schedule=='FC_UP_HOLD' and j in [0,1]:act=[f,cu][j]
     if schedule=='cycle180':act=[f,cu,0,f-1,cu-1,0][j%6]
     ok=c.apply(act);applied=act if ok else 0;x=c.interval(30);terms=r.reward(x,[applied] if applied else [])
     row=dict(run_id=rid,family=item['family'],mode=mode,schedule=schedule,version=version,step=j,requested=act,accepted=ok,**terms,terminal_backlog=c.backlog,completed=x['completed'],p95_proxy_ms=x['p95_proxy_ms'],physical=int(c.physical.sum()),ready=int(c.ready.sum()))
     rows.append(row);episode.append(row)
    eps.append(dict(run_id=rid,family=item['family'],mode=mode,schedule=schedule,version=version,return_sum=sum(x['reward'] for x in episode),discounted_099=sum(.99**k*x['reward'] for k,x in enumerate(episode)),terminal_backlog=c.backlog,mean_backlog=np.mean([x['mean_backlog'] for x in episode]),latency_penalty=sum(x['latency_penalty'] for x in episode),resource_penalty=sum(x['resource_penalty'] for x in episode),churn_penalty=sum(x['churn_penalty'] for x in episode)))
csv('E11O-04_steps.csv',rows);csv('E11O-05_episodes.csv',eps)
a=pd.DataFrame(rows);pivot=a.pivot(index=['run_id','mode','schedule','step'],columns='version',values=['completed','terminal_backlog','physical','ready'])
assert np.allclose(pivot.xs('original',axis=1,level=1),pivot.xs('corrected',axis=1,level=1))
js('E11O-06_tests.json',dict(episodes=len(eps),decisions=len(rows),queue_capacity_resource_unchanged=True,analytic_fixtures=4,scope='Correction numerical wait integration; not real fidelity'))
# D1 interventions: observed replica changes, pre/post not matched causal effects.
p=pd.read_csv(O/'E11C-B01_raw_train_node_completion.csv');ev=[]
for (rid,svc),v in p.groupby(['run_id','service']):
 v=v.sort_values('timestamp');change=v.replicas.diff()
 for idx in np.flatnonzero(change.fillna(0).values):
  t=float(v.iloc[idx].timestamp);before=v[(v.timestamp>=t-90)&(v.timestamp<t)];after=v[(v.timestamp>=t+30)&(v.timestamp<t+120)]
  ev.append(dict(run_id=rid,service=svc,observed_at=t,previous_sample=float(v.iloc[idx-1].timestamp),delta=float(change.iloc[idx]),pre_n=len(before),post_n=len(after),cpu_delta=after.cpu_cores.mean()-before.cpu_cores.mean(),completion_rps_delta=after.client_completion_rps_10s.mean()-before.client_completion_rps_10s.mean(),throttle_delta=after.cpu_throttle_ratio.mean()-before.cpu_throttle_ratio.mean(),classification='observed replica change; descriptive, no matched HOLD'))
csv('E11O-07_D1_observed_changes.csv',ev)
# D2 raw performance windows around verified action timestamps; workload-confounded.
events=pd.read_csv(ROOT/'research/thesis_dynamics_development_v1/d2_action_events.csv');d2=[]
with zipfile.ZipFile(ROOT/'pilot_v2_client_raw.zip') as z:
 for rid,v in events.groupby('run_id'):
  data=z.read(rid+'/client_requests.csv');(O/(rid+'_client_requests.csv')).write_bytes(data);c=pd.read_csv(io.BytesIO(data),low_memory=False)
  for _,e in v.iterrows():
   for label,lo,hi in [('pre',-120,0),('post',120,240)]:
    q=c[(c.t_end>=e.action_epoch+lo)&(c.t_end<e.action_epoch+hi)]
    d2.append(dict(run_id=rid,service=e.service,action_index=e.action_index,delta=e.delta,window=label,n=len(q),rps=len(q)/120,p95_ms=q.latency_ms.quantile(.95),mean_ms=q.latency_ms.mean(),ready_delay_upper=e.converged_snapshot_upper_sec))
csv('E11O-08_D2_raw_recomputed.csv',d2);events.to_csv(O/'E11O-09_D2_lifecycle_derived.csv',index=False)
# D3 paired windows aligned to same observed readiness offset in both arms.
base=ROOT/'artifacts/d3/B7_11001/attempt_20261124T034209Z_1271373';old=json.loads((base/'D3_ACTION_RESPONSE_ANALYSIS.json').read_text());out=[];timings=[];boundary=None
for arm in ['INTERVENTION','MATCHED_HOLD']:
 folder=next(base.glob('*'+arm+'-*'));data=(folder/'client_requests.csv').read_bytes();(O/(arm+'_client_requests.csv')).write_bytes(data);c=pd.read_csv(io.BytesIO(data));anchor=pd.Timestamp(old['runs'][arm]['start_anchor_utc']).timestamp();tele=[json.loads(x) for x in (folder/'telemetry.jsonl').read_text().splitlines()]
 if arm=='INTERVENTION':
  ready=[x for x in tele if x['deployments']['recommendationservice'].get('ready_replicas',0)>=2];boundary=pd.Timestamp(ready[0]['clock']['utc']).timestamp()-anchor
  timings.append(dict(first_observed_ready_offset=boundary,previous_snapshot_offset=max(pd.Timestamp(x['clock']['utc']).timestamp()-anchor for x in tele if pd.Timestamp(x['clock']['utc']).timestamp()-anchor<boundary),provenance='[1] raw telemetry; interval censored'))
  shutil.copy2(folder/'telemetry.jsonl',O/'D3_INTERVENTION_telemetry.jsonl')
 for label,lo,hi in [('pre',0,240),('transition',240,boundary),('post_ready',boundary,600)]:
  q=c[(c.t_start>=anchor+lo)&(c.t_start<anchor+hi)];q=q[q.t_end.notna()&q.censored_at.isna()]
  out.append(dict(arm=arm,window=label,n=len(q),p95=q.latency_ms.quantile(.95),mean=q.latency_ms.mean(),cohort_rate=len(q)/(hi-lo)))
csv('E11O-10_D3_raw_recomputed.csv',out);csv('E11O-11_D3_lifecycle.csv',timings)
df=pd.DataFrame(out).pivot(index='window',columns='arm',values=['p95','mean','cohort_rate']);diff=df.xs('INTERVENTION',axis=1,level=1)-df.xs('MATCHED_HOLD',axis=1,level=1);(diff-diff.loc['pre']).to_csv(O/'E11O-12_D3_DiD.csv')
md('E11O-13_EQUATIONS_VI.md',f'''# Phương trình và đặc tả đề xuất
Giữ Discrete(21), dt điều khiển 30s, tích phân core 10s; cooldown 90s; warmup 180s; horizon 60 quyết định; physical pod budget {g['POD_BUDGET']} kể cả Redis. Không thay reward, GAT–GRU hoặc hyperparameter. Tham số 11 service nằm đầy đủ trong calibration JSON.
Capacity C=min_i((LIMIT_i-IDLE_i)*ready_i/WORK_i), đơn vị client-equivalent/s. A=rate*dt; completed=min(Q+A,C*dt); Q'=max(0,Q+A-completed). CPU_i=min(IDLE_i*ready_i+WORK_i*served,LIMIT_i*ready_i). Resource cost tích phân REQUEST·physical (core-second). UP tăng desired/physical, ready sau START; DOWN giảm desired/ready ngay, physical sau DRAIN. Redis cố định 1. Không coi timer là đo drain thực.
Latency proxy=qos_features·QCOEF + QUEUE_GAIN*1000*Q/C. Original dùng Q đầu khoảng; prototype dùng diện tích Q chính xác chia dt. Đây là sửa bias số học, không phải mô hình p95 request mới. Hàm positive excess QoS vẫn có xấp xỉ khi vượt deadline trong khoảng; cần giữ limitation này.
Reward chính xác:\n```python\n{r.reward_source}\n```\nWeights: SLO={g['SLO_WEIGHT']}, COST={g['COST_WEIGHT']}, CHURN={g['CHURN_WEIGHT']}; BASE_OPS={g['BASE_OPS']}; deadline={g['DEADLINE_MS']} ms. Mean backlog (operations) cộng qos_loss (operations có trọng số excess) sau normalization; không phải deadline miss count thực. Discount .99 chỉ là sensitivity chẩn đoán, không tuyên bố gamma E09.
Observation: giữ candidate 225D=65 operational+40 forecast+120 causal history. Không có định nghĩa E09 đầy đủ trong repo để xác nhận từng feature. Không thay bằng checkpoint lịch sử. Completed RPS không đại diện offered load khi saturation; các feature phải có timestamp, metric age và missing handling, không lấy queue ẩn hoặc tương lai.
''')
md('E11O-14_RECOMMENDATION_VI.md','''# Khuyến nghị cụ thể
Giữ Reduced V4.2 làm mô hình điều khiển tối giản với single queue và Discrete(21). Giữ frozen calibration làm baseline; các fit mới là sensitivity, không tự thay parameters. Global-min là giả thuyết steady-state, không đủ chứng minh frontend/currency bottleneck thực. CPU demand cao hoặc max throughput không chứng minh saturation; phải xem residual và throttling của cả 11 service.
Prototype chỉ sửa cách lấy trung bình queue wait theo thời gian. Bốn nghiệm giải tích và so sánh original/corrected kiểm tra thay đổi latency/reward, đồng thời giữ nguyên completion, backlog, replica/resource dynamics. Chưa promote prototype thành production: không có dữ liệu đủ để khẳng định proxy latency mới gần p95 thực hơn.
Giữ ba quần thể pending/ready/terminating; không thêm request-stage Digital Twin, per-service queue hay tham số fan-out chưa nhận dạng. Giữ cooldown và objective để tách tác động của phương trình. Chi phí physical và minimum-relative normalization có thể khuyến khích DOWN khi SLO proxy dưới deadline; startup và sequential 30s làm UP hai bottleneck chậm hơn, trong khi DOWN mất capacity ngay. Điều này là cơ chế ứng viên, không kết luận duy nhất về chu kỳ 180s.
Lịch cycle180/UP/HOLD ở đây cố định trước, không train, không oracle. So sánh theo cùng trace/reset; 80 episode là repeated counterfactual trên 4 trace, không 80 mẫu độc lập. Báo terminal backlog riêng vì reward không thu đủ future liability sau truncation. Không sửa reward để che chu kỳ. D1 pre/post và D2 là descriptive với tải thay đổi; D3 n=1 matched pair không đủ CI nhân quả.
Đặc tả cho lần train tiếp theo: baseline exact source cùng calibration, Discrete(21), pending/ready/terminating, dt=30s, cooldown=90s, budget=18, reward giữ nguyên, 225D chỉ khi contract causal hoàn chỉnh. Trước train cần quyết định khóa original hay quadrature prototype bằng bảng counterfactual và latency sensitivity; không cần thêm train PPO để ra quyết định này. Không dùng historical checkpoint thay E07–E09. Các kết quả supervisor giữ nhãn external; nhánh joint đã bỏ khỏi đề xuất.
''')
md('E11O-15_LIMITATIONS_VI.md','Không SSH/cluster/API hoặc tải thật trong nhiệm vụ này. Không sealed TEST. D1 phản ánh raw CPU app, không sidecar tổng; throughput dùng completion 10s, có mismatch telemetry window. Throttling ratio là số đo cgroup đã tổng hợp, không suy từ CPU/limit. D2 lifecycle là artifact derived còn cần đối chiếu snapshot raw để có ACK→Ready; D3 Ready snapshot chỉ cho interval, không đồng nhất Available. Không có proof thực nghiệm saturation, drain/inflight hoặc startup đồng thời cho mọi service. Causal effect không nhận dạng bằng before/after khi workload thay đổi. Không đủ dữ liệu để chọn dependency-aware queue phức tạp. Các hạn chế không bị đổi thành giá trị 0.')
csv('TASK_COMPLETION_MATRIX.csv',[dict(task=i,status=s,evidence=e) for i,s,e in [(1,'PARTIAL_SUPPORT','B01-B04: 11-service fits reused; empirical saturation not identified'),(2,'DONE_AND_VERIFIED','01,03,04,13: equations and quadrature'),(3,'PARTIAL_SUPPORT','07-12: raw recomputation; no causal generalization'),(4,'DONE_AND_VERIFIED','04-06: fixed trajectories, reward decomposition'),(5,'DONE','14: minimum specification with limitations'),(6,'DONE_AND_VERIFIED','03-06: isolated numerical correction'),(7,'PARTIAL_SUPPORT','raw D1/D2/D3 exported; lifecycle gaps explicit'),(8,'DONE','13-15: exact candidate specification, no training')]])
shutil.copy2(__file__,O/'e11_offline.py')
md('README_VI.md','Đọc 14_RECOMMENDATION và 13_EQUATIONS. [1] raw measurements; [2] fits/derived effects; [4] Reduced V4.2 trajectories; [5] analytic fixtures; [7] external supervisor. Không gộp provenance. portable_runtime.py nạp core không cần checkpoint. exact_core.py và corrected_core.py cùng calibration/constants/events đủ tái dựng trajectory; e11_offline.py là script xây gói trong checkout nguồn. Không chạy e11_completion.py cũ vì chứa joint tests đã dừng. Dữ liệu CPU fit mới chỉ diagnostic. Gói không chứa key, kubeconfig, TEST hoặc model binary.')
manifest={str(p.relative_to(O)):hashlib.sha256(p.read_bytes()).hexdigest() for p in O.rglob('*') if p.is_file() and p.name!='SHA256_MANIFEST.json'};js('SHA256_MANIFEST.json',manifest)
zpath=ROOT/'E11_OFFLINE_ENVIRONMENT_COMPLETION.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
 for p in O.rglob('*'):
  if p.is_file():z.write(p,p.relative_to(O))
with zipfile.ZipFile(zpath) as z,tempfile.TemporaryDirectory() as tmp:
 assert z.testzip() is None;assert all('..' not in Path(n).parts and not Path(n).is_absolute() for n in z.namelist());z.extractall(tmp);assert all(hashlib.sha256((Path(tmp)/k).read_bytes()).hexdigest()==v for k,v in manifest.items())
print(json.dumps(dict(episodes=len(eps),decisions=len(rows),D1_events=len(ev),D2_windows=len(d2),zip_verified=True)))
