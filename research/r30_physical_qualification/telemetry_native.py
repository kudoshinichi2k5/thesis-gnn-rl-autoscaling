"""Attach true Prometheus source timestamps to E24 query-range counter series."""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request


COUNTERS = ("cpu_seconds_raw", "throttled_periods_raw", "total_periods_raw", "throttled_seconds_raw")


def identity(labels):
    return tuple(sorted((k, v) for k, v in labels.items() if k != "__name__"))


def enrich(base, namespace, telemetry, queries, fetch=None):
    if fetch is None:
        def fetch(url):
            with urllib.request.urlopen(url, timeout=15) as response:
                return json.load(response)
    audit = {"source_timestamp_missing": {}, "duplicate_series": {}, "counter_resets": {},
             "source_samples": {}}
    for key in COUNTERS:
        raw = telemetry.get("series", {}).get(key, [])
        if not raw:
            audit["source_timestamp_missing"][key] = "raw_series_absent"
            continue
        query = "timestamp(" + queries[key] + ")"
        url = base.rstrip("/") + "/api/v1/query_range?" + urllib.parse.urlencode({
            "query": query, "start": telemetry["start"], "end": telemetry["end"],
            "step": telemetry["step_s"]})
        response = fetch(url)
        if response.get("status") != "success":
            audit["source_timestamp_missing"][key] = "timestamp_query_failed"
            continue
        stamps = {}
        for series in response.get("data", {}).get("result", []):
            ident = identity(series["metric"])
            if ident in stamps: audit["duplicate_series"].setdefault(key, []).append(str(ident))
            stamps[ident] = {float(t): float(v) for t, v in series.get("values", [])}
        seen = set()
        count = 0
        resets = 0
        for series in raw:
            ident = identity(series["metric"])
            if ident in seen: audit["duplicate_series"].setdefault(key, []).append(str(ident))
            seen.add(ident)
            source = stamps.get(ident)
            if not source:
                audit["source_timestamp_missing"].setdefault(key, []).append(str(ident))
                continue
            unique = {}
            for grid, value in series.get("values", []):
                source_epoch = source.get(float(grid))
                if source_epoch is None or not math.isfinite(source_epoch):
                    audit["source_timestamp_missing"].setdefault(key, []).append(str(ident))
                    continue
                number = float(value)
                if source_epoch in unique and unique[source_epoch] != number:
                    audit["duplicate_series"].setdefault(key, []).append(str(ident))
                unique[source_epoch] = number
            pairs = sorted(unique.items())
            series["source_values"] = pairs
            count += len(pairs)
            resets += sum(pairs[i][1] < pairs[i-1][1] for i in range(1, len(pairs)))
        audit["source_samples"][key] = count
        audit["counter_resets"][key] = resets
    telemetry["native_source_audit"] = audit
    return telemetry
