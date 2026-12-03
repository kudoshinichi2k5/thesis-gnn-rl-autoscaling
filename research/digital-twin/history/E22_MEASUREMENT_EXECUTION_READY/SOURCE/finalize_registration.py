"""Ghép registration + snapshot đã được phép đọc + config operator; không network."""
import argparse,copy,json,sys
from pathlib import Path
from campaign_executor import digest,filehash,fingerprint,validate_snapshot,stable,atomic,GateError
REQUIRED=['workload_host','prometheus','pod_budget','max_replicas','readiness_timeout_seconds','stabilization_seconds','completion_grace_seconds','drain_seconds','poll_seconds','safety','native_abort_rules','required_metrics','workload_argv','workload_source_sha256']
SAFETY=['max_error_fraction','max_p95_ms','max_scheduler_lag_ms','max_concurrency','max_metric_age_seconds','progress_start_grace_seconds','max_progress_age_seconds']
def finalize(registration,snapshot,config,base):
    m=copy.deepcopy(registration);s=snapshot
    for k in REQUIRED:
        if k not in config or config[k] is None:raise GateError('operator_config_missing_'+k)
        m[k]=config[k]
    if set(SAFETY)-set(m['safety']):raise GateError('operator_safety_incomplete')
    for k in SAFETY:
        if not isinstance(m['safety'][k],(float,int)) or m['safety'][k]<=0:raise GateError('operator_safety_nonpositive')
    if not m['workload_source_sha256'] or not m['workload_argv']:raise GateError('workload_unbound')
    for p,h in m['workload_source_sha256'].items():
        if filehash(p)!=h:raise GateError('source_hash_mismatch')
    for k in ['context','namespace','server','namespace_uid']:
        if not s.get(k):raise GateError('snapshot_identity_missing')
        m[k]=s[k]
    m['baseline']={n:s['deployments'][n]['spec']['replicas'] for n in m['services']}
    m['fixed_replicas']={'redis-cart':1}
    m['deployment_uids']={n:s['deployments'][n]['metadata']['uid'] for n in m['services']}
    m['deployment_resource_versions']={n:s['deployments'][n]['metadata']['resourceVersion'] for n in m['services']}
    m['template_fingerprint']=fingerprint(s,m['services']+['redis-cart'])
    m['initial_state_hash']=digest({'baseline':{k:v for k,v in m['baseline'].items() if k not in ['frontend','currencyservice']},'template_fingerprint':m['template_fingerprint']})
    m['physical_capacity_proof']={'snapshot_sha256':digest(s),'classification':'read_only_snapshot_not_execution_permission'}
    m['live_authorized']=False
    for arm in m['arms']:
        path=(Path(base)/arm['trace_path']).resolve()
        arm['planned_event_hash']=arm['trace_hash'];arm['trace_path']=str(path);arm['trace_hash']=filehash(path)
        targets=dict(m['baseline'],frontend=arm['frontend'],currencyservice=arm['currencyservice'])
        validate_snapshot(s,m,targets)
    if not stable(s,m['baseline']):raise GateError('baseline_not_ready')
    m['registration_hash']=digest({k:v for k,v in m.items() if k!='registration_hash'})
    return m
def main():
    p=argparse.ArgumentParser();p.add_argument('--registration',required=True);p.add_argument('--snapshot',required=True);p.add_argument('--operator-config',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    reg=Path(a.registration);m=finalize(json.loads(reg.read_text()),json.loads(Path(a.snapshot).read_text()),json.loads(Path(a.operator_config).read_text()),reg.parent);atomic(a.out,m)
    template={'approved':False,'approved_by':None,'expires_utc':None,'manifest_sha256':digest(m),'allow_workload':False,'allow_rollback':False,**{k:m[k] for k in ['context','namespace','server','namespace_uid']},'retry_authorizations':{}}
    atomic(str(a.out)+'.authorization_template.json',template);print(json.dumps({'status':'OFFLINE_BOUND_NOT_AUTHORIZED','manifest_sha256':digest(m),'arms':len(m['arms'])}))
if __name__=='__main__':main()
