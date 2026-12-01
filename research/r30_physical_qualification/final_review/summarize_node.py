"""Summarize retained node and cgroup sources without residual attribution."""
import csv
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
R30 = HERE.parent
manifest = json.loads((R30 / "registration/Q05_RETRY1_REGISTERED.json").read_text())
alloc = manifest["node_occupancy"]
rows = []
memory_rows = []
summary = {}
for attempt in ("first", "retry"):
    with (HERE / f"{attempt}_node_cpu_series.csv").open(newline="") as f:
        cpu = list(csv.DictReader(f))
    with (HERE / f"{attempt}_node_metrics_windows.csv").open(newline="") as f:
        metrics = list(csv.DictReader(f))
    raw_doc = json.loads((HERE / f"{attempt}_node_cadvisor_raw.json").read_text())
    raw = raw_doc["series"]
    exposure_start, exposure_end = raw_doc["start"], raw_doc["end"]
    categories = defaultdict(list)
    for row in cpu: categories[(row["node"], row["category"])].append(row)
    for (node, category), group in sorted(categories.items()):
        complete = [r for r in group if not r["missing_reason"]]
        rows.append({"attempt": attempt, "node": node, "category": category,
                     "observed_container_series": len(group), "bounded_container_series": len(complete),
                     "cpu_core_seconds_lower_observed_cgroups": sum(float(r["cpu_core_seconds_lower"]) for r in complete),
                     "cpu_core_seconds_upper_observed_cgroups": sum(float(r["cpu_core_seconds_upper"]) for r in complete),
                     "whole_node_or_host_process_total": "unavailable"})
    def ident(labels): return tuple(sorted((k, v) for k, v in labels.items() if k != "__name__"))
    source = {ident(s["metric"]): {float(t): float(v) for t, v in s["values"]}
              for s in raw["memory_source"]}
    by_category = defaultdict(list)
    for series in raw["memory"]:
        labels = series["metric"]
        category = ("istio_proxy" if labels.get("container") == "istio-proxy" else "application") \
            if labels.get("namespace") == "online-boutique" else "other_pod_cgroup"
        by_category[(labels.get("node"), category)].append(series)
    for (node, category), group in sorted(by_category.items()):
        per_series = []
        for series in group:
            stamps = source.get(ident(series["metric"]), {})
            per_series.append({float(t): float(v) for t, v in series["values"]
                               if exposure_start <= float(t) <= exposure_end and
                               float(t) in stamps and 0 <= float(t)-stamps[float(t)] <= 30})
        common = set.intersection(*(set(x) for x in per_series)) if per_series else set()
        sums = [sum(x[t] for x in per_series) for t in sorted(common)]
        memory_rows.append({"attempt": attempt, "node": node, "category": category,
                            "observed_container_series": len(group),
                            "complete_query_grid_points": len(common),
                            "min_observed_cgroup_working_set_bytes": min(sums) if sums else None,
                            "max_observed_cgroup_working_set_bytes": max(sums) if sums else None,
                            "host_process_memory_included": False,
                            "source_age_ceiling_seconds": 30})
    summary[attempt] = {}
    for node in sorted({r["node"] for r in metrics}):
        selected = [r for r in metrics if r["node"] == node]
        cpu_alloc = float(alloc[node]["allocatable"]["cpu"])
        mem_alloc = float(alloc[node]["allocatable"]["memory"][:-2]) * 1024
        summary[attempt][node] = {"accepted_node_samples": len(selected),
                                  "max_accepted_cpu_cores": max(float(r["cpu_cores"]) for r in selected),
                                  "max_accepted_cpu_fraction": max(float(r["cpu_cores"]) / cpu_alloc for r in selected),
                                  "max_accepted_memory_bytes": max(float(r["memory_bytes"]) for r in selected),
                                  "max_accepted_memory_fraction": max(float(r["memory_bytes"]) / mem_alloc for r in selected),
                                  "max_cpu_ceiling_fraction": manifest["q_node_safety"]["max_cpu_usage_fraction"],
                                  "max_memory_ceiling_fraction": manifest["q_node_safety"]["max_memory_usage_fraction"],
                                  "exact_abort_sample_included": False}
with (HERE / "node_category_cpu_bounds.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader(); writer.writerows(rows)
with (HERE / "node_category_memory_observed.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(memory_rows[0]))
    writer.writeheader(); writer.writerows(memory_rows)
(HERE / "node_usage_summary.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary))
