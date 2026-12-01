"""Fail-closed factorial ingestion. Standard library, no network or live calls."""
from __future__ import annotations
import argparse, hashlib, json, math, random, statistics
from collections import defaultdict
from pathlib import Path

METRICS = ('throughput', 'p95_ms', 'error_fraction')
CONFIGS = {(1,1),(2,1),(1,2),(2,2)}
class EvidenceError(ValueError): pass
def require(ok, message):
    if not ok: raise EvidenceError(message)
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def number(value, name):
    require(isinstance(value,(int,float)) and not isinstance(value,bool), f'{name}: numeric type required')
    require(math.isfinite(value), f'{name}: nonfinite')
    return float(value)
def validate(rows):
    require(isinstance(rows,list) and bool(rows), 'nonempty rows required')
    attempts={}; arms=defaultdict(list)
    for row in rows:
        require(isinstance(row,dict),'row must be object')
        fields=('block_id','family','seed','load_level','arm_id','attempt_id','retry_of','selected','status','authorized','quality_pass','trace_hash','initial_state_hash','frontend','currencyservice','censored_count','failed_count','metrics')
        require(all(k in row for k in fields),'missing required fields')
        for k in ('block_id','family','arm_id','attempt_id'):
            require(isinstance(row[k],str) and bool(row[k]),f'{k}: nonempty text required')
        require(row['family'] in ('nhpp','pareto'),'unsupported family')
        require(type(row['seed']) is int and row['seed']>=0,'seed must be nonnegative integer')
        require(number(row['load_level'],'load_level')>0,'load_level must be positive')
        for k in ('selected','authorized','quality_pass'): require(type(row[k]) is bool,f'{k}: bool required')
        for k in ('frontend','currencyservice'): require(type(row[k]) is int and row[k] in (1,2),f'{k}: invalid configuration')
        for k in ('trace_hash','initial_state_hash'):
            require(isinstance(row[k],str) and len(row[k])==64 and all(c in '0123456789abcdef' for c in row[k]),f'{k}: SHA256 required')
        for k in ('censored_count','failed_count'):require(type(row[k]) is int and row[k]>=0,f'{k}: count required')
        aid=row['attempt_id'];require(aid not in attempts,'duplicate attempt_id')
        attempts[aid]=row;arms[(row['block_id'],row['arm_id'])].append(row)
    selected=[]
    for key,history in arms.items():
        require(sum(r['selected'] for r in history)==1,'exactly one explicitly selected attempt per arm')
        histories={r['attempt_id']:r for r in history}; roots=[];children=defaultdict(list)
        invariant=('block_id','arm_id','family','seed','load_level','frontend','currencyservice','trace_hash','initial_state_hash')
        for row in history:
            require(all(row[k]==history[0][k] for k in invariant),'retry identity drift')
            previous=row['retry_of']
            if previous is None:roots.append(row['attempt_id'])
            else:
                require(isinstance(previous,str) and previous in histories,'retry predecessor absent or another arm')
                require(previous!=row['attempt_id'],'self retry')
                children[previous].append(row['attempt_id'])
        require(len(roots)==1,'retry history needs exactly one root')
        require(all(len(v)==1 for v in children.values()),'branched retry custody')
        seen=set();current=roots[0]
        while current not in seen:
            seen.add(current)
            if current not in children:break
            current=children[current][0]
        require(len(seen)==len(history) and current not in children,'cyclic or disconnected retry history')
        chosen=histories[current];require(chosen['selected'],'selected attempt must be terminal')
        for row in history:
            if row is not chosen:
                require(row.get('exclusion_reason') and row.get('retry_authorization_id'),'retry requires exclusion reason and authorization id')
                require(row['status']!='COMPLETED' or not row['quality_pass'],'cannot discard valid completed attempt to select improved outcome')
        require(chosen['status']=='COMPLETED','selected failed/incomplete run')
        require(chosen['authorized'] and chosen['quality_pass'],'authorization/quality failure')
        require(chosen['censored_count']==0,'censored selected run: separate censored analysis required')
        require(chosen['failed_count']==0,'failed selected run: safety/instrumentation exclusion')
        metrics=chosen['metrics'];require(isinstance(metrics,dict) and all(k in metrics for k in METRICS),'metrics missing')
        for k in METRICS:require(number(metrics[k],k)>=0,f'{k}: negative')
        require(metrics['error_fraction']<=1,'error_fraction > 1')
        selected.append(chosen)
    blocks=defaultdict(list)
    for row in selected:blocks[row['block_id']].append(row)
    for bid,block in blocks.items():
        require(len(block)==4,'missing or duplicate factorial arm')
        require({(r['frontend'],r['currencyservice']) for r in block}==CONFIGS,'missing or duplicate configuration')
        for k in ('family','seed','load_level','trace_hash','initial_state_hash'):
            require(len({r[k] for r in block})==1,f'block {bid}: {k} mismatch')
    return selected,blocks
def analyze(rows, bootstrap=2000, seed=220027, manifest=None):
    selected,blocks=validate(rows);effects=[]
    if manifest is not None:
        require(isinstance(manifest,dict) and isinstance(manifest.get('arms'),list),'invalid manifest')
        registered={}
        for arm in manifest['arms']:
            require(arm['arm_id'] not in registered,'duplicate registered arm')
            registered[arm['arm_id']]=arm
        require(manifest.get('initial_state_hash'),'manifest baseline not finalized')
        for row in selected:
            require(row['arm_id'] in registered,'unregistered arm')
            arm=registered[row['arm_id']]
            for key in ('block_id','family','seed','load_level','frontend','currencyservice','trace_hash'):
                require(row[key]==arm[key],f'registered {key} mismatch')
            require(row['initial_state_hash']==manifest['initial_state_hash'],'registered baseline mismatch')
    for bid,block in sorted(blocks.items()):
        b={(r['frontend'],r['currencyservice']):r for r in block};meta=block[0]
        for metric in METRICS:
            y={k:r['metrics'][metric] for k,r in b.items()}
            effects.append(dict(block_id=bid,family=meta['family'],seed=meta['seed'],load_level=meta['load_level'],metric=metric,frontend_at_c1=y[2,1]-y[1,1],frontend_at_c2=y[2,2]-y[1,2],currency_at_f1=y[1,2]-y[1,1],currency_at_f2=y[2,2]-y[2,1],interaction=y[2,2]-y[2,1]-y[1,2]+y[1,1]))
    summary=[];groups=defaultdict(list)
    for effect in effects:groups[(effect['family'],effect['load_level'],effect['metric'])].append(effect)
    rng=random.Random(seed)
    for (family,load,metric),es in sorted(groups.items()):
        seeds=defaultdict(list)
        for e in es:seeds[e['seed']].append(e)
        for name in ('frontend_at_c1','frontend_at_c2','currency_at_f1','currency_at_f2','interaction'):
            values=[statistics.mean(x[name] for x in rs) for rs in seeds.values()]
            ci=None
            if len(values)>=3:
                sampled=sorted(statistics.mean(rng.choices(values,k=len(values))) for _ in range(bootstrap))
                ci=[sampled[int(.025*(bootstrap-1))],sampled[int(.975*(bootstrap-1))]]
            summary.append(dict(family=family,load_level=load,metric=metric,effect=name,n_blocks=len(es),n_independent_seeds=len(values),mean=statistics.mean(values),minimum=min(values),maximum=max(values),bootstrap95=ci,uncertainty_note='bootstrap theo seed trong family/load; descriptive khi n<3; không gộp load thành replicate'))
    return dict(schema='e22-factorial-analysis-v1',registry_bound=manifest is not None,input_rows=len(rows),selected_rows=len(selected),blocks=len(blocks),effects=effects,summary=summary,provenance='DERIVED; không suy physical fidelity từ fixture')
def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--out',required=True);p.add_argument('--manifest',required=True);a=p.parse_args()
    rows=json.loads(Path(a.input).read_text(encoding='utf-8'));manifest=json.loads(Path(a.manifest).read_text(encoding='utf-8'));result=analyze(rows,manifest=manifest)
    Path(a.out).write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(dict(blocks=result['blocks'],selected_rows=result['selected_rows'])))
if __name__=='__main__':main()
