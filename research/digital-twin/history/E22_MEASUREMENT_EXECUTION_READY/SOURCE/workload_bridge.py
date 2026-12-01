"""Owned POSIX Locust bridge. Executed only by explicitly authorized campaign backend."""
import csv,hashlib,json,math,os,subprocess,sys,time
from pathlib import Path
P=Path(__file__).resolve().parent
def atomic(path,obj):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,allow_nan=False),encoding='utf-8');os.replace(tmp,path)
def progress(folder,attempt):
    h=json.loads((folder/'latest_health.json').read_text())
    if h['status'] not in ('RUNNING','COMPLETED'):raise ValueError('native driver health failed')
    if h.get('recorder_error'):raise ValueError('native recorder error')
    def read(name):
        with (folder/name).open(newline='') as f:return list(csv.DictReader(f))
    requests=read('client_requests.csv');sessions=read('sessions.csv')
    recent=[r for r in requests if r.get('t_end') and float(r['t_end'])>=h['observed_epoch']-30 and not r.get('censored_at')]
    lat=sorted(float(r['latency_ms']) for r in recent)
    lag=[float(r['lag_ms']) for r in sessions if r.get('lag_ms')]
    # While active sessions are not yet written to sessions.csv, health still captures drops.
    return dict(attempt_id=attempt,sample_epoch=h['observed_epoch'],error_fraction=sum(bool(r.get('error')) or not 0<int(r.get('status') or 0)<400 for r in recent)/max(1,len(recent)),p95_ms=lat[min(len(lat)-1,math.ceil(.95*len(lat))-1)] if lat else 0,scheduler_lag_ms=max(lag,default=0),dropped_arrivals=h['dropped'])
def validate_trace(path,family,seed,duration,multiplier):
    sys.path.insert(0,str(P/'native'));from d3_locust_adapter import build_trace_from_registration
    expected=json.loads(Path(path).read_text());actual=build_trace_from_registration(family,seed,duration,multiplier)
    if actual['events']!=expected['events']:raise ValueError('native generated arrivals mismatch registration')
    return actual
def main():
    if os.name!='posix':raise RuntimeError('live bridge requires POSIX process-group custody')
    keys=['E22_ATTEMPT_ID','E22_TRACE_PATH','E22_TRACE_SHA256','E22_OUTPUT_DIR','E22_DURATION_SECONDS','E22_FAMILY','E22_SEED','E22_LOAD_LEVEL','E22_HOST','E22_MAX_CONCURRENT','E22_DRAIN_SECONDS']
    e={k:os.environ[k] for k in keys};folder=Path(e['E22_OUTPUT_DIR']);duration=int(e['E22_DURATION_SECONDS']);drain=int(e['E22_DRAIN_SECONDS'])
    if drain<0 or duration<=0:raise ValueError('duration')
    trace=Path(e['E22_TRACE_PATH']);assert hashlib.sha256(trace.read_bytes()).hexdigest()==e['E22_TRACE_SHA256']
    actual=validate_trace(trace,e['E22_FAMILY'],int(e['E22_SEED']),duration,float(e['E22_LOAD_LEVEL']))
    env=os.environ.copy();env.update(SCENARIO=e['E22_FAMILY'],SEED=e['E22_SEED'],LOAD_MULTIPLIER=e['E22_LOAD_LEVEL'],RUN_DURATION_SEC=str(duration),MAX_CONCURRENT=e['E22_MAX_CONCURRENT'],TRACE_DIR=str(folder))
    rules=json.loads(os.environ['E22_NATIVE_ABORT_RULES'])
    if not rules:raise ValueError('native safety rules missing')
    env['PROFILE_CELL_JSON']=json.dumps({'execution_id':e['E22_ATTEMPT_ID'],'abort_rules':rules})
    argv=[sys.executable,'-m','locust','-f',str(P/'native/locustfile.py'),'--headless','--users','1','--spawn-rate','1','--run-time',str(duration+drain)+'s','--host',e['E22_HOST']]
    # Same process group as bridge: executor owns and terminates the whole tree.
    child=subprocess.Popen(argv,env=env,cwd=P/'native')
    try:
        while child.poll() is None:
            if (folder/'latest_health.json').exists():atomic(folder/'progress.json',progress(folder,e['E22_ATTEMPT_ID']))
            time.sleep(1)
        if child.returncode:raise RuntimeError('locust failed '+str(child.returncode))
        marker=json.loads((folder/'driver_started.json').read_text());sys.path.insert(0,str(P/'native'));import arrival_models as am
        if marker['trace_sha256']!=am.trace_identity(actual):raise ValueError('executed trace mismatch')
        start=float(marker['trace_start_epoch']);atomic(folder/'receipt.json',dict(attempt_id=e['E22_ATTEMPT_ID'],trace_hash=e['E22_TRACE_SHA256'],executed_trace_identity=marker['trace_sha256'],start_epoch=start,end_epoch=start+duration,drain_seconds=drain))
    finally:
        if child.poll() is None:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
if __name__=='__main__':main()
