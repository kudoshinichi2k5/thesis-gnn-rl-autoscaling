"""Join cAdvisor CPU series to observed Pod UID and container IDs."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def reconcile(pods_json, telemetry_json, out_csv):
    pods = json.loads(Path(pods_json).read_text(encoding="utf-8"))["items"]
    telemetry = json.loads(Path(telemetry_json).read_text(encoding="utf-8"))
    series = telemetry.get("series", {}).get("cpu_seconds_raw", [])
    by_name = {(p["metadata"]["namespace"], p["metadata"]["name"]): p for p in pods}
    actual = {}
    for s in series:
        label = s["metric"]
        key = (label.get("namespace"), label.get("pod"), label.get("container"))
        actual.setdefault(key, []).append(s)
    rows = []
    for pod in pods:
        if pod["metadata"]["namespace"] != "online-boutique": continue
        statuses = {c["name"]: c for c in pod["status"].get("containerStatuses", []) +
                    pod["status"].get("initContainerStatuses", [])}
        expected = [c["name"] for c in pod["spec"].get("containers", [])]
        expected += [c["name"] for c in pod["spec"].get("initContainers", [])
                     if c.get("restartPolicy") == "Always"]
        for container in expected:
            key = (pod["metadata"]["namespace"], pod["metadata"]["name"], container)
            found = actual.get(key, [])
            runtime_id = statuses.get(container, {}).get("containerID", "").split("//")[-1]
            matched = len(found) == 1 and bool(runtime_id) and (
                found[0]["metric"].get("name") == runtime_id or runtime_id in found[0]["metric"].get("id", ""))
            rows.append({"service": pod["metadata"].get("labels", {}).get("app"),
                         "pod_uid": pod["metadata"].get("uid"), "pod": pod["metadata"]["name"],
                         "container": container, "kind": "sidecar" if container == "istio-proxy" else "app",
                         "runtime_container_id": runtime_id, "series_count": len(found),
                         "container_id_match": matched,
                         "source_samples": len(found[0].get("source_values", [])) if found else 0})
    with Path(out_csv).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    return {"expected": len(rows), "matched": sum(r["container_id_match"] for r in rows),
            "missing_or_duplicate": [r["pod"] + "/" + r["container"] for r in rows if not r["container_id_match"]]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pods", required=True)
    p.add_argument("--telemetry", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    print(json.dumps(reconcile(a.pods, a.telemetry, a.out)))
