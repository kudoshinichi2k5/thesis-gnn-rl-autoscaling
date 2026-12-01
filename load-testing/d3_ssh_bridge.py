#!/usr/bin/env python3
"""node-app bridge: launch existing Locust on node-loadgen and transfer evidence.

Only intended as --workload-command for an explicitly approved D3 pilot.
SSH host keys must already be trusted. No K8s access here; no auto-approval.
"""
from __future__ import annotations
import argparse
import os
import re
import shlex
import subprocess
import sys
import signal
import time
from pathlib import Path
from urllib.parse import urlsplit

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from d3_e2e_contract import EvidenceError, verify_start, verify_final


def _safe_id(value: str) -> str:
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',value) or value in {'.','..'}:
        raise EvidenceError('invalid run/pair ID')
    return value


def _copy_remote(host: str, remote: str, local: Path, identity: str|None) -> bool:
    args=['scp','-B','-q','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
          '-o','ConnectTimeout=5','-o','NumberOfPasswordPrompts=0']
    if identity:
        args+=['-i',identity]
    args +=[f'{host}:{remote}',str(local)+'.tmp-d3']
    try:
        done=subprocess.run(args,timeout=10,stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,check=False)
        if done.returncode != 0:
            return False
        os.replace(str(local)+'.tmp-d3',local)
        return True
    except (OSError,subprocess.TimeoutExpired):
        return False


def _remote_clock_bound(host: str, identity: str|None, run_id: str) -> dict:
    """SSH midpoint clock bound. Uncertain or stale time is NO-GO."""
    import json
    opts=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
          '-o','ConnectTimeout=5']
    if identity:
        opts+=['-i',identity]
    cmd=opts+[host, "python3 -c 'import time;print(time.time_ns())'"]
    measured=[]
    for _ in range(5):
        a=time.time_ns()
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=8,check=False)
        b=time.time_ns()
        if result.returncode != 0:
            raise EvidenceError('failed verified SSH clock probe')
        try: remote=int(result.stdout.strip())
        except ValueError as exc:raise EvidenceError('invalid remote clock reply') from exc
        delay=b-a
        measured.append((delay,(a+b)//2-remote,b))
    delay,offset,at=min(measured,key=lambda x:x[0])
    # Includes midpoint network asymmetry uncertainty; assumes bounded remote
    # command execution after network arrival. Conservative max 1 sec.
    uncertainty=delay//2+2_000_000
    if uncertainty>1_000_000_000:
        raise EvidenceError('cross-VM clock bound exceeds 1 second')
    return {'schema':'d3_ssh_midpoint_bound_v1','d3_run_id':run_id,
            'remote_to_local_wall_offset_ns':offset,
            'uncertainty_bound_ns':uncertainty,'sampled_local_wall_ns':at,
            'roundtrip_ns':delay,'transport':'verified_ssh_host_key'}


def _handle_shutdown(signum, _frame):
    raise EvidenceError(f"controlled shutdown signal {signum}")

def main() -> int:
    signal.signal(signal.SIGTERM, _handle_shutdown)
    signal.signal(signal.SIGINT, _handle_shutdown)
    ap=argparse.ArgumentParser()
    ap.add_argument('host', help='verified SSH user@host')
    ap.add_argument('--remote-workdir',default='/home/ubuntu/load-testing')
    ap.add_argument('--remote-results-base',default='/home/ubuntu/load-testing/results')
    ap.add_argument('frontend_url')
    ap.add_argument('--ssh-identity',default=None)
    ap.add_argument('--startup-timeout',type=int,default=60)
    ap.add_argument('--drain-sec',type=int,default=10)
    args=ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.@-]+',args.host):
        ap.error('invalid ssh host')
    if not args.remote_workdir.startswith('/') or not args.remote_results_base.startswith('/'):
        ap.error('remote paths must be absolute')
    parsed=urlsplit(args.frontend_url)
    if parsed.scheme not in ('http','https') or not parsed.netloc:
        ap.error('frontend-url must be valid HTTP(S)')
    e=os.environ
    required=('D3_RUN_ID','D3_PAIR_ID','D3_SCENARIO','D3_SEED',
              'D3_EXPECTED_DURATION_SEC','D3_PLANNED_TRACE_HASH',
              'D3_PLANNED_EVENT_HASH','D3_PLANNED_EVENT_COUNT',
              'D3_START_RECEIPT_PATH','D3_FINAL_RECEIPT_PATH','D3_CLIENT_CSV_PATH')
    absent=[k for k in required if not e.get(k)]
    if absent: raise EvidenceError('missing D3 run context: '+','.join(absent))
    run_id,pair_id=_safe_id(e['D3_RUN_ID']),_safe_id(e['D3_PAIR_ID'])
    remote_out=f"{args.remote_results_base}/d3/{pair_id}/{run_id}"
    remote_script=f"{args.remote_workdir}/d3_remote_runner.py"
    rargs=['python3',remote_script,'--run-live','--run-id',run_id,
           '--pair-id',pair_id,'--scenario',e['D3_SCENARIO'],'--seed',e['D3_SEED'],
           '--duration',e['D3_EXPECTED_DURATION_SEC'],
           '--multiplier',e.get('D3_REGISTERED_MULTIPLIER','1.0'),
           '--expected-trace-hash',e['D3_PLANNED_TRACE_HASH'],
           '--expected-event-hash',e['D3_PLANNED_EVENT_HASH'],
           '--expected-event-count',e['D3_PLANNED_EVENT_COUNT'],
           '--frontend-url',args.frontend_url,'--out-base',args.remote_results_base,
           '--drain-sec',str(args.drain_sec),'--startup-timeout',str(args.startup_timeout)]
    # Server shell receives one fully shell-quoted command (not env inheritance).
    remote_command=' '.join(shlex.quote(x) for x in rargs)
    ssh=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
         '-o','ConnectTimeout=5','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3']
    if args.ssh_identity: ssh+=['-i',args.ssh_identity]
    ssh += [args.host,remote_command]
    target_start=Path(e['D3_START_RECEIPT_PATH'])
    target_final=Path(e['D3_FINAL_RECEIPT_PATH'])
    target_csv=Path(e['D3_CLIENT_CSV_PATH'])
    for target in (target_start,target_final,target_csv):
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists(): raise EvidenceError(f'refusing overwrite of evidence {target}')
    import json
    bound=_remote_clock_bound(args.host,args.ssh_identity,run_id)
    bound_path=target_start.parent/'clock_bound.json'
    if bound_path.exists():raise EvidenceError('refusing existing clock bound artifact')
    temp=bound_path.with_suffix('.json.tmp-d3')
    with temp.open('w',encoding='utf-8') as f:
        json.dump(bound,f,indent=2,sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp,bound_path)
    process=subprocess.Popen(ssh,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
    try:
        deadline=time.monotonic()+args.startup_timeout+10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                error=process.stderr.read()[-1600:] if process.stderr else ''
                raise EvidenceError(f'remote workload exited before START: {error}')
            if _copy_remote(args.host,remote_out+'/start_receipt.json',target_start,args.ssh_identity):
                break
            time.sleep(0.5)
        else:
            raise EvidenceError('remote START receipt timeout')
        # D3 parent independently authenticates fields before scale.
        exitcode=process.wait(timeout=int(e['D3_EXPECTED_DURATION_SEC'])+args.drain_sec+120)
        if exitcode != 0:
            error=process.stderr.read()[-1600:] if process.stderr else ''
            raise EvidenceError(f'node-loadgen exit={exitcode}: {error}')
        if not _copy_remote(args.host,remote_out+'/final_receipt.json',target_final,args.ssh_identity):
            raise EvidenceError('remote FINAL receipt missing')
        if not _copy_remote(args.host,remote_out+'/client_requests.csv',target_csv,args.ssh_identity):
            raise EvidenceError('remote finalized client_requests.csv missing')
        # D3 parent will reverify against registered row, including start identity.
        # Here only check basic file existence to ensure subprocess does not report success early.
        if not target_start.is_file() or not target_final.is_file() or not target_csv.is_file():
            raise EvidenceError('incomplete transferred evidence')
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill()

if __name__=='__main__':
    try: raise SystemExit(main())
    except (EvidenceError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print(f'D3_BRIDGE_ABORT: {exc}',file=sys.stderr)
        raise SystemExit(1)
