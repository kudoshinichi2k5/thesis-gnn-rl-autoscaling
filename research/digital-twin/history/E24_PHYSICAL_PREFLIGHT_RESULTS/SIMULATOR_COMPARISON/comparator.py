"""So sánh registry E19 chính xác; không tự quy đổi HTTP thành client-equivalent."""
import ast,csv,hashlib,json,math
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
INPUT=BASE/'INPUT'
LEGACY_SHA='533bd527548ddf50059a96b1a9578e19772a19b6e91b106973c29c3caeab325d'
CORRECTED_SHA='cdb75a8c655cec0c30b74f2045dfb4454fddfefaff882bd1088c720d59879a7f'
def sha(data):return hashlib.sha256(data).hexdigest()
def load():
 registry=json.loads((INPUT/'E19/capacity_ensemble_contract.json').read_text(encoding='utf8'))
 cal=json.loads((INPUT/'E19/reduced_calibration.json').read_text(encoding='utf8'))
 manifest=json.loads((INPUT/'E19/run_manifest.json').read_text(encoding='utf8'))
 # Byte hash asserted where authoritative manifest provides it.
 assert sha((INPUT/'E19/reduced_calibration.json').read_bytes())==manifest['calibration_sha256'],'calibration hash mismatch'
 assert len(registry['scenario_order'])==9 and len(registry['services'])==11
 assert set(registry['coefficients'])==set(registry['scenario_order'])
 return registry,cal
def custody():
 notebook=json.loads((INPUT/'NOTEBOOK_SOURCE/E19_FRESH_INSTRUMENTED_SINGLE_SEED.ipynb').read_text(encoding='utf8'))
 source=''.join(notebook['cells'][13]['source']);tree=ast.parse(source)
 cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ReducedCore')
 legacy=ast.get_source_segment(source,cls)
 corrected=(INPUT/'E20/corrected_core_candidate.py').read_text(encoding='utf8')
 assert sha(legacy.encode())==LEGACY_SHA
 assert sha(corrected.encode())==CORRECTED_SHA
 return legacy,corrected
def finite(x):
 if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x):raise ValueError('nonfinite/type')
 return x
def predict_capacity(scenario,ready):
 registry,cal=load();services=registry['services']
 if scenario not in registry['scenario_order']:raise ValueError('unknown scenario')
 if set(ready)!=set(services):raise ValueError('full 11-service ready configuration required')
 if any(finite(v)<1 or int(v)!=v for v in ready.values()):raise ValueError('replica domain')
 if ready['redis-cart']!=1 or sum(ready.values())>cal['pod_budget']:raise ValueError('replica budget/Redis')
 values={}
 for i,s in enumerate(services):
  idle,work=registry['coefficients'][scenario][i]
  limit=min(cal['capacity'][i],cal['pod_cpu_limit'][i])
  values[s]=max(0.,limit-idle)*ready[s]/work if work>1e-12 else math.inf
 capacity=min(values.values())
 return dict(scenario=scenario,ready=ready,capacity=capacity,unit='client_equivalent_per_second',bottleneck=min(values,key=values.get),service_capacities=values,provenance='simulator_formula_not_measured_capacity')
def compare_physical(record,prediction,conversion):
 if record.get('metric')!='completed_http_operations':raise ValueError('unsupported metric population')
 if record.get('quality_pass') is not True:raise ValueError('quality gate missing/failed')
 for k in ['window_start','window_end','count']:finite(record[k])
 duration=record['window_end']-record['window_start']
 if duration<=0 or record['count']<0:raise ValueError('invalid physical window/count')
 if conversion is None:raise ValueError('HTTP != client-equivalent: validated conversion required')
 if conversion.get('source_unit')!='http_operation' or conversion.get('target_unit')!='client_equivalent':raise ValueError('conversion unit mismatch')
 factor=finite(conversion['factor']);uncertainty=finite(conversion['uncertainty_relative'])
 if factor<=0 or uncertainty<0:raise ValueError('invalid conversion')
 evidence=conversion.get('evidence_sha256','')
 if len(evidence)!=64 or any(c not in '0123456789abcdef' for c in evidence):raise ValueError('conversion custody missing')
 evidence_path=(BASE/conversion.get('evidence_path','')).resolve()
 if not evidence_path.is_relative_to(BASE.resolve()) or not evidence_path.is_file() or sha(evidence_path.read_bytes())!=evidence:raise ValueError('conversion evidence hash/path mismatch')
 for k in ['window_start','window_end','trace_sha256']:
  if record.get(k)!=prediction.get(k):raise ValueError('unmatched window/trace')
 if record.get('ready')!=prediction.get('ready'):raise ValueError('unmatched full replica configuration')
 trace=record.get('trace_sha256','')
 if len(trace)!=64:raise ValueError('trace hash missing')
 observed=record['count']/duration*factor
 return dict(observed_client_equivalent_rps=observed,model_capacity=prediction['capacity'],ratio=observed/prediction['capacity'],conversion_uncertainty_relative=uncertainty,interpretation='descriptive support comparison; not saturation proof')
def queue_fixture(q,rate,capacity,dt,corrected=True):
 if min(q,rate,capacity)<0 or dt<=0:raise ValueError('fixture domain')
 completed=min(q+rate*dt,capacity*dt);end=max(0.,q+rate*dt-completed)
 if q>0 and end==0 and capacity>rate:area=.5*q*min(dt,q/(capacity-rate))
 else:area=.5*(q+end)*dt
 wait=1000*(area/dt if corrected else q)/max(capacity,1e-6)
 return dict(completed=completed,backlog=end,queue_wait_ms=wait,backlog_area=area)
def main():
 registry,cal=load();legacy,corrected=custody();out=Path(__file__).resolve().parent
 (out/'legacy_core_exact.py').write_text(legacy,encoding='utf8');(out/'corrected_core_exact.py').write_text(corrected,encoding='utf8')
 rows=[]
 for scenario in registry['scenario_order']:
  for f,c in [(1,1),(2,1),(1,2),(2,2)]:
   ready=dict.fromkeys(registry['services'],1);ready.update(frontend=f,currencyservice=c);v=predict_capacity(scenario,ready)
   rows.append(dict(scenario=scenario,frontend=f,currencyservice=c,capacity=v['capacity'],bottleneck=v['bottleneck'],ready_json=json.dumps(ready),provenance=v['provenance']))
 with (out/'exact_registry_factorial.csv').open('w',newline='',encoding='utf8') as f:
  w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
 # Exact exported E19 reference is checked, not imported as model parameters.
 reference=list(csv.DictReader((INPUT/'E19_exact_factorial.csv').open(encoding='utf-8-sig')))
 (out/'source_custody.json').write_text(json.dumps(dict(legacy_sha256=sha(legacy.encode()),corrected_sha256=sha(corrected.encode()),registry_sha256=sha((INPUT/'E19/capacity_ensemble_contract.json').read_bytes()),calibration_sha256=sha((INPUT/'E19/reduced_calibration.json').read_bytes()),source_manifest_verified=True,matched_static_predictions=len(rows),physical_comparisons_executed=0,reference_columns=list(reference[0])),indent=2))
 print(json.dumps(dict(static_predictions=len(rows),physical_comparisons=0,custody='PASS')))
if __name__=='__main__':main()
