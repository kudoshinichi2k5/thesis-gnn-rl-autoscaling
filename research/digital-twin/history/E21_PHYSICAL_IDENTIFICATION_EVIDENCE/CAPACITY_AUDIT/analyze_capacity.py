"""E21: phân tích ảnh hưởng từ bằng chứng E16 đã có, không refit lặp lại."""
from pathlib import Path
import json,hashlib,shutil
import pandas as pd,numpy as np
O=Path(__file__).resolve().parent;R=O.parents[1]
src=R/'E16_P0_EVIDENCE';p=pd.read_csv(src/'capacity_identifiability.csv')
rows=[]
for _,s in p.iterrows():
 for v in json.loads(s.loro_details_json):
  rows.append(dict(service=s.service,scenario='leave_one_out_'+v['run_id'],omitted_run=v['run_id'],idle=v['idle'],work=v['work'],capacity=v['capacity_per_replica'],heldout_cpu_mae=v['cpu_mae'],baseline_capacity=s.original_capacity_per_replica,capacity_relative_change=v['capacity_per_replica']/s.original_capacity_per_replica-1,baseline_fit_mae=s.fit_cpu_mae_cores,raw_condition=s.raw_condition,scaled_condition=s.scaled_condition,provenance='[2] E16 derived real; CPU-limit extrapolation'))
d=pd.DataFrame(rows);d.to_csv(O/'E21-C01_loo_parameters.csv',index=False)
extra=[]
for _,s in p.iterrows():
 for name,capacity,idle,work in [('original',s.original_capacity_per_replica,s.original_idle,s.original_work),('refit',s.refit_capacity_per_replica,s.reproduced_idle,s.reproduced_work)]:
  extra.append(dict(service=s.service,scenario=name,omitted_run='',idle=idle,work=work,capacity=capacity,baseline_capacity=s.original_capacity_per_replica,capacity_relative_change=capacity/s.original_capacity_per_replica-1,provenance='[2] E16 reconstruction; exact E19 scenario registration unavailable'))
ensemble=pd.concat([d,pd.DataFrame(extra)],ignore_index=True);ensemble.to_csv(O/'E21-C07_nine_reconstructed_parameters.csv',index=False)
configs=[]
for scenario,v in ensemble.groupby('scenario'):
 vals=v.set_index('service').capacity.to_dict()
 for f,c in [(1,1),(2,1),(1,2),(2,2)]:
  caps={s:cap*(f if s=='frontend' else c if s=='currencyservice' else 1) for s,cap in vals.items()}
  configs.append(dict(scenario=scenario,frontend=f,currencyservice=c,global_capacity=min(caps.values()),bottleneck=min(caps,key=caps.get),provenance='[4] static simulator assumption; other services one replica'))
q=pd.DataFrame(configs);q.to_csv(O/'E21-C02_factorial_static.csv',index=False)
interaction=[]
for scenario,v in q.groupby('scenario'):
 v=v.set_index(['frontend','currencyservice']).global_capacity
 interaction.append(dict(scenario=scenario,gain_frontend=v[2,1]-v[1,1],gain_currency=v[1,2]-v[1,1],interaction=v[2,2]-v[2,1]-v[1,2]+v[1,1]))
pd.DataFrame(interaction).to_csv(O/'E21-C03_complementarity.csv',index=False)
summary=d.groupby('service').agg(min_relative=('capacity_relative_change','min'),max_relative=('capacity_relative_change','max'),max_heldout_mae=('heldout_cpu_mae','max'),mean_heldout_mae=('heldout_cpu_mae','mean')).reset_index();summary.to_csv(O/'E21-C04_influence_summary.csv',index=False)
target=d[d.omitted_run=='37bac30acf5e38fa82af'];target.to_csv(O/'E21-C05_37bac.csv',index=False)
for name in ['capacity_identifiability.csv','saturation_evidence.csv','demand_measurement_audit.csv','metric_inventory.csv']:
 shutil.copy2(src/name,O/('prior_'+name))
sat=pd.read_csv(src/'saturation_evidence.csv');sat.groupby('service')[['stable_proxy_rows','near_limit_ge_90pct','throttle_positive']].sum().to_csv(O/'E21-C06_saturation_totals.csv')
cal=json.loads((R/'E11_OFFLINE_ENVIRONMENT_COMPLETION/E11O-01_calibration.json').read_text())
overlap=set(cal['fit_trace_hashes'])&set(cal['dev_trace_hashes'])
report=f'''# E21 — capacity, ensemble và nhận dạng

Tái sử dụng fit E16-P0 thay vì refit cùng dữ liệu. E21-C01 trích và kiểm tra 77 tổ hợp 11 service × 7 leave-one-run-out. Theo dòng 18 báo cáo E16-P0, chín nhãn là original + refit + 7 LOO. E21-C07 tái dựng 99 hàng của cả chín nhãn; original và refit gần trùng về số học, không phải hai mẫu capacity độc lập. Nguồn scenario đăng ký E19 không có để đối chiếu trực tiếp: đây là reconstruction E16, không khẳng định đã xác minh identity/hashes hay sampling runtime E19. Uniform trên nhãn original/refit trùng nhau sẽ tăng trọng lượng gần nominal so với uniform trên các cấu hình số học khác biệt.

Trace overlap: {len(overlap)} hash development cũng xuất hiện trong fit; bốn development runs không phải independent trace holdout. LOO là bỏ execution, không tự động bỏ toàn bộ trace realization chung. Uniform sampling chỉ có thể gọi là sensitivity assumption, không phải posterior empirical probability. Không loại scenario 37bac hay đổi trọng số để làm PPO tốt hơn.

Global-min factorial được tính tĩnh cho cả chín nhãn (36 cấu hình), giữ chín service khác ở một replica. C01–C03 là kết quả công thức mô phỏng, không phải factorial đo thật. Khi frontend và currency đều gần minimum, tăng riêng một service nhanh chóng chuyển bottleneck sang service kia; interaction dương phát sinh từ phép min dù hệ thống thật có thể có conditional routing hoặc shared-resource contention. C03 định lượng complementarity nhưng không xác nhận vật lý.

CPU fit dùng demand theo successful client completion, không offered demand; khi backlog tăng, completion có thể bị censor bởi capacity. Extrapolate CPU limit / slope thành capacity cần giả định CPU-bound, workload mix cố định, linearity và không bottleneck khác. Các giả định đó chưa được nhận dạng bằng sweep tải và replica factorial. Throttled-period ratio không phải phần CPU bị mất; CPU utilization thấp không loại trừ burst throttling. Redis không có Jaeger HTTP server population tương đương các service HTTP.

Các tổng near-limit C06 là snapshot proxy có cùng-bin client association; không chứng minh plateau steady state. Maximum observed throughput không phải capacity. Startup/drain hoặc changing offered workload có thể làm pre/post effect không nhân quả. Giá trị CPU limit trong calibration có service thấp hơn manifest limit do historical estimator; cần giữ phân biệt effective fitted capacity với Kubernetes configured resource ceiling.

Không có correction vật lý đủ căn cứ để promote từ dữ liệu này. Quyết định: capacity physical fidelity NO_GO; ensemble dùng như sensitivity có điều kiện, không empirical sampling GO. Blocker nhỏ nhất: nguồn exact nine-scenario calibration và matched starts/completions/resource factorial trên trace khớp, với ít nhất hai mức tải để phân biệt dưới/ngưỡng saturation. Không cần PPO training để giải quyết.
'''
(O/'REPORT_CAPACITY_VI.md').write_text(report,encoding='utf-8')
manifest={str(x.relative_to(R)):hashlib.sha256(x.read_bytes()).hexdigest() for x in [src/'capacity_identifiability.csv',src/'saturation_evidence.csv',src/'demand_measurement_audit.csv']}
(O/'source_hashes.json').write_text(json.dumps(manifest,indent=2))
assert len(d)==77 and len(q)==36 and len(target)==11 and len(ensemble)==99
print(json.dumps(dict(loo_rows=len(d),static_factorial_rows=len(q),trace_overlap=len(overlap),target_frontend=float(target[target.service=='frontend'].capacity.iloc[0]),target_currency=float(target[target.service=='currencyservice'].capacity.iloc[0]))))
