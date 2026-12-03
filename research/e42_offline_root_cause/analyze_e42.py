#!/usr/bin/env python3
"""E42 offline, raw-data-only analysis of the E41 factual SLO discrepancy.

No fitting, cluster access, model loading, or sealed-test input is performed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

SERVICES = ["frontend", "adservice", "cartservice", "checkoutservice", "currencyservice",
            "emailservice", "paymentservice", "productcatalogservice", "recommendationservice",
            "redis-cart", "shippingservice"]
WINDOW = 10
THRESHOLD = 500.0


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def quantile(values, q):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return values[lo] if lo == hi else values[lo] + (values[hi] - values[lo]) * (k - lo)


def write_csv(path: Path, rows, fields=None):
    fields = fields or (list(rows[0]) if rows else [])
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


def load_run(root: Path, run_id: str):
    base = root / run_id
    meta = json.loads((base / "meta.json").read_text(encoding="utf-8-sig"))
    profile = meta.get("profiling", {})
    origin = float(meta["start"] - meta["start"] % WINDOW)
    target = run_id in {"294e916740b8975d3498", "37bac30acf5e38fa82af"}
    by_bin = defaultdict(lambda: [0, 0])
    target_requests = defaultdict(list)
    for r in read_csv(base / "client_requests.csv"):
        if r.get("censored_at"):
            continue
        start, end, latency = float(r["t_start"]), float(r["t_end"]), float(r["latency_ms"])
        if not (math.isfinite(start) and math.isfinite(end) and math.isfinite(latency)):
            continue
        b = int((start - origin) // WINDOW)
        late = int(latency > THRESHOLD); by_bin[b][0] += 1; by_bin[b][1] += late
        if target:
            target_requests[b].append((r["endpoint"], start, end, latency, late, int(float(r.get("redirect_count") or 0)), int(bool(r.get("error"))) or int(str(r.get("status")) >= "400")))
    sessions = []
    if target:
        for s in read_csv(base / "sessions.csv"):
            try: sessions.append((float(s.get("actual_start_ts") or "nan"),float(s.get("end_ts") or "nan")))
            except ValueError: pass
    node = defaultdict(dict)
    for r in read_csv(base / "node_metrics.csv"):
        node[float(r["timestamp"])][r["service"]] = r
    return {"id": run_id, "base": base, "origin": origin, "profile": profile,
            "by_bin": by_bin, "target_requests": target_requests, "sessions": sessions, "node": node,
            "family": str(meta.get("scenario") or profile.get("scenario", "")).lower(),
            "trace": str(meta.get("trace_sha256") or profile.get("trace_sha256") or profile.get("trace_sha") or "")}


def availability(run, bin_id):
    stamp = run["origin"] + bin_id * WINDOW
    candidates = [t for t in run["node"] if t <= stamp]
    if not candidates: return None
    record = run["node"][max(candidates)]
    if not all(s in record for s in SERVICES): return None
    return tuple(int(round(float(record[s]["replicas"]))) for s in SERVICES)


def span_summary(run, bin_id):
    """Aggregate only a requested bin; client rows cannot be joined to traces."""
    low, high = run["origin"] + bin_id * WINDOW, run["origin"] + (bin_id + 1) * WINDOW
    latencies = []
    with (run["base"] / "jaeger_server_spans.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            timestamp = float(r["timestamp"])
            if low <= timestamp < high:
                latencies.append(float(r["latency_ms"]))
    return len(latencies), quantile(latencies, .95)


def bin_summary(run, bin_id):
    aggregate = run["by_bin"].get(bin_id)
    if not aggregate: return None
    start, end = run["origin"] + bin_id * WINDOW, run["origin"] + (bin_id + 1) * WINDOW
    sessions = 0
    for a, z in run["sessions"]:
        if math.isfinite(a) and math.isfinite(z) and a < end and z > start: sessions += 1
    n, late = aggregate
    record = run["node"].get(start, {})
    cpu = sum(float(record[s]["cpu_cores"]) for s in SERVICES if s in record)
    throttle = sum(float(record[s]["cpu_throttle_ratio"]) for s in SERVICES if s in record) / len(record) if record else None
    return {"run_id": run["id"], "family": run["family"], "trace_sha": run["trace"], "bin": bin_id,
            "window_start": start, "starts": n, "late_500": late, "risk_500": late / n,
            "sessions_overlapping": sessions if run["sessions"] else None,
            "redirects": sum(r[5] for r in run["target_requests"].get(bin_id, [])) if run["target_requests"] else None,
            "errors": sum(r[6] for r in run["target_requests"].get(bin_id, [])) if run["target_requests"] else None, "total_cpu_cores": cpu,
            "mean_cpu_throttle_ratio": throttle, "available_replicas": ";".join(map(str, availability(run, bin_id) or ())),
            "jaeger_server_spans": None, "jaeger_server_span_p95_ms": None}


def endpoint_rows(a, b, bin_id):
    data = []
    for label, run in (("A", a), ("B", b)):
        grouped = defaultdict(list)
        for r in run["target_requests"][bin_id]: grouped[r[0]].append(r)
        for endpoint, x in grouped.items():
            data.append({"run": label, "run_id": run["id"], "bin": bin_id, "endpoint": endpoint,
                         "starts": len(x), "late_500": sum(q[4] for q in x),
                         "risk_500": sum(q[4] for q in x) / len(x),
                         "p50_ms": quantile([q[3] for q in x], .5), "p95_ms": quantile([q[3] for q in x], .95),
                         "redirects": sum(q[5] for q in x), "errors": sum(q[6] for q in x)})
    return data


def decomposition(a_rows, b_rows):
    aa = {x["endpoint"]: x for x in a_rows}; bb = {x["endpoint"]: x for x in b_rows}
    n_a, n_b = sum(x["starts"] for x in aa.values()), sum(x["starts"] for x in bb.values())
    out = []
    for endpoint in sorted(set(aa) | set(bb)):
        x, y = aa.get(endpoint), bb.get(endpoint)
        pa = (x["starts"] / n_a) if x else 0.; pb = (y["starts"] / n_b) if y else 0.
        ra, rb = (x["risk_500"] if x else 0.), (y["risk_500"] if y else 0.)
        out.append({"endpoint": endpoint, "share_a": pa, "share_b": pb, "risk_a": ra, "risk_b": rb,
                    "composition_contribution_pp": (pb - pa) * ra * 100,
                    "within_endpoint_contribution_pp": pb * (rb - ra) * 100})
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--data-root", type=Path, required=True); ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(); out = args.out; out.mkdir(parents=True, exist_ok=True)
    # Inspect metadata first, then load the large raw span files only for the D1 TRAIN study runs.
    run_ids = []
    for p in args.data_root.iterdir():
        if not p.is_dir() or not (p / "meta.json").exists():
            continue
        meta = json.loads((p / "meta.json").read_text(encoding="utf-8-sig"))
        profile = meta.get("profiling", {})
        if str(meta.get("split") or profile.get("split", "")).lower() == "train" and str(meta.get("role") or profile.get("role", "study")).lower() == "study":
            run_ids.append(p.name)
    run_ids.sort()
    runs = {rid: load_run(args.data_root, rid) for rid in run_ids}
    a, b = runs["294e916740b8975d3498"], runs["37bac30acf5e38fa82af"]
    assert a["by_bin"][75][0] == b["by_bin"][75][0] == 478
    assert a["by_bin"][75][1] == 97 and b["by_bin"][75][1] == 403
    assert availability(a, 75) == availability(b, 75) == (3,1,2,1,2,1,1,2,2,1,1)

    summaries = [bin_summary(r, bi) for r in runs.values() for bi in sorted(r["by_bin"]) if bin_summary(r, bi)]
    # Add aggregate tracing evidence only for the pre-specified target bin.
    for item in summaries:
        if item["bin"] == 75 and item["run_id"] in {a["id"], b["id"]}:
            item["jaeger_server_spans"], item["jaeger_server_span_p95_ms"] = span_summary(runs[item["run_id"]], 75)
    write_csv(out / "all_complete_bin_summaries.csv", summaries)
    # Exact E41 matching: same family and trace; availability exact; start counts within 2% of smaller count.
    pairs = []
    for i, ra in enumerate(runs.values()):
        for rb in list(runs.values())[i + 1:]:
            if ra["family"] != rb["family"] or not ra["trace"] or ra["trace"] != rb["trace"]: continue
            for bi in sorted(set(ra["by_bin"]) & set(rb["by_bin"])):
                sa, sb = bin_summary(ra, bi), bin_summary(rb, bi)
                if not sa or not sb or availability(ra,bi) != availability(rb,bi): continue
                if min(sa["starts"],sb["starts"]) <= 0 or abs(sa["starts"]-sb["starts"])/min(sa["starts"],sb["starts"]) > .02: continue
                pairs.append({"run_a":ra["id"],"run_b":rb["id"],"family":ra["family"],"trace_sha":ra["trace"],"bin":bi,
                              "starts_a":sa["starts"],"starts_b":sb["starts"],"late_a":sa["late_500"],"late_b":sb["late_500"],
                              "risk_gap_pp":(sb["risk_500"]-sa["risk_500"])*100,"abs_risk_gap_pp":abs(sb["risk_500"]-sa["risk_500"])*100,
                              "available_replicas":sa["available_replicas"]})
    write_csv(out / "e41_matched_bins_recomputed.csv", pairs)
    selected = [p for p in pairs if {p["run_a"],p["run_b"]} == {a["id"],b["id"]} and p["bin"] == 75]
    assert len(selected) == 1
    erows = endpoint_rows(a,b,75); write_csv(out / "bin75_endpoint_composition.csv", erows)
    decomp = decomposition([x for x in erows if x["run"]=="A"],[x for x in erows if x["run"]=="B"]); write_csv(out / "bin75_gap_decomposition.csv",decomp)
    service = []
    for label, run in (("A",a),("B",b)):
        record=run["node"].get(run["origin"]+750,{})
        for s in SERVICES:
            if s in record:
                x=record[s]; service.append({"run":label,"run_id":run["id"],"bin":75,"service":s,"cpu_cores":x["cpu_cores"],"cpu_throttle_ratio":x["cpu_throttle_ratio"],"replicas":x["replicas"],"replicas_desired":x["replicas_desired"],"restarts_total":x["restarts_total"]})
    write_csv(out / "bin75_service_cpu_replicas.csv",service)
    # Capacity events are retained as raw-derived lifecycle evidence, but no causal attribution is made.
    lifecycle=[]
    for label,run in (("A",a),("B",b)):
        for line in (run["base"]/'capacity_events.jsonl').read_text(encoding='utf-8').splitlines():
            x=json.loads(line)
            if abs(float(x.get("epoch",-1))-(run["origin"]+750)) <= 20:
                lifecycle.append({"run":label,"run_id":run["id"],"event_kind":x.get("kind"),"epoch":x.get("epoch"),"raw_json":json.dumps(x,sort_keys=True)})
    write_csv(out / "bin75_replica_lifecycle_events.csv",lifecycle)
    evidence={"schema":"e42_offline_root_cause_evidence_v1","scope":"D1 TRAIN only; no fit/model/cluster/test access","threshold_ms":THRESHOLD,
              "target":{"bin":75,"run_a":a["id"],"run_b":b["id"],"starts_each":478,"late_a":97,"late_b":403},
              "inputs":{f"{rid}/{name}":sha256(r["base"]/name) for rid,r in runs.items() for name in ["meta.json","client_requests.csv","sessions.csv","node_metrics.csv","capacity_events.jsonl","jaeger_server_spans.csv"]},
              "matched_pair_count":len(pairs),"analysis":"descriptive decomposition; no causal estimate or correction selected"}
    (out/"reproducibility_manifest.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")

if __name__ == "__main__": main()
