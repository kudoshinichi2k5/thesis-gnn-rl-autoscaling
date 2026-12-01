from pathlib import Path
import numpy as np,pandas as pd
O=Path(__file__).resolve().parent
p=pd.read_csv(O/'E11C-B01_raw_train_node_completion.csv')
def csv(n,x):pd.DataFrame(x).to_csv(O/n,index=False)
def md(n,x):(O/n).write_text(x,encoding='utf-8')
def nnls(X,y):
 candidates=[np.maximum(np.linalg.lstsq(X,y,rcond=None)[0],0),np.zeros(2)]
 for i in range(2):
  c=np.zeros(2);c[i]=max(0,float(X[:,i]@y)/max(float(X[:,i]@X[:,i]),1e-30));candidates.append(c)
 best=min(candidates,key=lambda c:np.sum((X@c-y)**2));return best,np.linalg.norm(X@best-y)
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
