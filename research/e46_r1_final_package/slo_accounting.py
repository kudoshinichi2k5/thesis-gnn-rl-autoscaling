"""Offline start-cohort accounting. No model, network, or cluster operations.
Input CSV requires a unique operation identifier, t_start/t_end (epoch seconds),
latency_ms, status, error, censored_at. Blank end or active censor means unresolved.
Explicitly map source columns before using this contract on a new log schema.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def finite(x, name):
    try:
        y = float(x)
    except (ValueError, TypeError):
        raise ValueError(f'invalid {name}: {x!r}') from None
    if not math.isfinite(y):
        raise ValueError(f'nonfinite {name}')
    return y


def flagged(x):
    return str(x or '').strip().lower() not in ('', '0', '0.0', 'false', 'none', 'null', 'nan')


def quantile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    i = (len(xs)-1)*p
    j = int(i)
    return xs[j] + (xs[min(j+1,len(xs)-1)]-xs[j])*(i-j)


def evaluate(rows, lo, hi, id_column, threshold=500.0):
    lo, hi, threshold = finite(lo,'lo'), finite(hi,'hi'), finite(threshold,'threshold')
    if hi <= lo or threshold <= 0:
        raise ValueError('invalid cohort or threshold')
    seen = set(); latencies = []; success_latencies = []
    n = late = errors = unresolved = unknown_status = 0
    known_bad = good = 0
    required = {id_column,'t_start','t_end','latency_ms','status','error','censored_at'}
    for r in rows:
        if not required.issubset(r):
            raise ValueError(f'missing columns: {required-set(r)}')
        ident = str(r[id_column] or '').strip()
        if not ident or ident in seen:
            raise ValueError('empty or duplicate operation id')
        seen.add(ident)
        start = finite(r['t_start'],'t_start')
        if not lo <= start < hi:
            continue
        n += 1
        error = flagged(r['error'])
        raw_status = str(r['status'] or '').strip()
        status = None
        if raw_status:
            s = finite(raw_status,'status')
            if s != int(s) or not (s==0 or 100<=s<=599):
                raise ValueError('invalid HTTP status')
            status = int(s)
        error = error or (status is not None and status >=400)
        errors += int(error)
        end = None if not str(r['t_end'] or '').strip() else finite(r['t_end'],'t_end')
        if end is not None and end < start:
            raise ValueError('end precedes start')
        resolved = end is not None and not flagged(r['censored_at'])
        is_late = False
        if resolved:
            lat = finite(r['latency_ms'],'latency_ms')
            if lat < 0:
                raise ValueError('negative latency')
            latencies.append(lat)
            is_late = lat > threshold
            late += int(is_late)
        else:
            unresolved += 1
        success = resolved and not error and status is not None and 200 <= status < 400
        if resolved and not error and not success:
            unknown_status += 1
        if success:
            success_latencies.append(lat)
        known_bad += int(error or is_late)
        good += int(success and not is_late)
    unknown = n-known_bad-good
    assert unknown >= 0 and len(latencies)+unresolved==n
    def frac(a,b): return a/b if b else None
    return dict(starts=n, resolved_latency=len(latencies), late=late, errors=errors,
                unresolved=unresolved, resolved_unknown_success=unknown_status,
                latency_violation_fraction_resolved=frac(late,len(latencies)),
                late_fraction_all_lower=frac(late,n),
                late_fraction_all_upper=frac(late+unresolved,n),
                observed_successful_within_deadline=good,
                known_late_or_error=known_bad, unknown_combined_outcome=unknown,
                combined_bad_fraction_lower=frac(known_bad,n),
                combined_bad_fraction_upper=frac(known_bad+unknown,n),
                completed_latency_p95_ms=quantile(latencies,.95),
                successful_latency_p95_ms=quantile(success_latencies,.95),
                threshold_ms=threshold, cohort_start=lo, cohort_end=hi)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path);p.add_argument('--id-column',required=True)
    p.add_argument('--start',type=float,required=True);p.add_argument('--end',type=float,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    with a.csv.open(encoding='utf-8-sig',newline='') as f:
        result=evaluate(csv.DictReader(f),a.start,a.end,a.id_column)
    result['input_sha256']=hashlib.sha256(a.csv.read_bytes()).hexdigest()
    with a.out.open('x',encoding='utf-8') as f:
        json.dump(result,f,indent=2,allow_nan=False)

if __name__=='__main__':main()
