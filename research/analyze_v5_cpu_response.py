"""Reproduce the matched v5 CPU development check; no fitting or cluster access."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import statistics
import zipfile
from pathlib import Path

V5_SHA256 = "f536a5a6ef58ebe55b633e381e0a3d24270f4e95842f5be54958dbe538ac8951"
WINDOWS = (30, 60, 240, 270, 300, 330, 360)
SLOTS = {
    "HOLD_1": "arm-01-hold-1",
    "UP_1_TO_2": "arm-02-up-1-to-2",
    "HOLD_2": "arm-03-hold-2",
    "DOWN_2_TO_1": "arm-04-down-2-to-1",
}


def _csv(archive, name):
    return list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8-sig"), newline="")))


def _metric(row, name):
    value = row[name]
    if value == "":
        return None
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"invalid {name}")
    return result


def _stable_observations(journal, start, end, offset, uncertainty, expected):
    points = []
    for event in journal:
        inv = event.get("inventory")
        if event.get("kind") != "INVENTORY" or not inv:
            continue
        t = float(inv["observed_epoch"]) + offset
        points.append((t, inv))
    points.sort(key=lambda x: x[0])
    before = [i for i, (t, _) in enumerate(points) if t <= start - uncertainty]
    after = [i for i, (t, _) in enumerate(points) if t >= end + uncertainty]
    if not before or not after:
        return False
    observations = points[before[-1]:after[0] + 1]
    if any(b[0] - a[0] > 8 for a, b in zip(observations, observations[1:])):
        return False
    identities = None
    for _, inv in observations:
        deployments = inv["deployments"]
        if (set(deployments) != set(expected) or inv["physical_total"] > 17
                or inv["physical_total"] != sum(item["physical"] for item in deployments.values())):
            return False
        current = {}
        for name, count in expected.items():
            item = deployments[name]
            if (item["desired"], item["ready"], item["physical"], item["pending"], item["terminating"]) != (
                    count, count, count, 0, 0):
                return False
            if len(set(item["pod_uids"])) != count:
                return False
            current[name] = (item["uid"], item["template_sha256"], tuple(sorted(item["pod_uids"])))
        if identities is not None and current != identities:
            return False
        identities = current
    return True


def analyze(path):
    path = Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != V5_SHA256:
        raise ValueError("unapproved v5 archive")
    output = {"schema": "v5-cpu-response-check-v1", "archive_sha256": V5_SHA256,
              "arms": {}, "comparisons": {}, "independent_trace_groups": 1,
              "interpretation": [
                  "Fixed arm order was not randomized; one trace is development evidence.",
                  "CPU is app-container usage excluding Istio proxy; raw frontend counters identify server.",
                  "Actual HPA metric population and complete per-Pod coverage require live verification.",
                  "Raw counter exports can retain a stopped Pod series; inspect deltas, not series count alone.",
                  "Prometheus-to-driver clock offset is unbounded; window alignment is nominal.",
                  "30s CPU is a Prometheus rate window, not latent unconstrained demand.",
                  "Windows are repeated measurements of one trace, not independent samples.",
              ]}
    with zipfile.ZipFile(path) as archive:
        prefix = next(n.rsplit("/", 1)[0] + "/" for n in archive.namelist()
                      if n.endswith("/execution_manifest.json"))
        manifest = json.loads(archive.read(prefix + "execution_manifest.json"))
        if manifest["status"] != "COMPLETE_RESTORED":
            raise ValueError("v5 execution did not complete and restore")
        arms = {arm["arm"]: arm for arm in manifest["arms"]}
        if set(arms) != set(SLOTS):
            raise ValueError("unexpected v5 arms")
        trace_hashes, rate_hashes = set(), set()
        for name, slot in SLOTS.items():
            root = prefix + slot + "/"
            arm = arms[name]
            trace_hashes.add(hashlib.sha256(archive.read(root + "arrival_trace.csv")).hexdigest())
            rate_hashes.add(hashlib.sha256(archive.read(root + "designed_rate.csv")).hexdigest())
            driver_bytes = archive.read(root + "driver_report.json")
            if hashlib.sha256(driver_bytes).hexdigest() != arm["driver_report_sha256"]:
                raise ValueError("driver report hash differs from manifest")
            driver = json.loads(driver_bytes)
            origin = driver["trace_start_epoch"]
            if (driver["execution_id"] != arm["profile"]["execution_id"]
                    or driver["trace_start_epoch"] != arm["trace_start_epoch"]
                    or driver["dropped"] != 0 or driver["unfinished"] != 0
                    or driver["request_censored"] != 0
                    or driver["requests_started"] != driver["requests_completed"]):
                raise ValueError("v5 driver did not complete normally")
            collector = json.loads(archive.read(root + "collect_report.json"))
            if collector["calibration_prometheus"]["prometheus_query_failures"]:
                raise ValueError("30s Prometheus collection failure")
            counters = [r for r in _csv(archive, root + "cpu_counter_10s.csv")
                        if r["service"] == "frontend"]
            if not counters:
                raise ValueError("frontend CPU counter population is missing")
            labels = [json.loads(r["series_id"]) for r in counters]
            containers = sorted({row["container"] for row in labels})
            if containers != ["server"]:
                raise ValueError("unexpected frontend CPU counter population")
            counter_samples = []
            for row, label in zip(counters, labels):
                counter_samples.append((float(row["timestamp"]), label["pod"],
                                        _metric(row, "cpu_seconds_total")))
            journal = [json.loads(line) for line in archive.read(prefix + arm["journal"]).splitlines()]
            marker = next(e for e in journal if e["kind"] == "DRIVER_STARTED")
            action = next(e for e in journal if e["kind"] == "ACTION_REQUESTED")
            offset, uncertainty = marker["clock_offset_sec"], marker["clock_uncertainty_sec"]
            if marker["origin"] != origin or uncertainty < 0:
                raise ValueError("driver clock evidence mismatch")
            cpu_rows = {}
            for row in _csv(archive, root + "node_windows_30s.csv"):
                if row["service"] != "frontend":
                    continue
                relative = float(row["window_end"]) - origin
                index = round(relative / 30)
                if not math.isclose(relative, 30 * index, abs_tol=0.002):
                    raise ValueError("serialized CPU window timestamp mismatch")
                if index in cpu_rows:
                    raise ValueError("duplicate frontend CPU window")
                cpu_rows[index] = row
            requests = _csv(archive, root + "client_requests.csv")
            if (len(requests) != driver["requests_started"]
                    or len({r["request_id"] for r in requests}) != len(requests)
                    or any(not r["t_end"] or r["censored_at"] for r in requests)):
                raise ValueError("request counts or identity mismatch")
            events = _csv(archive, root + "arrival_trace.csv")
            if len(events) != driver["trace_events_total"]:
                raise ValueError("scheduled event count mismatch")
            base = arm["profile"]["replicas"]
            rows = []
            for begin in WINDOWS:
                expected = dict(base)
                if begin >= 240:
                    expected["frontend"] = 2 if name in ("UP_1_TO_2", "HOLD_2") else 1
                sample = cpu_rows[(begin + 30) // 30]
                starts = [r for r in requests if origin + begin <= float(r["t_start"]) < origin + begin + 30]
                completions = [r for r in requests if origin + begin <= float(r["t_end"]) < origin + begin + 30]
                by_pod = {}
                for timestamp, pod, value in counter_samples:
                    if origin + begin <= timestamp < origin + begin + 30:
                        by_pod.setdefault(pod, []).append((timestamp, value))
                counter_coverage = {}
                for pod, values in by_pod.items():
                    values.sort()
                    if any(value is None for _, value in values):
                        raise ValueError("missing frontend counter value")
                    counter_coverage[pod] = {
                        "samples": len(values),
                        "counter_delta_seconds": values[-1][1] - values[0][1],
                    }
                rows.append({
                    "offset_sec": begin,
                    "expected_frontend": expected["frontend"],
                    "inventory_bracketed_and_stable": _stable_observations(
                        journal, origin + begin, origin + begin + 30, offset, uncertainty, expected),
                    "cpu_cores": _metric(sample, "cpu_cores"),
                    "sidecar_cpu_cores": _metric(sample, "cpu_sidecar_cores"),
                    "throttle_ratio": _metric(sample, "cpu_throttle_ratio"),
                    "cpu_request_cores": _metric(sample, "cpu_request_cores"),
                    "available_replicas": _metric(sample, "replicas"),
                    "raw_frontend_counter_coverage": counter_coverage,
                    "scheduled_sessions": sum(begin <= float(e["t"]) < begin + 30 for e in events),
                    "operation_starts": len(starts), "operation_completions": len(completions),
                    "start_cohort_eventual_errors": sum(
                        bool(r["error"]) or not r["status"] or int(r["status"]) >= 400 for r in starts),
                })
            output["arms"][name] = {
                "execution_id": driver["execution_id"], "trace_start_epoch": origin,
                "frontend_counter_containers": containers,
                "frontend_counter_pods": sorted({row["pod"] for row in labels}),
                "controller_clock_offset_sec": offset, "controller_clock_uncertainty_sec": uncertainty,
                "action_offset_sec": action["epoch"] + offset - origin, "windows": rows,
            }
        if len(trace_hashes) != 1 or len(rate_hashes) != 1:
            raise ValueError("v5 traces are not identical")
        output["arrival_trace_sha256"], output["designed_rate_sha256"] = trace_hashes.pop(), rate_hashes.pop()
    comparisons = {
        "pre_hold1_vs_up1": ("HOLD_1", "UP_1_TO_2", (30, 60)),
        "pre_hold2_vs_down2": ("HOLD_2", "DOWN_2_TO_1", (30, 60)),
        "post_hold2_vs_up2": ("HOLD_2", "UP_1_TO_2", WINDOWS[2:]),
        "post_hold1_vs_down1": ("HOLD_1", "DOWN_2_TO_1", WINDOWS[2:]),
        "post_hold1_vs_hold2": ("HOLD_1", "HOLD_2", WINDOWS[2:]),
    }
    for label, (left, right, offsets) in comparisons.items():
        a = {x["offset_sec"]: x for x in output["arms"][left]["windows"]}
        b = {x["offset_sec"]: x for x in output["arms"][right]["windows"]}
        paired = []
        for t in offsets:
            x, y = a[t], b[t]
            if (not x["inventory_bracketed_and_stable"] or not y["inventory_bracketed_and_stable"]
                    or x["cpu_cores"] is None or y["cpu_cores"] is None
                    or x["available_replicas"] != x["expected_frontend"]
                    or y["available_replicas"] != y["expected_frontend"]):
                continue
            if x["scheduled_sessions"] != y["scheduled_sessions"]:
                raise ValueError("matched scheduled workload differs")
            paired.append({"offset_sec": t, "left_cpu": x["cpu_cores"], "right_cpu": y["cpu_cores"],
                           "difference_cpu": y["cpu_cores"] - x["cpu_cores"],
                           "left_starts": x["operation_starts"], "right_starts": y["operation_starts"],
                           "left_completions": x["operation_completions"],
                           "right_completions": y["operation_completions"],
                           "left_throttle": x["throttle_ratio"], "right_throttle": y["throttle_ratio"]})
        output["comparisons"][label] = {
            "left": left, "right": right, "requested_windows": len(offsets), "matched_windows": len(paired),
            "median_difference_cpu_cores": statistics.median(x["difference_cpu"] for x in paired) if paired else None,
            "difference_range_cpu_cores": ([min(x["difference_cpu"] for x in paired),
                                            max(x["difference_cpu"] for x in paired)] if paired else None),
            "pairs": paired,
        }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = analyze(args.archive)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
        file.write("\n")
    print(json.dumps({k: {x: v[x] for x in ("matched_windows", "median_difference_cpu_cores",
                                             "difference_range_cpu_cores")}
                      for k, v in result["comparisons"].items()}, indent=2))
