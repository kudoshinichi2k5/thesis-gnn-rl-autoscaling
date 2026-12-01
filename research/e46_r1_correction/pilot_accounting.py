"""Offline E45 adapter for E24-shaped client logs. No network or mutations."""
import argparse,csv,json,hashlib
from pathlib import Path
from slo_accounting import evaluate,finite,flagged
WINDOWS={'pre':(240,300),'transition':(300,420),'post_fixed':(420,900),'post_all':(300,900)}
def account(rows,start):
    start=finite(start,'start');drain_end=start+1020
    normalized=[]
    for raw in rows:
        r=dict(raw)
        t=finite(r['t_start'],'start')
        if t<start or t>=drain_end:raise ValueError('operation start outside owned workload/drain')
        if str(r.get('t_end') or '').strip():
            end=finite(r['t_end'],'end')
            if end<t:raise ValueError('end precedes start')
            if end>=drain_end and not flagged(r.get('censored_at')):raise ValueError('completion outside drain; require canonical as-of-drain log')
        normalized.append(r)
    if not normalized:raise ValueError('empty raw log')
    result={k:evaluate(normalized,start+a,start+b,'request_id',500.) for k,(a,b) in WINDOWS.items()}
    for key in ['starts','late','errors','unresolved','known_late_or_error','unknown_combined_outcome']:
        if result['post_all'][key]!=result['transition'][key]+result['post_fixed'][key]:raise AssertionError('nonadditive '+key)
    return dict(start_epoch=start,drain_end=drain_end,windows=result,scope='offline operation accounting only; not resource or safety proof')
def main():
    p=argparse.ArgumentParser();p.add_argument('csv',type=Path);p.add_argument('--start-epoch',type=float,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    with a.csv.open(encoding='utf-8-sig',newline='') as f:r=account(list(csv.DictReader(f)),a.start_epoch)
    r['raw_sha256']=hashlib.sha256(a.csv.read_bytes()).hexdigest()
    with a.out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
if __name__=='__main__':main()
