"""Register only the first matched HOLD after a fresh snapshot; no live writes."""
from __future__ import annotations
import json,sys,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'research/r30_physical_qualification'))
import integrated_pipeline as r30

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def build():
    p=json.loads((HERE/'CAMPAIGN_PLAN_DRAFT.json').read_text())
    b=p['blocks'][0]
    if not b['remote_trace_verified'] or b['order_pattern'][0]!='H':raise ValueError('first matched HOLD not verified')
    m=json.loads((HERE/'registration_seed/Q_HOLD_ONLY_DRAFT.json').read_text())
    pods=json.loads((HERE/'preflight_20261201/pods_all.json').read_text(encoding='utf-8-sig'))['items']
    exceptional=[x for x in pods if x['metadata']['name'].startswith(('local-path-provisioner','svclb-frontend-external'))]
    if len(exceptional)!=3:raise ValueError('unexpected missing-request scope')
    m.update(status='REGISTERED',campaign_id='R31-ENV-METRICS-20261201',max_budget_runs=96,
             remote_bundle_dir='/home/ubuntu/load-testing/r30-q-v2',
             remote_out_base='/home/ubuntu/r31-metrics-runs',
             remote_source_manifest_sha256=sha(ROOT/'research/r30_physical_qualification/remote_bundle/r30-q-v2/source_manifest.json'),
             workload_argv=['python3','/home/ubuntu/load-testing/r30-q-v2/r30_remote_runner.py'],
             workload_source_sha256={'remote_source_manifest_sha256':sha(ROOT/'research/r30_physical_qualification/remote_bundle/r30-q-v2/source_manifest.json')},
             lock_path='/tmp/r31-env-metrics-execution.lock',max_replicas=3,pod_budget=17,
             restore_timeout_seconds=300,restore_settle_seconds=5,
             progression='One owner-authorized arm at a time; stop on any abort; no automatic retry')
    m['r31_campaign']={'schema':'r31-metrics-v1','plan_sha256':sha(HERE/'CAMPAIGN_PLAN_DRAFT.json'),
        'block_id':b['block_id'],'position':1,'split':'development','run_budget':96,
        'admission_mode':'EXACT_UID_SCHEDULER_ZERO_PROPOSED',
        'admission_protocol_sha256':sha(HERE/'ADMISSION_PROTOCOL_PROPOSED.md'),
        'missing_request_pod_uids':[x['metadata']['uid'] for x in exceptional],
        'collector_sha256':sha(ROOT/'load-testing/collect_metrics.py'),
        'jaeger':'http://192.168.120.137:16686',
        'historical_q_partial_paths':p['historical_partial_q']}
    m['controller_source_sha256']={rel:sha(r30.controller_source_path(rel)) for rel in (
        'research/r30_physical_qualification/integrated_pipeline.py',
        'research/r30_physical_qualification/r30_remote_backend.py',
        'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/measurement.py',
        'E24_PHYSICAL_PREFLIGHT_RESULTS/SOURCE/campaign_executor.py',
        'load-testing/collect_metrics.py')}
    m['arms']=[{'arm_id':b['block_id']+'-01-HOLD','stage':'I','block_id':b['block_id'],
      'block_role':'MATCHED_HOLD','action':'HOLD','service':b['service'],
      'target_replicas':b['baseline'][b['service']],
      'trace_path':b['trace_path'],'trace_hash':b['trace_sha256'],
      'event_hash':b['event_hash'],'trace_identity':b['trace_identity'],
      'frozen_trace_identity':b['frozen_trace_identity'],
      'family':b['family'],'seed':b['seed'],'load_level':b['load_level'],
      'duration_seconds':900,'steady_start_seconds':300,'drain_seconds':120,
      'anchor_seconds':300,'action_tolerance_seconds':15,
      'planned_session_events':b['planned_session_events'],
      'regime_label':'low_candidate_pending_matched_control'}]
    out=HERE/'R31_FIRST_HOLD_REGISTERED.json'
    out.write_text(json.dumps(m,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps({'manifest_file_sha256':sha(out),'canonical_digest':r30.digest(m),
      'arm_id':m['arms'][0]['arm_id'],'baseline':m['baseline']}))

if __name__=='__main__':build()
