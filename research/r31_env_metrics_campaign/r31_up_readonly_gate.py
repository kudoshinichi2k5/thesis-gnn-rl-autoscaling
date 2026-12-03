"""Read-only R31 UP gate against the actual RemoteBackend; no workload or scale."""
from __future__ import annotations
import json,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'research/r30_physical_qualification'))
import integrated_pipeline as r30
from r30_remote_backend import RemoteBackend

def main():
 m=json.loads((HERE/'R31_FRONTEND_UP_PROPOSED.json').read_text())
 arm=m['arms'][0]
 out=HERE/'up_backend_preflight';out.mkdir(exist_ok=True)
 backend=RemoteBackend(m,out/'backend_workloads',{'nonce':'read-only'})
 result={'schema':'r31-up-readonly-gate-v1','captured_epoch':time.time(),
         'workload_launches':0,'scale_writes':0,'checks':{}}
 try:
  r30.validate(m,arm)
  result['checks']['registered_source_trace_reference']='PASS'
  snap=backend.snapshot();metrics=backend.node_metrics()
  r30.q_validate_snapshot(snap,m,backend,time.time())
  result['checks']['cluster_node_safety']='PASS'
  r30.e24.validate_registered_resource_versions(snap,m)
  result['checks']['resource_versions']='PASS'
  placements=r30.validate_admission(snap,m,{**m['baseline'],arm['service']:arm['target_replicas']})
  result['placements']=placements
  result['checks']['scheduler_full_pod_admission']='PASS'
  result['operational_headroom']=r30.validate_operational_headroom(snap,metrics,placements,m)
  result['checks']['actual_usage_plus_full_pod_headroom']='PASS'
  backend.verify_bundle();backend.verify_idle()
  result['checks']['remote_source_and_idle']='PASS'
  result['checks']['prelaunch_telemetry']='PASS' if not r30.check_freshness(m,time.time(),snap,
   [k for k in m['required_metrics'] if k not in m['deferred_traffic_metrics']]) else 'FAIL'
  remote=backend.ssh(m['loadgen_ip'],backend.remote_runner('verify-trace','--family',arm['family'],
   '--seed',str(arm['seed']),'--duration',str(arm['duration_seconds']),
   '--multiplier',str(arm['load_level']),'--trace-identity',arm['trace_identity'],
   '--event-hash',arm['event_hash'],'--event-count',str(arm['planned_session_events'])))
  if remote.returncode:raise r30.GateError('remote_trace_verify:'+remote.stderr[-300:])
  result['remote_trace_receipt']=json.loads(remote.stdout.splitlines()[-1])
  result['checks']['remote_native_trace']='PASS'
  memory=backend.ssh(m['loadgen_ip'],['cat','/proc/meminfo'])
  if memory.returncode:raise r30.GateError('loadgen_meminfo_unavailable')
  available_kib=int(next(line.split()[1] for line in memory.stdout.splitlines() if line.startswith('MemAvailable:')))
  result['loadgen_available_mib']=available_kib/1024
  if available_kib/1024<m['native_abort_rules']['min_loadgen_available_mib']:
   raise r30.GateError('loadgen_memory_ceiling')
  result['checks']['loadgen_memory']='PASS'
  result['status']='PASS_AT_CAPTURE'
 except Exception as exc:
  result['status']='FAIL';result['error']=repr(exc)
 (out/'UP_READONLY_GATE.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
 print(json.dumps({'status':result['status'],'checks':result['checks'],
  'error':result.get('error'),'placements':result.get('placements')}))
if __name__=='__main__':main()
