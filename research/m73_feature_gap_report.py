#!/usr/bin/env python3
"""Evidence-bound M7.3 feature inventory; never changes training authorization."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

FEATURES = {
    'rps_in': ('NOT_PARITY', 'stage starts are not sampled Jaeger server-span rates',
               'TRAIN trace-propagation/sampling study plus VALID paired service-level coverage'),
    'rps_in_delta': ('NOT_PARITY', 'depends on verified rps_in in consecutive 10s bins',
                     'prove rps_in and missing-bin policy first'),
    'rps_per_replica': ('NOT_PARITY', 'depends on verified rps_in and available/READY semantics',
                        'paired RPS and ready replicas from the same timestamp domain'),
    'latency_p50_ms': ('NOT_PARITY', 'simulated stage enqueue-to-completion differs from server-span latency',
                       'fit stage-to-server-span calibration on TRAIN; validate distribution on VALID'),
    'latency_p95_ms': ('NOT_PARITY', 'same duration-population mismatch; p95 is nonadditive',
                       'paired latency distributions, completion/censoring diagnostics'),
    'cpu_cores': ('PARTIALLY_OBSERVABLE', 'simulated cumulative CPU / trailing 40s exists; D1 replay MAE reported',
                   'preserve 40s window and demonstrate intervention/time-alignment fidelity'),
    'mem_mib': ('UNAVAILABLE', 'simulator has no action-conditioned memory state',
                 'real TRAIN intervention measurement or validated resource-state model'),
    'net_rx_kBps': ('UNAVAILABLE', 'simulator has no action-conditioned ingress network model',
                     'real TRAIN paired counter deltas or identified per-operation byte model'),
    'net_tx_kBps': ('UNAVAILABLE', 'simulator has no action-conditioned egress network model',
                     'real TRAIN paired counter deltas or identified per-operation byte model'),
    'replicas': ('PARTIALLY_OBSERVABLE', 'simulator READY count exists; D1 replay MAE reported',
                 'VALID action-onset and READY/available timing parity for interventions'),
    'call_rate': ('DIAGNOSTIC_ONLY', 'declared-parent stage counts are not sampled caller-callee Jaeger spans',
                  'source-level parent-child mapping and measured effective sampling semantics'),
    'call_ratio': ('NOT_PARITY', 'denominator sampled caller rate and numerator sampled edge rate unavailable',
                   'verified paired numerator/denominator population and zero/missing masks'),
    'edge_latency_p95_ms': ('NOT_PARITY', 'stage enqueue-to-completion proxy != Jaeger edge server-span latency',
                            'real TRAIN/VAlID per-edge distributions and intervention validation'),
}


def create(root: Path) -> dict:
    contract = root/'configs/gatgru/feature_contract_v01.json'
    audit = root/'artifacts/m7_2_runtime_audit/observation_domain_audit.json'
    cfg = json.loads(contract.read_text())
    old = json.loads(audit.read_text())
    feature_names = list(cfg['node_features']) + list(cfg['edge_features'])
    if len(feature_names) != 13 or set(feature_names) != set(FEATURES):
        raise ValueError('Unknown feature contract; do not reuse stale feasibility assessment')
    if old.get('status') != 'NO_GO':
        raise ValueError('Audit changed; revalidate rather than presume current NO-GO')
    return {
        'schema': 'm73_feature_feasibility_evidence_bound_v1',
        'training_authorized': False,
        'parity_certified': False,
        'source_note': 'Source bundle 2026-11-23; current stage parent labels are caller-declared, not traced',
        'audit_sha256': hashlib.sha256(audit.read_bytes()).hexdigest(),
        'contract_sha256': hashlib.sha256(contract.read_bytes()).hexdigest(),
        'audit_summary': {
            split: {k: old[split][k] for k in (
                'node_rows', 'edge_rows', 'macro_cpu_mae_cores', 'macro_ready_mae',
                'sim_edge_attributed_rows', 'sim_edge_latency_rows')}
            for split in ('train', 'valid')},
        'features': {
            name: {'axis': 'node' if name in cfg['node_features'] else 'edge',
                   'status': FEATURES[name][0], 'limitation': FEATURES[name][1],
                   'needed_evidence': FEATURES[name][2]}
            for name in feature_names},
        'priority_actions': [
            'M7.3-A: source/trace-verified operation-to-parent semantics; non-inferred stage edges',
            'M7.3-B: TRAIN paired measurement model for Jaeger sampling + latency + memory/network',
            'M7.3-C: VALID run-level parity, action sensitivity and p95/coverage calibration',
            'Frozen GAT-GRU SHA, scaler and temporal-order check only after observation parity',
            'PPO 105D training remains blocked; no TEST disclosure or fabricated missing values',
        ],
    }

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    result=create(args.root)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print('WROTE',args.out,'| parity_certified =',result['parity_certified'])
