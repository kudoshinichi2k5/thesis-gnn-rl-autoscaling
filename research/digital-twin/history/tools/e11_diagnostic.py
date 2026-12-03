"""E11: diagnostic offline, không huấn luyện, không truy cập cluster/TEST."""
import ast, csv, hashlib, itertools, json, shutil, sys, time, zipfile
from pathlib import Path
from collections import Counter
import numpy as np
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'research/digital-twin/history/E11_ENVIRONMENT_STRUCTURAL_EVIDENCE'
names=['04_DATA_AND_SOURCE_INVENTORY','05_RAW_MEASUREMENT_EVIDENCE','06_CAPACITY_AND_CPU_DEMAND','07_BOTTLENECK_AND_DEPENDENCIES','08_TRANSITION_DYNAMICS','09_FULL_JOINT_ACTION_SPACE','10_MATHEMATICAL_VERIFICATION','11_REWARD_AND_OBJECTIVE','12_OBSERVATION_AND_DEPLOYMENT','13_REAL_INTERVENTION_ANALYSIS','14_LITERATURE_EVIDENCE','15_CLUSTER_PREFLIGHT','16_FINAL_ENVIRONMENT_SPECIFICATION','17_REPRODUCIBLE_SOURCE','18_TEST_RESULTS','19_REMAINING_BLOCKERS']
for name in names:(OUT/name).mkdir(parents=True,exist_ok=True)
def save(p,v): (OUT/p).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def md(p,v): (OUT/p).write_text(v,encoding='utf-8')
def table(p,rows):
    if not rows:return
    with (OUT/p).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
matrix=[]
def checkpoint(ws,note,status='PARTIAL'):
    matrix.append(dict(workstream=ws,status=status,evidence_id='E11-'+ws+'01',note=note));table('03_TASK_COMPLETION_MATRIX.csv',matrix)
cal=json.loads((ROOT/'artifacts/handoffs/v42/V42_SHADOW_HANDOFF/reduced_calibration.json').read_text())
services=cal['policy_representation']['all_services'];controlled=cal['policy_representation']['service_order']
nb=ROOT/'notebooks/rl/GATGRU10X3_PPO_V42_MIXED_INITIAL_SINGLE_SEED.ipynb'
tree=ast.parse(''.join(json.loads(nb.read_text(encoding='utf-8'))['cells'][13]['source']))
md('17_REPRODUCIBLE_SOURCE/exact_core.py','\n\n'.join(ast.unparse(n) for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef))))
inventory=[]
for p in [nb,ROOT/'artifacts/handoffs/v42/V42_SHADOW_HANDOFF/reduced_calibration.json',ROOT/'artifacts/V42_TARGETED_FRONTEND_VALIDATION/predire.py']:
    inventory.append(dict(path=str(p.relative_to(ROOT)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),provenance='[4] Reduced V4.2 sim'))
table('04_DATA_AND_SOURCE_INVENTORY/sources.csv',inventory)
# Chỉ đọc panel có nhãn split; không duyệt hay mở payload TEST.
panel=ROOT/'research/thesis_dynamics_development_v1/d1_expanded_state_action_10s.csv'
import pandas as pd
d=pd.read_csv(panel,low_memory=False)
splitcol=next((x for x in d if x=='split'),None)
if splitcol:
    assert not d[splitcol].astype(str).str.lower().eq('test').any()
d=d[d.execution_id.isin(cal['fit_ids']+cal['development_ids'])].copy()
d['provenance']='[2] Derived real';d.to_csv(OUT/'05_RAW_MEASUREMENT_EVIDENCE/d1_allowed_panel.csv',index=False)
table('05_RAW_MEASUREMENT_EVIDENCE/run_counts.csv',[dict(run_id=k,rows=len(v),role='fit' if k in cal['fit_ids'] else 'development',provenance='[2] Derived real') for k,v in d.groupby('execution_id')])
checkpoint('A',f'Đã xuất {len(d)} hàng D1 thuộc allowlist; chưa tái dựng toàn bộ D0/D2/D3 từ raw.')
capacity=[]
for i,s in enumerate(services):
    idle,work=cal['cpu'][i];cap=(cal['capacity'][i]-idle)/work if work>1e-12 else None
    capacity.append(dict(service=s,idle_core_per_replica=idle,work_core_per_client_ops_s=work,capacity_client_ops_s_per_replica=cap,cpu_request=cal['request'][i],startup_s=cal['start'][i],drain_s=cal['drain'][i],classification='model-estimated',provenance='[4] Reduced V4.2 sim'))
table('06_CAPACITY_AND_CPU_DEMAND/parameters.csv',capacity)
checkpoint('B','Xuất tham số cả 11 service; chưa refit CPU từ raw, chưa có chứng minh saturation.')
ordered=sorted(capacity,key=lambda x:x['capacity_client_ops_s_per_replica'] or float('inf'))
table('07_BOTTLENECK_AND_DEPENDENCIES/minimum_replica_ranking.csv',[dict(rank=i+1,**v) for i,v in enumerate(ordered)])
md('07_BOTTLENECK_AND_DEPENDENCIES/E11-C01.md','Global-min là giới hạn thông lượng ổn định nếu mỗi operation có work cố định tại mọi service. Nó không đủ xác định transient queue, parallel fan-out, conditional paths hay tail latency. WORK ở đây là CPU demand trên client-equivalent throughput; không được chia thêm lần nữa bằng service RPS. Redis vẫn tham gia min dù không scale. Ranking ở file CSV là mô hình, không phải bottleneck quan sát thực.')
checkpoint('C','Đã xếp hạng 11 service tại minimum; chưa xác nhận bottleneck migration thực.')
src=ROOT/'artifacts/V42_ENV_CONTROL_VALIDATION/raw/startup_fit_intervals_d1_train.csv'
if src.exists():shutil.copy2(src,OUT/'08_TRANSITION_DYNAMICS/startup_intervals_derived_real.csv')
md('08_TRANSITION_DYNAMICS/E11-D01.md','[4] UP tăng desired/physical ngay, ready sau START; DOWN giảm desired/ready ngay, physical sau DRAIN. Đây là ba quần thể vật lý với timer, không chỉ hai trạng thái. Pending=desired-ready; terminating=physical-desired. Cost dùng physical, capacity dùng ready. Concurrent timers có trong core nhưng chưa có xác nhận contention startup hoặc drain thực. Giữ tối thiểu pending/ready/terminating; không cấp tín dụng DOWN trước khi kết thúc drain. Cooldown 90s và quyết định 30s tạo ba tick; tính hợp lệ này không chứng minh tối ưu thực nghiệm.')
checkpoint('D','Đã trích timing cũ và semantics; chưa tái dựng API/Pod events độc lập.')
actions=np.array(list(itertools.product((-1,0,1),repeat=10)),dtype=np.int8)
assert len(actions)==59049
rows=[];start=time.perf_counter()
for state in ('minimum','one_slot','full','pending','terminating','mixed_cooldown','asymmetric_resource'):
    desired=np.ones(10,dtype=int);ready=desired.copy();physical=desired.copy();cool=np.zeros(10,dtype=bool)
    if state in ('one_slot','full','terminating'):desired[0]=ready[0]=physical[0]=7 if state=='one_slot' else 8
    if state=='pending':desired[0]=physical[0]=2
    if state=='terminating':desired[0]=ready[0]=7
    if state=='mixed_cooldown':cool[::2]=True
    up=(actions==1);down=(actions==-1);change=(actions!=0)
    reasons={'minimum':((desired+actions)<1).any(axis=1),'transition':(change & ((desired!=ready)|(physical!=desired))).any(axis=1),'cooldown':(change&cool).any(axis=1),'physical_budget':physical.sum()+1+up.sum(axis=1)>cal['pod_budget']}
    # Fixture riêng: chi phí bất đối xứng; không gọi đây là dung lượng cluster đã đo.
    weights=np.arange(1,11)/10
    reasons['synthetic_cpu_budget']=((up*weights).sum(axis=1)>1.0) if state=='asymmetric_resource' else np.zeros(len(actions),bool)
    feasible=~np.logical_or.reduce(list(reasons.values()))
    for k in range(11):
        selected=change.sum(axis=1)==k
        rows.append(dict(state=state,cardinality=k,total=int(selected.sum()),feasible=int((selected&feasible).sum()),rejected=int((selected&~feasible).sum()),**{r:int((selected&v).sum()) for r,v in reasons.items()},provenance='[5] Synthetic fixture'))
    assert feasible[np.all(actions==0,axis=1)][0]
    assert np.all(physical.sum()+1+up[feasible].sum(axis=1)<=cal['pod_budget'])
table('09_FULL_JOINT_ACTION_SPACE/enumeration.csv',rows)
save('18_TEST_RESULTS/enumeration.json',dict(vectors_per_state=59049,states=7,evaluations=59049*7,seconds=time.perf_counter()-start,invariants='HOLD hợp lệ; mọi vector được nhận nằm trong physical pod budget',scope='Validator đề xuất; chưa đối chiếu transaction runtime, placement hoặc memory cluster'))
md('09_FULL_JOINT_ACTION_SPACE/E11-E01.md','Không giới hạn hai service. Discrete(21) chỉ biểu diễn HOLD hoặc một thay đổi; Discrete(59049) biểu diễn mọi vector nhưng mask lớn. MultiDiscrete có 30 logits nhưng mask độc lập không bảo đảm tổng ngân sách. Khuyến nghị autoregressive với ngân sách còn lại và mask điều kiện, sau đó kiểm tra toàn vector trước commit; thứ tự policy phải được đánh giá bias. Fixture exhaustive này kiểm tra validator đề xuất, không xác nhận phần mềm joint PPO. Không được dùng desired tổng thay physical tổng: tại ngân sách 18, DOWN+UP chưa có chỗ cho UP. CPU/memory, placement, partial API execution còn thiếu; Kubernetes không có transaction nguyên tử nhiều Deployment. Cần intent ledger, ACK từng service, reconcile và trạng thái partial/uncertain.')
checkpoint('E','Đã duyệt 413343 tổ hợp trạng thái/action; runtime atomic, placement và hồi quy chưa hoàn tất.')
env=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ReducedPPOEnv')
md('11_REWARD_AND_OBJECTIVE/exact_environment.py',ast.unparse(env))
md('10_MATHEMATICAL_VERIFICATION/E11-F01.md','Core có assert arrived-done-backlog và ready<=desired<=physical. Capacity chỉ ready; cost physical. Latency là surrogate đầu tiểu khoảng, không phải phân vị request. Chưa chạy trajectories mới: assert có trong source không tương đương kiểm thử PASS. Cần kiểm tra truncation/tail, reset và ranh giới timer bằng runtime chính xác.')
checkpoint('F','Đã trích phương trình nguồn; chưa thực thi trajectory invariants.')
md('11_REWARD_AND_OBJECTIVE/E11-G01.md','Giữ nguyên objective. Reward chính xác nằm trong exact_environment.py. [7] E10 do người dùng cung cấp: 73/160 cửa sổ HOLD tốt hơn, 15/16 Pareto cải thiện khi gộp action; không phải kết quả chạy lại E11. Đây là bằng chứng serialization đáng nghi, không xác nhận joint fidelity. Chưa thực hiện decomposition/search mới; không khẳng định nguyên nhân duy nhất của chu kỳ 180s.')
checkpoint('G','Trích reward; decomposition và finite-horizon search chưa chạy.')
md('12_OBSERVATION_AND_DEPLOYMENT/E11-H01.md','[7] Candidate 225D=65 operational+40 forecast+120 history; giữ candidate, không promote 227D. Cần ánh xạ từng feature sang metric với timestamp/age/missing flag. Offered arrivals phải có counter tại nguồn phát/ingress; completion đo riêng. Completed throughput không nhận dạng offered demand khi bão hòa. Không đưa backlog nội bộ simulator hoặc future oracle vào observation triển khai. Chưa chứng minh đầy đủ 225 feature.')
checkpoint('H','Đã ghi hợp đồng tối thiểu; chưa kiểm toán từng feature.')
shutil.copy2(ROOT/'artifacts/V42_TARGETED_FRONTEND_VALIDATION/effects.csv',OUT/'13_REAL_INTERVENTION_ANALYSIS/frontend_SIM_ONLY_effects.csv')
md('13_REAL_INTERVENTION_ANALYSIS/E11-I01.md','Bảng frontend được tạo bởi predire.py trích ReducedCore: provenance [4], không phải số đo thực. Không dùng để xác nhận capacity frontend. Báo cáo lịch sử [2] B7_11001 chỉ một matched recommendationservice UP/HOLD; không đủ xác nhận simultaneous hoặc DOWN. Chưa tính lại DiD từ client rows nên chưa báo estimate mới.')
checkpoint('I','Đã xác minh nguồn frontend là mô phỏng; raw DiD chưa tái tính.')
md('14_LITERATURE_EVIDENCE/E11-J01.md','Nguồn đã tra cứu: FIRM https://www.usenix.org/conference/osdi20/presentation/qiu dùng telemetry để định vị contention và điều chỉnh tài nguyên; không xác nhận global-min V4.2. Sinan https://doi.org/10.1145/3445814.3446693 xét phụ thuộc microservice và queueing; cần đối chiếu transient thay vì chỉ capacity ổn định. Gym-HPA https://github.com/jpedro1992/gym-hpa là môi trường RL autoscaling; sự tồn tại framework không chứng minh fidelity. Chưa hoàn tất đối chiếu state/action/startup và nhóm branching/masked/sim-to-real.')
checkpoint('J','Đã xác minh ba nguồn; tổng quan yêu cầu còn thiếu.')
md('15_CLUSTER_PREFLIGHT/E11-K01.md','[6] Chưa kết nối cluster. Không dùng context mặc định: ghi nhận lịch sử context thuộc AKS dự án khác, chưa xác minh hiện tại. Sau khi exhaust repo và xác minh đúng thesis context/namespace mới đọc deployments, pods, HPA, nodes allocatable, events và metrics. Không coi pod budget 18 mô hình là capacity cluster.')
md('15_CLUSTER_PREFLIGHT/MATCHED_PROTOCOL_VI.md','[6] Dự thảo, chưa được phép chạy. Chọn trace TRAIN/diagnostic đã khóa, load gần vùng nghi saturation nhưng trong safety envelope được duyệt; cùng initial vector, seed, trace hash, warmup và duration. Block frontend/currency: HOLD, F-UP, C-UP, F→C cách 30s, C→F cách 30s, joint F+C; thêm một downstream đối chứng để kiểm tra global-min. Tối thiểu hai trace độc lập và hoán đổi thứ tự arm, không coi bins là replicate. Block DOWN và mixed UP/DOWN phải có initial >=2 và budget physical hợp lệ; chạy riêng để đo drain. Phủ isolated UP/DOWN cho các service còn thiếu trước tuyên bố fidelity cả 10; không giới hạn action space ở hai service. Ghi offered/start/completed/error/timeout/inflight, Pod UID, ACK/Ready/Available/deletion, throttling, requests và placement. Chia pre/startup/post-ready/steady theo events thực; paired DiD theo trace, bootstrap theo block khi đủ n. Khóa stopping, restoration và clock uncertainty trước đo. Cần phê duyệt rõ cluster, namespace, manifest, ngân sách tải và khôi phục trước mọi mutation hoặc phát tải.')
checkpoint('K','Chưa exhaust toàn bộ dữ liệu; chưa chạy preflight live.', 'BLOCKED')
decision='''# Quyết định E11 — NO_GO cho joint-action PPO cuối cùng

Đây là checkpoint PARTIAL, không phải hoàn thành toàn bộ mission. Không sửa gate, reward, predictor hoặc simulator; không huấn luyện, không phát tải, không truy cập payload sealed TEST.

E11-E01 đã duyệt 59.049 vector trên 7 trạng thái (413.343 lượt) bằng validator fixture đề xuất. Đây không phải kiểm thử transaction ReducedCore hoặc bằng chứng cluster. Budget mô hình hiện là 18 gồm Redis; không nhập nhầm budget 17 từ nghiên cứu cũ. E11-B01 xuất 11 bộ tham số model-estimated; chưa có empirical saturation được chứng minh. E11-I01 xác nhận frontend effects là mô phỏng.

Global-min có thể giữ làm baseline giả thuyết; chưa đủ bằng chứng để chọn làm mô hình nhân quả cuối. Giữ ba quần thể pending/ready/terminating, tính cost và ngân sách bằng physical, không tái dùng tài nguyên DOWN trước drain. Joint proposal phải kiểm tra toàn vector, CPU/memory/placement và trạng thái partial execution; independent masks không đủ.

Verdict: toán học PARTIAL_SUPPORT; phần mềm PARTIAL_SUPPORT; sim-only training NO_GO trong mission này; observation deployment BLOCKED; real action-response fidelity NO_GO; joint-action readiness NO_GO; active cluster deployment NO_GO. NO_GO là chưa đủ căn cứ triển khai cuối, không phải phủ nhận tiềm năng joint action.

Việc tối thiểu còn lại: hoàn tất raw D0–D3 inventory/refit TRAIN và DiD; chạy exact-core trajectories cùng regression atomic/permutation; kiểm chứng memory/placement và lifecycle thực; hoàn tất observation 225D; đăng ký matched protocol rồi xin phép chạy. E05–E10 chỉ là nguồn [7] người dùng cung cấp, không tái xác minh bên ngoài.
'''
md('01_EXECUTIVE_DECISION_VI.md',decision)
md('16_FINAL_ENVIRONMENT_SPECIFICATION/DECISION_VI.md',decision)
checkpoint('L','Quyết định thận trọng đã ghi; chưa hoàn tất scoring 8 tiêu chí.')
md('00_READ_ME_FIRST.md','E11 checkpoint PARTIAL. Đọc 01_EXECUTIVE_DECISION_VI.md và 03_TASK_COMPLETION_MATRIX.csv. Nhãn: [1] raw real; [2] derived real; [3] historical sim; [4] Reduced V4.2; [5] fixture; [6] kế hoạch; [7] E05–E10 do người dùng cung cấp. Không diễn giải kết quả fixture thành fidelity thực. Gói trong repo vì đây là writable root được cấp. Script tái chạy cần checkout nguồn và numpy/pandas.')
md('02_RESEARCH_CONTEXT_VI.md','[7] E09 thất bại ổn định; E10 replay 64 episode, HOLD cải thiện 73/160 windows; gộp cải thiện 15/16 Pareto, backlog trung bình giảm 18,69%. Giữ GAT–GRU frozen và 225D candidate. Không dùng các số này làm kết quả đo E11.')
md('19_REMAINING_BLOCKERS/BLOCKERS_VI.md','Xem từng PARTIAL/BLOCKED trong matrix. Chưa hoàn tất raw reconstruction, refit CPU, action DiD, trajectory/reward search, 225D feature map, literature matrix và verified thesis context. Không báo DONE cho toàn workstream.')
md('20_NEXT_EXECUTABLE_ACTION.md','Tiếp tục offline: thực thi exact ReducedCore từ source đã hash trên TRAIN allowlist, hoàn tất raw reconstruction/CPU refit/DiD và atomic regression. Không cần cấp phép cluster cho các bước này. Chỉ xin phê duyệt mutation/load sau khi protocol và preflight có bằng chứng đầy đủ.')
shutil.copy2(__file__,OUT/'17_REPRODUCIBLE_SOURCE/e11_diagnostic.py')
manifest={str(p.relative_to(OUT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.rglob('*') if p.is_file() and p.name!='SHA256_MANIFEST.json'}
save('SHA256_MANIFEST.json',manifest)
zpath=ROOT/'artifacts/handoffs/digital-twin/E11_ENVIRONMENT_STRUCTURAL_EVIDENCE.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
    for p in OUT.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(OUT))
with zipfile.ZipFile(zpath) as z:
    assert z.testzip() is None
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in z.namelist())
        z.extractall(tmp)
        assert all(hashlib.sha256((Path(tmp)/k).read_bytes()).hexdigest()==v for k,v in manifest.items())
print(json.dumps(dict(status='PARTIAL',rows=len(d),enumerated=413343,files=len(manifest),zip_verified=True,zip=str(zpath)),ensure_ascii=False))
