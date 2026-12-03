"""Align the existing D0/D1 collector CSVs; preserve raw files and missingness."""
from __future__ import annotations
import argparse,csv,json,math
from collections import defaultdict
from pathlib import Path
HERE=Path(__file__).resolve().parent
RUN=HERE/'attempt_01/workloads/42ce1bc9-825d-4a46-8f14-a69a3eb1d3e9'
RAW=RUN/'d0_d1_telemetry'
OUT=HERE/'attempt_01/posthoc_aligned'
FIELDS=('cpu_cores','cpu_sidecar_cores','cpu_throttle_ratio','mem_bytes','net_rx_bps','net_tx_bps',
        'cpu_request_cores','cpu_limit_cores','restarts_total','replicas','replicas_desired')
LAST={'restarts_total','replicas','replicas_desired'}
SERVICES=('frontend','adservice','cartservice','checkoutservice','currencyservice','emailservice',
          'paymentservice','productcatalogservice','recommendationservice','shippingservice','redis-cart')

def read(name):
 with (RAW/name).open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(name,fields,rows):
 with (OUT/name).open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def build(run=RUN,out=OUT,window_end=None):
 global RAW,OUT
 RAW=run/'d0_d1_telemetry';OUT=out
 OUT.mkdir(exist_ok=True)
 start=float(json.loads((run/'driver_started.json').read_text())['trace_start_epoch'])
 end=start+900 if window_end is None else float(window_end)
 raw_node=read('node_metrics.csv');raw_edge=read('edge_metrics.csv')
 node_by=defaultdict(dict)
 for r in raw_node:node_by[r['service']][float(r['timestamp'])]=r
 edge_by=defaultdict(list)
 for r in raw_edge:edge_by[(r['source'],r['target'])].append(r)
 nodes=[];edges=[]
 for i in range(math.ceil((end-start)/30)):
  lo,hi=start+i*30,min(start+(i+1)*30,end)
  expected=[float(t) for t in range(int(math.floor(lo/10))*10,int(math.ceil(hi/10))*10+1,10) if lo<=t<hi]
  for svc in SERVICES:
   samples=[node_by[svc].get(t) for t in expected]
   row={'bin_index':i,'window_start_epoch':lo,'window_end_epoch':hi,'service':svc,
        'expected_10s_samples':len(expected),'observed_10s_samples':sum(x is not None for x in samples)}
   for field in FIELDS:
    values=[(float(x['timestamp']),float(x[field])) for x in samples if x and x.get(field)]
    complete=len(values)==len(expected)
    row[field]=((max(values)[1] if field in LAST else sum(v for _,v in values)/len(values)) if complete else None)
    row[field+'_missing_reason']=None if complete else 'missing_10s_source_sample_or_value'
   nodes.append(row)
  for (source,target),rows in edge_by.items():
   subset=[r for r in rows if lo<=float(r['timestamp'])<hi]
   edges.append({'bin_index':i,'window_start_epoch':lo,'window_end_epoch':hi,
                 'source':source,'target':target,'observed_call_count':sum(int(r['call_count']) for r in subset),
                 'observed_error_count':sum(int(r['error_count']) for r in subset),
                 'observed_10s_windows':len(subset),'latency_p95_ms':None,
                 'latency_missing_reason':'10s_quantiles_nonadditive_use_raw_spans'})
 write('aligned_d0_d1_node_30s.csv',list(nodes[0]),nodes)
 write('aligned_d0_d1_edge_30s.csv',list(edges[0]),edges)
 (OUT/'D0_D1_ALIGNMENT_CONTRACT.json').write_text(json.dumps({'source':'collect_metrics.py node_metrics.csv and edge_metrics.csv',
  'node_10s_to_30s':'complete window only; rates and gauges mean, replicas and restart counters last',
  'edge_10s_to_30s':'observed call/error counts summed; p95 left missing because quantiles are nonadditive',
  'raw_timestamps_preserved_in_source_csv':True,'attempt_status':'FAILED_DO_NOT_RECLASSIFY',
  'window_end_epoch':end,'partial':end<start+900,
  'node_rows':len(nodes),'edge_rows':len(edges)},indent=2))
 print({'node_rows':len(nodes),'edge_rows':len(edges),'node_complete':sum(r['cpu_cores'] is not None for r in nodes)})
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--run-dir',type=Path,default=RUN)
 p.add_argument('--out',type=Path,default=OUT)
 p.add_argument('--window-end',type=float)
 args=p.parse_args()
 build(args.run_dir,args.out,args.window_end)
