"""Review the failed HOLD as a descriptive matched reference; never rewrites its status."""
from __future__ import annotations
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ATTEMPT=HERE/'attempt_01'
RUN=next((ATTEMPT/'workloads').iterdir())

def load(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def review():
 manifest=load(HERE/'R31_FIRST_HOLD_REGISTERED.json'); arm=manifest['arms'][0]
 result=load(ATTEMPT/'result.json'); reference=load(RUN/'POSTHOC_OPERATION_ACCOUNTING.json')
 final=load(RUN/'final_receipt.json'); start=load(RUN/'start_receipt.json')
 post=load(HERE/'POSTFLIGHT_COMPARISON.json'); report=load(RUN/'d0_d1_telemetry/collect_report.json')
 journal=[json.loads(line) for line in (ATTEMPT/'journal.jsonl').read_text().splitlines() if line]
 status=[json.loads(line) for line in (RUN/'remote_status.jsonl').read_text().splitlines() if line]
 events=[r['event'] for r in journal]
 ingest=reference['ingest']
 checks={
  'original_failed_status_untouched':result['status']=='FAILED' and result['primary_error']=="GateError('remote_health_abort')",
  'terminal_only_trigger':load(RUN/'safety_trigger.json')['guard']=='remote_health' and
   load(RUN/'safety_trigger.json')['raw_status']['health']['status']=='STOPPED_VERIFIED' and
   load(RUN/'safety_trigger.json')['raw_status']['final_exists'] is True,
  'native_final_zero_exit':final['exit_code']==0 and final['arrival_trace_hash']==arm['trace_identity'],
  'matched_event_population':final['planned_event_count']==arm['planned_session_events'] and
   final['planned_event_hash']==arm['event_hash'] and start['arrival_trace_hash']==arm['trace_identity'],
  'complete_client_population':ingest['planned_sessions']==ingest['actual_session_starts']==1614 and
   ingest['missed_arrivals']==0 and ingest['censored_count']==0 and ingest['unfinished_sessions']==0 and
   ingest['http_error_count']==0 and not ingest['violations'],
  'lag_guard_not_exceeded':ingest['max_scheduler_lag_ms']<=manifest['safety']['max_scheduler_lag_ms'] and
   all(x.get('max_scheduler_lag_ms') is None or x['max_scheduler_lag_ms']<=manifest['safety']['max_scheduler_lag_ms'] for x in status),
  'client_guards_not_exceeded':all(x.get('recent_p95_ms') is None or x['recent_p95_ms']<=manifest['safety']['max_p95_ms'] for x in status) and
   all(x.get('recent_error_fraction') is None or x['recent_error_fraction']<=manifest['safety']['max_error_fraction'] for x in status),
  'no_replica_mutation':not any(x in events for x in ('ACTION_INTENT','ACTION_ACK','RESTORE_ACK')),
  'termination_and_baseline':('STOP_CONFIRMED' in events and 'BASELINE_VERIFIED' in events and
   post['all_baseline_replicas_ready'] and post['all_deployment_uids_and_templates_same'] and post['hpa_count']==0),
  'node_safety_samples_present':'NODE_METRICS_SAMPLE' in events and 'NODE_USAGE_CEILING_ABORT' not in events,
  'source_freshness_samples_present':'METRICS_FRESH' in events,
  'd0_d1_telemetry_complete':report['node_rows']>0 and report['edge_rows']>0 and report['raw_server_spans']>0 and
   not report['prometheus_query_failures'] and not report['jaeger_failed_queries'] and report['jaeger_truncated_windows']==0,
  'full_pod_occupancy_aligned':(HERE/'attempt_01/posthoc_aligned/aligned_operation_bins.csv').is_file(),
 }
 paths=['R31_FIRST_HOLD_REGISTERED.json','attempt_01/result.json','attempt_01/journal.jsonl',
        'POSTFLIGHT_COMPARISON.json']
 paths += ['attempt_01/workloads/'+RUN.name+'/'+name for name in ('start_receipt.json','final_receipt.json',
    'client_requests.csv','sessions.csv','dispatch_events.csv','in_flight.csv','safety_trigger.json',
    'POSTHOC_OPERATION_ACCOUNTING.json','telemetry_raw_posthoc.json','d0_d1_telemetry/collect_report.json')]
 disposition='ELIGIBLE_DESCRIPTIVE_MATCHED_REFERENCE_ONLY' if all(checks.values()) else 'NOT_ELIGIBLE'
 out={'schema':'r31-posthoc-reference-review-v1','original_attempt_status':'FAILED_NO_GO',
      'attempt_id':result['attempt_id'],'disposition':disposition,
      'primary_causal_estimator_eligible':False,
      'reason':'Reference selected for prospective pairing after its terminal outcome was known; retain descriptive and sensitivity analyses only. No retrospective PASS or primary randomized-control promotion.',
      'matched_contract':{'service':'frontend','initial_replicas':manifest['baseline'],
       'trace_identity':arm['trace_identity'],'event_hash':arm['event_hash'],'seed':arm['seed'],
       'family':arm['family'],'load_level':arm['load_level'],'duration_seconds':arm['duration_seconds'],
       'steady_start_seconds':arm['steady_start_seconds'],'drain_seconds':arm['drain_seconds'],
       'anchor_seconds':arm['anchor_seconds']},
      'checks':checks,'raw_status_samples':len(status),'node_metric_samples':events.count('NODE_METRICS_SAMPLE'),
      'pod_state_samples':events.count('STATE_SAMPLE'),'source_freshness_samples':events.count('METRICS_FRESH'),
      'input_sha256':{p:sha(HERE/p) for p in paths}}
 path=HERE/'POSTHOC_REFERENCE_REVIEW.json';path.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')
 print(json.dumps({'disposition':disposition,'checks':len(checks),'failed':[k for k,v in checks.items() if not v],
  'file_sha256':sha(path)}))
if __name__=='__main__':review()
