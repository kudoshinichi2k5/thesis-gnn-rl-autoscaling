import json,numpy as np
from collections import deque
from pathlib import Path
P=Path(__file__).resolve().parent
cal=json.loads((P/'E11O-01_calibration.json').read_text());g=json.loads((P/'constants.json').read_text());g.update(np=np,deque=deque)
rep=cal['policy_representation'];g.update(S=rep['all_services'],C=rep['service_order'],NODE=rep['node_features'],EDGE=rep['edge_features']);g['SI']={s:i for i,s in enumerate(g['S'])};g['CI']=np.array([g['SI'][s] for s in g['C']]);g['EI']=np.array([(g['SI'][a],g['SI'][b]) for a,b in rep['graph_edges']])
for var,key in [('LAG','lag'),('RATE','rate'),('EDGE_RATE','edge_rate'),('RESOURCE','resource'),('LAT_COEF','latency')]:g[var]={k:np.array(v) for k,v in cal[key].items()}
for var,key in [('CPU_COEF','cpu'),('EDGE_LAT','edge_latency'),('QCOEF','qos'),('START','start'),('DRAIN_TIME','drain'),('LIMIT','capacity'),('REQUEST','request')]:g[var]=np.array(cal[key])
g.update(IDLE=g['CPU_COEF'][:,0],WORK=g['CPU_COEF'][:,1],QUEUE_GAIN=cal['queue_delay_gain'],DEADLINE_MS=cal['deadline_ms'],BASE_OPS=cal['base_ops'],POD_BUDGET=cal['pod_budget'],SIM_MAX_PER_SERVICE=None)
exec((P/'exact_core.py').read_text(),g)
