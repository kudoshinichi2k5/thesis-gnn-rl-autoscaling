"""Read-only Prometheus coverage and source freshness snapshot."""
import argparse
import importlib.util
import json
import pathlib
import time
import urllib.parse
import urllib.request


def api(base, path, params):
    url = base.rstrip("/") + path + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=12) as r:
        return json.load(r)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prometheus", required=True)
    p.add_argument("--namespace", required=True)
    p.add_argument("--out", required=True, type=pathlib.Path)
    a = p.parse_args()
    source = pathlib.Path(__file__).resolve().parents[1] / "e46_r1_final_package" / "source" / "measurement.py"
    spec = importlib.util.spec_from_file_location("e24_measurement", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    a.out.mkdir(parents=True, exist_ok=True)
    now = time.time()
    raw = module.collect(a.prometheus, a.namespace, now - 60, now, step=10)
    (a.out / "prometheus_range_raw.json").write_text(json.dumps(raw, allow_nan=False), encoding="utf-8")
    summary = {"queried_epoch": now, "prometheus": a.prometheus, "namespace": a.namespace,
               "metrics": {}, "server_time": None}
    try:
        payload = api(a.prometheus, "/api/v1/query", {"query": "time()"})
        result = payload["data"]["result"]
        summary["server_time"] = float(result[1] if payload["data"]["resultType"] == "scalar" else result[0]["value"][1])
    except Exception as exc:
        summary["server_time_error"] = str(exc)
    for key, query in module.queries(a.namespace).items():
        item = {"range_series": len(raw["series"].get(key, [])),
                "range_missing_reason": raw["missing"].get(key),
                "last_source_sample_epoch": None, "source_age_seconds": None}
        if key in raw["series"]:
            try:
                expression = query if not query.startswith("rate(") else query[5:query.index("[")]
                payload = api(a.prometheus, "/api/v1/query", {"query": "timestamp(" + expression + ")"})
                vals = [float(x["value"][1]) for x in payload["data"]["result"]]
                if vals:
                    item["last_source_sample_epoch"] = min(vals)
                    item["source_age_seconds"] = time.time() - min(vals)
            except Exception as exc:
                item["freshness_error"] = str(exc)
        summary["metrics"][key] = item
    (a.out / "prometheus_coverage.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"present": sum(v["range_series"] > 0 for v in summary["metrics"].values()),
                      "missing": [k for k, v in summary["metrics"].items() if not v["range_series"]]}))


if __name__ == "__main__": main()
