#!/usr/bin/env python3
"""M7.3-B2 read-only evidence triage: timestamp, edge-lag, READY around actions.

No TEST access, no training, no fitting using VALID, no changes to simulator.
Requires only the Python standard library.

Example from the repository root:
  python3 M73_B2_ROOT_CAUSE_PROBE.py \
    --evidence artifacts/handoffs/m7-3/M73_FULL2100_EVIDENCE.zip \
    --repo . \
    --out artifacts/m73_b2_root_cause_probe.json
"""
from __future__ import annotations
import argparse
from collections import defaultdict
import csv
import io
import json
from pathlib import Path
from statistics import mean, median
from zipfile import ZipFile

RUN_PATHS = {
    "train": "dataset/digital-twin-calibration-v2-official-v6-2-rsync/294e916740b8975d3498",
    "valid": "artifacts/handoffs/gatgru-ppo105d/D1_VALID_2d98c92cf406e07a4533_EVIDENCE/2d98c92cf406e07a4533",
}
EXPECTED = {"train": "train", "valid": "validation"}


def _read_csv_from_zip(z, path):
    return list(csv.DictReader(io.StringIO(z.read(path).decode("utf-8-sig"))))


def _finite_float(val):
    try:
        x = float(val)
        return x if x == x and abs(x) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _corr(xs, ys):
    if len(xs) < 5:
        return None
    xm, ym = mean(xs), mean(ys)
    dx = sum((x-xm)**2 for x in xs)
    dy = sum((y-ym)**2 for y in ys)
    return (sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/(dx*dy)**0.5) if dx > 0 and dy > 0 else None


def lag_metrics(rows, lag):
    # Join real edge at t to simulated edge originally indexed at t - lag*10.
    real = {}
    sim = {}
    for row in rows:
        edge = (row["source"], row["target"])
        t = int(row["start_sec"])
        r = _finite_float(row["real_Jaeger_sampled_call_count"])
        s = _finite_float(row["declared_stage_starts_DIAGNOSTIC_NOT_JAEGER"])
        if r is not None:
            real[(edge,t)] = r
        if s is not None:
            sim[(edge,t+10*lag)] = s
    grouped = defaultdict(list)
    for k, observed in real.items():
        if k in sim:
            grouped[k[0]].append((sim[k], observed))
    correlations=[]
    for edge, paired in grouped.items():
        if len(paired) >= 40:
            cor = _corr([p[0] for p in paired], [p[1] for p in paired])
            if cor is not None:
                correlations.append(cor)
    return {"shift_simulated_timestamps_seconds": lag*10,
            "median_within_edge_pearson": median(correlations) if correlations else None,
            "edge_series_with_valid_correlation": len(correlations),
            "paired_edge_rows": sum(len(x) for x in grouped.values())}


def raw_clock_report(run_dir, split):
    """Report raw timestamps without guessing what timestamp means."""
    if not run_dir.exists():
        return {"available":False, "path":str(run_dir)}
    with (run_dir/"meta.json").open(encoding="utf-8-sig") as f:
        meta=json.load(f)
    actual=meta.get("profiling",{}).get("split")
    if actual!=EXPECTED[split]:
        raise ValueError("Refusing access to unexpected or sealed split: "+repr(actual))
    start=float(meta["start"])
    out={"available":True,"run_id":meta.get("run_id"),"split":actual,
         "source_scenario":meta.get("scenario"),"meta_start_epoch":start,
         "raw_timestamp_phase_is_not_a_span_start_end_proof":True,"files":{}}
    for filename in ("node_metrics.csv","service_metrics.csv","edge_metrics.csv"):
        f=run_dir/filename
        if not f.exists():
            out["files"][filename]={"exists":False};continue
        phases=defaultdict(int)
        offsets=[]
        first_rows=[]
        with f.open(newline="",encoding="utf-8-sig") as fp:
            for row in csv.DictReader(fp):
                t=_finite_float(row.get("timestamp"))
                if t is None or t<start-8 or t>start+2108:
                    continue
                phase=round((t-start)%10,3)
                phases[str(phase)]+=1
                if len(first_rows)<3:
                    first_rows.append({"seconds_since_meta_start":round(t-start,3),
                                       "service":row.get("service"),
                                       "source":row.get("source"),"target":row.get("target")})
                offsets.append(t)
        out["files"][filename]={"exists":True,"matched_rows":len(offsets),
             "modulo_10s_phase_counts":dict(sorted(phases.items(),key=lambda kv:-kv[1])[:8]),
             "first_rows":first_rows,
             "earliest_sec_since_start": min(offsets)-start if offsets else None,
             "latest_sec_since_start": max(offsets)-start if offsets else None}
    return out


def audit(evidence, repo):
    result={"schema":"m73_b2_root_cause_probe_v1","analysis_type":"READ_ONLY_DIAGNOSTIC",
       "training_authorized":False,"forbidden_inferences":[
          "lag is NOT permission to shift training timestamps",
          "ratio is NOT a tracing sampling probability",
          "source-guided stage metrics are NOT Jaeger-equivalent",
          "VALID is a frozen diagnostic holdout, not a fitting population"]}
    with ZipFile(evidence) as z:
        names=set(z.namelist())
        required={f"{split}/{f}" for split in ("train","valid")
                 for f in ("replay_report.json","observation_windows.csv","real_edge_telemetry_separate_domain.csv")}
        required.add("m73_b_train_valid_report.json")
        if not required.issubset(names):
            raise ValueError("Missing expected evidence: "+str(sorted(required-names)))
        summary=json.loads(z.read("m73_b_train_valid_report.json"))
        if summary.get("ppo_105d_training_authorized") is not False:
            raise ValueError("Unexpected authorization state; refuse analysis")
        rows_by_split={}
        for split in ("train","valid"):
            meta=json.loads(z.read(f"{split}/replay_report.json"))
            if meta.get("split")!=EXPECTED[split]:
                raise ValueError("Sealed/unexpected split in replay report")
            edge=_read_csv_from_zip(z,f"{split}/real_edge_telemetry_separate_domain.csv")
            node=_read_csv_from_zip(z,f"{split}/observation_windows.csv")
            rows_by_split[split]=edge
            actions=meta.get("action_times_within_replay",[])
            mismatches=[]
            cpu_errors=[]
            for row in node:
                real_ready=_finite_float(row.get("real_available_replicas"))
                sim_ready=_finite_float(row.get("sim_ready_replicas"))
                a=_finite_float(row.get("real_cpu_cores"))
                b=_finite_float(row.get("sim_cpu_cores_40s"))
                if a is not None and b is not None:cpu_errors.append(abs(a-b))
                if real_ready is not None and sim_ready is not None and real_ready!=sim_ready:
                    t=int(row["start_sec"])
                    distance=min((abs(t-at) for at in actions),default=None)
                    mismatches.append({"start_sec":t,"service":row["service"],"real_ready":real_ready,
                                       "sim_ready":sim_ready,"nearest_action_distance_seconds":distance})
            result[split]={"run_id":meta.get("run_id"),"scenario":meta.get("source_scenario"),
               "recorded_actions_seconds":actions,"ready_mismatches":mismatches,
               "ready_mismatch_count":len(mismatches),"ready_mismatches_within_70s":sum(
                   x["nearest_action_distance_seconds"] is not None and x["nearest_action_distance_seconds"]<=70 for x in mismatches),
               "cpu_mae_cores":mean(cpu_errors) if cpu_errors else None,
               "edge_count":len(edge),"node_count":len(node),
               "lags":{"simulated_shift_seconds_signed": [lag_metrics(edge,lag) for lag in range(-5,6)]},
               "raw_clocks":raw_clock_report(repo/RUN_PATHS[split],split)}
        # Selection is strictly TRAIN-only; VALID measured at same selected shift.
        candidates=result["train"]["lags"]["simulated_shift_seconds_signed"]
        chosen=max((x for x in candidates if x["median_within_edge_pearson"] is not None),
                   key=lambda x:x["median_within_edge_pearson"])
        lag=chosen["shift_simulated_timestamps_seconds"]//10
        result["train_selected_diagnostic_shift_seconds"]=lag*10
        result["valid_correl_at_train_selected_shift"]=lag_metrics(rows_by_split["valid"],lag)
        result["valid_correl_at_original_shift"]=lag_metrics(rows_by_split["valid"],0)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence',type=Path,required=True)
    p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--out',type=Path,default=Path('artifacts/m73_b2_root_cause_probe.json'))
    a=p.parse_args()
    result=audit(a.evidence,a.repo)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print('WROTE:',a.out)
    for split in ('train','valid'):
        x=result[split]
        print(split.upper(),'CPU MAE',round(x['cpu_mae_cores'],4),
            'READY mismatches',x['ready_mismatch_count'],
            'of which near action <=70s:',x['ready_mismatches_within_70s'],
            'RAW_CLOCKS_AVAILABLE',x['raw_clocks']['available'])
    print('TRAIN_SELECTED_SIMULATED_SHIFT_SECONDS:',result['train_selected_diagnostic_shift_seconds'])
    print('VALID_CORR_AT_TRAIN_SELECTED_SHIFT:',round(result['valid_correl_at_train_selected_shift']['median_within_edge_pearson'],3))
    print('PPO_105D_TRAINING_AUTHORIZED: False')

if __name__=='__main__':main()
