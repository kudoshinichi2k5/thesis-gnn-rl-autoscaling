"""ONE-SHOT sensitivity probe on one D1 TRAIN run; DOES NOT TRAIN ANY MODEL.

Usage:
  python probe_frozen_checkpoint_d1_train.py --run-dir PATH --checkpoint PATH \
      --source-dir PATH --graph-json PATH --out report.json

It measures how placeholder zeros for mem/network alter an already-frozen GAT
forecast while all other inputs are kept at REAL D1 TRAIN values. This is an
input shift diagnostic only, not a simulator validation or held-out metric.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch


def run(args):
    torch.set_num_threads(1)
    sys.path.insert(0,str(args.source_dir))
    import forecast_data as fd
    from gatgru_inference import GATGRUPredictor
    sha = hashlib.sha256(args.checkpoint.read_bytes()).hexdigest()
    meta = json.loads((args.run_dir/'meta.json').read_text(encoding='utf-8'))
    if args.expected_checkpoint_sha256 and sha != args.expected_checkpoint_sha256:
        raise ValueError('Frozen checkpoint SHA mismatch')
    if meta.get('autoscaler') not in ('disabled','hpa'):
        raise ValueError('Unexpected run; verify D1 TRAIN provenance first')
    r = {'key':'d1_train_representative','scenario':meta['scenario'],'meta':meta,
         'node':pd.read_csv(args.run_dir/'node_metrics.csv'),
         'svc':pd.read_csv(args.run_dir/'service_metrics.csv'),
         'edge':pd.read_csv(args.run_dir/'edge_metrics.csv'),
         'locust':pd.DataFrame(),
         'report':json.loads((args.run_dir/'collect_report.json').read_text())}
    fd.prepare_runs([r])
    metadata=json.loads(args.graph_json.read_text())
    edges=[tuple(e) for e in metadata['edges']]
    predictor=GATGRUPredictor(args.checkpoint, edges, device='cpu')
    x,e,*_=fd.build_run_arrays(r,edges,correct_coverage=False)
    node_features=list(predictor.meta['node_features'])
    edge_features=list(predictor.meta['edge_features'])
    xs=x[..., [fd.NF.index(k) for k in node_features]]
    es=e[..., [fd.EF.index(k) for k in edge_features]]
    H=predictor.window
    if len(xs)<H+predictor.horizon:
        raise ValueError('Not enough D1 TRAIN bins')
    starts=list(range(0,len(xs)-H-predictor.horizon+1,3))
    raw_x=np.stack([xs[t:t+H] for t in starts]).astype('float32')
    raw_e=np.stack([es[t:t+H] for t in starts]).astype('float32')
    baseline=predictor.predict(raw_x,raw_e,batch_size=16)
    zeros=raw_x.copy()
    for feat in ('mem_mib','net_rx_kBps','net_tx_kBps'):
        zeros[...,node_features.index(feat)]=0.
    perturbed=predictor.predict(zeros,raw_e,batch_size=16)
    mae=np.abs(perturbed-baseline)
    report={
      'schema':'d1-train-checkpoint-feature-sensitivity-v1',
      'run_id':meta['run_id'], 'scenario':meta['scenario'],
      'scientific_status':'TRAIN_DOMAIN_INPUT_PERTURBATION_ONLY_NOT_VALIDATION',
      'checkpoint_sha256':sha,'windows':len(starts),
      'input_shapes':{'node':list(raw_x.shape),'edge':list(raw_e.shape)},
      'output_shape':list(baseline.shape),
      'feature_selected':{'node':node_features,'edge':edge_features},
      'perturbation':'set exactly mem_mib/net_rx_kBps/net_tx_kBps to zero on D1 TRAIN history',
      'changed_input_fraction':float(np.mean(np.any(raw_x != zeros,axis=-1))),
      'mean_abs_prediction_shift':{'rps_in':float(mae[...,0].mean()),'cpu_cores':float(mae[...,1].mean())},
      'p95_abs_prediction_shift':{'rps_in':float(np.percentile(mae[...,0],95)),'cpu_cores':float(np.percentile(mae[...,1],95))},
      'mean_baseline_prediction':{'rps_in':float(baseline[...,0].mean()),'cpu_cores':float(baseline[...,1].mean())},
      'original_selected_feature_means':{f:float(raw_x[...,node_features.index(f)].mean())
                                          for f in ('mem_mib','net_rx_kBps','net_tx_kBps')},
      'no_training_performed':True,
      'limitations':['Only one representative D1 TRAIN run',
                     'Does not assess forecast accuracy or generalize to simulator',
                     'Other simulator features remain synthetic/unverified',
                     'No assumption on effective trace sampling probability'],
    }
    args.out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('run-dir','checkpoint','source-dir','graph-json','out'):
        p.add_argument('--'+key, required=True,type=Path)
    p.add_argument('--expected-checkpoint-sha256')
    run(p.parse_args())
