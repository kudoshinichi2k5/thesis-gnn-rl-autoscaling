"""Fail-closed coordinator for the cross-scenario intervention campaign.

Registration and dry-run are offline. Preflight is read-only. Mutation needs
``--execute --approve-live --executor PATH``. An unfinished pair is never
resumed or replayed automatically.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCHEMA = "cross-scenario-intervention-registry-v3"
PLAN_SCHEMA = "cross-scenario-intervention-plan-v3"
STUDY_ID = "cross_scenario_intervention_v1"
SCENARIOS = ("nhpp", "mmpp", "onoff", "pareto")
SOURCE_FILES = (
    "cross_scenario_intervention.py", "cross_scenario_live_executor.py",
    "cross-scenario-pair-result-v3.schema.json", "analyze_cross_scenario.py",
    "build_cross_scenario_sync_manifest.py", "sync-cross-scenario.sh",
    "run-profiling.py", "collect_metrics.py", "calibration.py", "locustfile.py",
    "run-profile-loadgen.sh", "arrival_models.py", "scenarios/nhpp.py",
    "scenarios/mmpp.py", "scenarios/onoff.py", "scenarios/pareto.py",
)
COMPLETE = "COMPLETE_RESTORED"
PERIOD_METRICS = ("client_p95_ms", "slo_exceedance_rate", "http_error_rate",
                  "timeout_rate", "achieved_rps", "offered_rps", "pod_seconds",
                  "server_span_p95_ms")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value):
    payload = value if isinstance(value, bytes) else canonical(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as stream:
        return json.load(stream)


def atomic_json(path, value, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive and path.exists():
        raise FileExistsError("refusing to replace registered artifact: %s" % path)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if exclusive and path.exists():
            raise FileExistsError("refusing to replace registered artifact: %s" % path)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextlib.contextmanager
def process_lock(path, identity):
    """Directory lock. A stale lock is deliberately not auto-recovered."""
    lock = Path(path)
    try:
        lock.mkdir(parents=True)
    except FileExistsError as exc:
        raise RuntimeError("campaign lock already exists: %s" % lock) from exc
    try:
        atomic_json(lock / "owner.json", {"pid": os.getpid(), "identity": identity,
                                          "created_epoch": time.time()}, exclusive=True)
        yield
    finally:
        owner = read_json(lock / "owner.json")
        if owner.get("pid") != os.getpid() or owner.get("identity") != identity:
            raise RuntimeError("campaign lock ownership changed; manual cleanup required")
        (lock / "owner.json").unlink()
        lock.rmdir()


def load_module(path):
    spec = importlib.util.spec_from_file_location("cross_scenario_source", str(path))
    if spec is None or spec.loader is None:
        raise ValueError("cannot load scenario source: %s" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_hashes(root):
    result = {}
    for name in SOURCE_FILES:
        path = Path(root) / name
        if not path.is_file():
            raise FileNotFoundError("registered source is missing: %s" % path)
        result[name] = file_sha256(path)
    return result


def scaled_config(root, scenario, multiplier):
    module = load_module(Path(root) / "scenarios" / (scenario + ".py"))
    config = json.loads(json.dumps(module.CONFIG))
    if scenario == "nhpp":
        for key in ("base", "amp1", "amp2", "floor"):
            config[key] *= multiplier
    elif scenario == "mmpp":
        for state in config["states"].values():
            state["rate"] *= multiplier
    elif scenario == "onoff":
        config["rate_on"] *= multiplier
    elif scenario == "pareto":
        config["session_rate"] *= multiplier
    else:
        raise ValueError("unsupported scenario: %s" % scenario)
    return config


def runtime_lower_bound(timing):
    return (timing["baseline_ready_sec"] + 2 * (timing["treatment_ready_sec"]
            + timing["duration_sec"] + timing["drain_sec"])
            + timing["washout_sec"] + timing["recovery_sec"])


def build_registry(plan_path):
    plan_path = Path(plan_path)
    plan = read_json(plan_path)
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("unexpected plan schema")
    if plan.get("study_id") != STUDY_ID or tuple(plan.get("scenarios", {})) != SCENARIOS:
        raise ValueError("study identity or scenario order changed")
    if plan.get("allocation_design") != "COUNTERBALANCED_FIXED_ORDER_WITH_PLACEBO":
        raise ValueError("allocation must be labelled fixed counterbalanced, not randomized")
    root, timing = plan_path.parent, plan["timing"]
    arrivals, pairs, used = load_module(root / "arrival_models.py"), [], set()
    for scenario in SCENARIOS:
        spec = plan["scenarios"][scenario]
        seeds = list(spec["treatment_seeds"])
        if len(seeds) != 2 or len(set(seeds)) != 2:
            raise ValueError("each scenario requires exactly two treatment seeds")
        cells = [(seeds[0], ("A", "B"), False), (seeds[1], ("B", "A"), False),
                 (spec["placebo_seed"], ("A", "A"), True)]
        for local_index, (seed, order, placebo) in enumerate(cells, 1):
            if type(seed) is not int or seed in used:
                raise ValueError("run-level seeds must be unique integers")
            used.add(seed)
            trace = arrivals.build_trace(
                scaled_config(root, scenario, spec["load_multiplier"]),
                timing["duration_sec"], seed)
            trace_identity = {"scenario": scenario, "seed": seed,
                              "duration_sec": timing["duration_sec"],
                              "events_sha256": digest(trace["events"]),
                              "rate_sha256": digest(trace["rate"]),
                              "designed_mean_rps": trace["designed_mean_rps"]}
            pair = {"pair_id": "%s-v3-%s-%02d" % (STUDY_ID, scenario, local_index),
                    "independent_run_id": "%s-v3-%s-%d" % (STUDY_ID, scenario, seed),
                    "scenario": scenario, "load_multiplier": spec["load_multiplier"],
                    "seed": seed, "placebo": placebo, "period_order": list(order),
                    "allocation_design": plan["allocation_design"],
                    "treatment_service": None if placebo else "frontend",
                    "treatment_levels": {"A": 1, "B": 1 if placebo else 2},
                    "trace_identity": trace_identity}
            pair["pair_identity_sha256"] = digest(pair)
            pairs.append(pair)
    lower = runtime_lower_bound(timing)
    return {"schema": SCHEMA, "study_id": STUDY_ID, "protocol_version": 3,
            "supersedes_for_future_execution": "cross-scenario-intervention-registry-v2.1",
            "version_reason": "lifecycle transition, raw measurement, timing and live admission integration closure",
            "plan_sha256": file_sha256(plan_path), "source_hashes": source_hashes(root),
            "plan": plan, "pairs": pairs,
            "runtime": {"per_pair_lower_bound_sec": lower,
                        "total_lower_bound_sec": lower * len(pairs), "pair_count": len(pairs),
                        "excludes": ["preflight", "SSH overhead", "export", "manual review"]}}


def validate_registry(registry, plan_path=None):
    if registry.get("schema") != SCHEMA or registry.get("study_id") != STUDY_ID:
        raise ValueError("registry identity mismatch")
    pairs = registry.get("pairs")
    if not isinstance(pairs, list) or len(pairs) != 12:
        raise ValueError("registry must contain exactly twelve pairs")
    if registry.get("plan", {}).get("allocation_design") != "COUNTERBALANCED_FIXED_ORDER_WITH_PLACEBO":
        raise ValueError("registry mislabels fixed allocation")
    for scenario in SCENARIOS:
        subset = [p for p in pairs if p.get("scenario") == scenario]
        treatment = [p for p in subset if not p.get("placebo")]
        placebo = [p for p in subset if p.get("placebo")]
        if ([p["period_order"] for p in treatment] != [["A", "B"], ["B", "A"]]
                or len(placebo) != 1 or placebo[0]["period_order"] != ["A", "A"]):
            raise ValueError("unbalanced or invalid pair design for %s" % scenario)
        for pair in subset:
            body = {key: value for key, value in pair.items() if key != "pair_identity_sha256"}
            if pair.get("pair_identity_sha256") != digest(body):
                raise ValueError("pair identity hash mismatch")
    if len({p["seed"] for p in pairs}) != len(pairs):
        raise ValueError("mixed or reused seeds across independent pairs")
    if plan_path is not None and canonical(build_registry(plan_path)) != canonical(registry):
        raise ValueError("registry differs from current registered sources or plan")
    return True


def initial_state(registry_sha):
    return {"schema": "cross-scenario-progress-v2", "study_id": STUDY_ID,
            "registry_sha256": registry_sha, "completed": {}, "state": "READY",
            "active_pair": None, "manual_recovery_pair": None,
            "background_reference": None, "audit": []}


def background_reference(inventory):
    deployments = inventory["deployments"]
    reference = {}
    for name, item in deployments.items():
        if not all(item.get(key) for key in ("uid", "template_sha256", "ownership_sha256")):
            raise ValueError("background reference lacks Deployment identity: %s" % name)
        reference[name] = {key: item[key] for key in ("uid", "template_sha256", "ownership_sha256")}
        if name != "frontend":
            reference[name]["desired"] = item["desired"]
    return {"context": inventory["context"], "namespace": inventory["namespace"],
            "deployments": reference}


def load_state(path, registry_sha):
    path = Path(path)
    if not path.exists():
        return initial_state(registry_sha)
    state = read_json(path)
    if (state.get("schema") != "cross-scenario-progress-v2"
            or state.get("study_id") != STUDY_ID
            or state.get("registry_sha256") != registry_sha):
        raise ValueError("progress is bound to another registry")
    if state.get("state") not in {"READY", "COMPLETE"} or state.get("active_pair") is not None:
        raise RuntimeError("unfinished checkpoint is not resumable; recovery evidence required")
    if state.get("completed") and not state.get("background_reference"):
        raise RuntimeError("completed campaign lacks background reference; manual review required")
    return state


def next_pair(registry, state):
    completed = state.get("completed", {})
    for pair in registry["pairs"]:
        record = completed.get(pair["pair_id"])
        if record is None:
            return pair
        if record.get("status") != COMPLETE or not record.get("pair_result_sha256"):
            raise RuntimeError("completed checkpoint lacks authoritative result evidence")
    return None


def _finite(value, label, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("non-finite or non-numeric %s" % label)
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        raise ValueError("implausible %s" % label)
    return float(value)


def _validate_inventory(inventory, label, max_total):
    required = {"observed_epoch", "deployments", "physical_total", "pending_total",
                "terminating_total"}
    if not isinstance(inventory, dict) or required - set(inventory):
        raise ValueError("incomplete %s cluster inventory" % label)
    _finite(inventory["observed_epoch"], label + " observed_epoch", 1)
    for key in ("physical_total", "pending_total", "terminating_total"):
        _finite(inventory[key], label + " " + key, 0)
    if inventory["physical_total"] > max_total:
        raise ValueError("physical Pod budget exceeded")
    deployments = inventory["deployments"]
    if not isinstance(deployments, dict) or "redis-cart" not in deployments:
        raise ValueError("inventory must include every Deployment and Redis")
    for name, item in deployments.items():
        if not isinstance(item, dict) or not item.get("uid"):
            raise ValueError("missing Deployment identity: %s" % name)
        for key in ("desired", "ready", "physical", "pending", "terminating"):
            _finite(item.get(key), "%s %s" % (name, key), 0)


def _validate_artifacts(entries, base_dir):
    if not isinstance(entries, list) or not entries:
        raise ValueError("raw artifacts are required")
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) < {"path", "sha256", "bytes"}:
            raise ValueError("malformed raw artifact record")
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or str(relative) in seen:
            raise ValueError("unsafe or duplicate raw artifact path")
        seen.add(str(relative))
        if base_dir is not None:
            path = Path(base_dir) / relative
            if not path.is_file() or path.stat().st_size != entry["bytes"]:
                raise ValueError("raw artifact missing or size mismatch: %s" % relative)
            if file_sha256(path) != entry["sha256"]:
                raise ValueError("raw artifact SHA-256 mismatch: %s" % relative)


def validate_result(result, pair, registry=None, result_path=None):
    required = {"schema", "study_id", "pair_id", "pair_identity_sha256", "status",
                "execution_id", "execution", "source_hashes", "plan_sha256", "periods",
                "pre_inventory", "experimental_baseline", "washout_evidence",
                "restore_evidence", "artifacts", "accounting"}
    if not isinstance(result, dict) or required - set(result):
        raise ValueError("partial pair export: missing %s" % sorted(required - set(result)))
    if (result["schema"] != "cross-scenario-pair-result-v3" or result["study_id"] != STUDY_ID
            or result["pair_id"] != pair["pair_id"]
            or result["pair_identity_sha256"] != pair["pair_identity_sha256"]
            or not result["execution_id"] or result["status"] != COMPLETE):
        raise ValueError("pair result identity/status mismatch")
    if registry is not None:
        if result["plan_sha256"] != registry["plan_sha256"]:
            raise ValueError("plan hash mismatch")
        if result["source_hashes"] != registry["source_hashes"]:
            raise ValueError("source hash mismatch")
    execution = result["execution"]
    started = _finite(execution.get("started_epoch"), "execution started_epoch", 1)
    completed = _finite(execution.get("completed_epoch"), "execution completed_epoch", 1)
    if completed <= started:
        raise ValueError("invalid execution timestamps")
    plan = (registry or {}).get("plan", {})
    safety = plan.get("safety", {"max_total_app_pods_including_redis": 17,
                                 "max_clock_error_sec": .1})
    max_total = safety["max_total_app_pods_including_redis"]
    _validate_inventory(result["pre_inventory"], "pre", max_total)
    periods = result["periods"]
    if (not isinstance(periods, list) or len(periods) != 2
            or [p.get("level") for p in periods] != pair["period_order"]):
        raise ValueError("period order mismatch")
    previous_end = None
    for period in periods:
        if (period.get("trace_identity") != pair["trace_identity"]
                or period.get("workload_seed") != pair["seed"]
                or period.get("execution_id") != result["execution_id"]):
            raise ValueError("trace parity or execution identity mismatch")
        period_start = _finite(period.get("started_epoch"), "period start", 1)
        period_end = _finite(period.get("completed_epoch"), "period end", 1)
        if period_end <= period_start or previous_end is not None and period_start <= previous_end:
            raise ValueError("invalid or overlapping period timestamps")
        previous_end = period_end
        _validate_inventory(period.get("cluster_before"), "period before", max_total)
        _validate_inventory(period.get("cluster_after"), "period after", max_total)
        metrics = period.get("metrics")
        if not isinstance(metrics, dict) or set(PERIOD_METRICS) - set(metrics):
            raise ValueError("missing preregistered period metrics")
        for name in PERIOD_METRICS:
            _finite(metrics[name], name, 0, 1 if name.endswith("_rate") else None)
        measurement = period.get("measurement", {})
        if measurement.get("p95_definition") != plan.get("measurement", {}).get("p95_definition"):
            raise ValueError("p95 definition mismatch")
        if measurement.get("window_definition") != plan.get("measurement", {}).get("window_definition"):
            raise ValueError("window definition mismatch")
        _finite(measurement.get("slo_threshold_ms"), "SLO threshold", 0)
        bound = _finite(period.get("clock", {}).get("error_bound_sec"), "clock bound", 0)
        if bound > safety.get("max_clock_error_sec", .1):
            raise ValueError("clock drift exceeds registered bound")
        coverage = period.get("coverage", {})
        for key in ("prometheus_fraction", "jaeger_fraction", "trace_parity_fraction"):
            if _finite(period.get("coverage", {}).get(key), key, 0, 1) < .95:
                raise ValueError("incomplete telemetry or trace coverage")
        traffic_windows_present = any(
            item.get("status") == "TRAFFIC" for item in period.get("window_metrics", []))
        window_fraction = coverage.get("jaeger_window_fraction")
        if (coverage.get("jaeger_sample_adequate") is not True
                or (traffic_windows_present and _finite(window_fraction,
                    "jaeger_window_fraction", 0, 1) < (2 / 3))
                or (not traffic_windows_present and window_fraction is not None)):
            raise ValueError("Jaeger frontend sample is inadequate")
        counts = period.get("client_counts", {})
        for key in ("starts", "completions", "errors", "timeouts", "unfinished"):
            if type(counts.get(key)) is not int or counts[key] < 0:
                raise ValueError("invalid client accounting")
        if (counts["starts"] != sum(counts[k] for k in
                                    ("completions", "errors", "timeouts", "unfinished"))
                or counts["starts"] == 0):
            raise ValueError("client denominator conservation failed")
        duration = pair["trace_identity"]["duration_sec"]
        if (abs(metrics["http_error_rate"] - counts["errors"] / counts["starts"]) > 1e-12
                or abs(metrics["timeout_rate"] - counts["timeouts"] / counts["starts"]) > 1e-12
                or abs(metrics["offered_rps"] - counts["starts"] / duration) > 1e-12
                or abs(metrics["achieved_rps"]
                       - (counts["completions"] + counts["errors"]) / duration) > 1e-12):
            raise ValueError("period metrics are inconsistent with raw counters")
        windows = period.get("window_metrics")
        if (not isinstance(windows, list)
                or len(windows) != plan.get("timing", {}).get("valid_window_count")):
            raise ValueError("window-level measurement population mismatch")
        for index, window in enumerate(windows):
            if (window.get("index") != index
                    or not all(isinstance(window.get(key), (int, float))
                               and math.isfinite(window[key])
                               for key in ("start_epoch", "end_epoch"))):
                raise ValueError("invalid window-level measurement")
            if window.get("status") == "NO_TRAFFIC":
                if (window.get("operations") != 0 or window.get("p95_ms") is not None
                        or window.get("slo_exceedance_rate") is not None):
                    raise ValueError("invalid NO_TRAFFIC window")
            elif window.get("status") == "TRAFFIC":
                if (type(window.get("operations")) is not int or window["operations"] <= 0
                        or not all(isinstance(window.get(key), (int, float))
                                   and math.isfinite(window[key])
                                   for key in ("p95_ms", "slo_exceedance_rate"))):
                    raise ValueError("invalid traffic window")
            else:
                raise ValueError("missing window traffic status")
        raw_digest = digest({key: period.get(key) for key in
                             ("trace_identity", "client_counts", "generator_counts", "metrics",
                              "window_metrics", "coverage", "measurement")})
        if period.get("raw_measurement_sha256") != raw_digest:
            raise ValueError("raw measurement digest mismatch")
    accounting = result["accounting"]
    for key in ("failed_periods", "aborted_periods", "censored_operations", "timeouts"):
        if type(accounting.get(key)) is not int or accounting[key] < 0:
            raise ValueError("invalid campaign accounting")
    if accounting["failed_periods"] or accounting["aborted_periods"]:
        raise ValueError("failed or aborted period cannot be COMPLETE_RESTORED")
    total_unfinished = sum(period["client_counts"]["unfinished"] for period in periods)
    if (total_unfinished > safety.get("max_unfinished", 0)
            or accounting["censored_operations"] != total_unfinished
            or accounting["timeouts"] != sum(p["client_counts"]["timeouts"] for p in periods)):
        raise ValueError("censored/timeout accounting or safety threshold mismatch")
    restore = result["restore_evidence"]
    if restore.get("authoritative") is not True or restore.get("fresh_ready_verified") is not True:
        raise ValueError("restore evidence is not authoritative")
    post = restore.get("post_inventory")
    _validate_inventory(post, "post-restore", max_total)
    if post["observed_epoch"] <= periods[-1]["completed_epoch"]:
        raise ValueError("restore observation is stale")
    before_deployments, after_deployments = (result["pre_inventory"]["deployments"],
                                             post["deployments"])
    if set(before_deployments) != set(after_deployments):
        raise ValueError("incomplete restore inventory")
    for name, before in before_deployments.items():
        after = after_deployments[name]
        if (after["uid"] != before["uid"] or after["desired"] != before["desired"]
                or after["ready"] != before["desired"] or after["physical"] != before["desired"]
                or after["pending"] or after["terminating"]):
            raise ValueError("Deployment restore mismatch: %s" % name)
    baseline = result["experimental_baseline"]
    expected_baseline = {name: (1 if name == "frontend" else item["desired"])
                         for name, item in before_deployments.items()}
    if baseline.get("vector") != expected_baseline:
        raise ValueError("experimental baseline vector mismatch")
    if len(result["washout_evidence"]) != 1:
        raise ValueError("between-period washout evidence is required")
    _validate_artifacts(result["artifacts"],
                        Path(result_path).parent if result_path is not None else None)
    if result_path is not None:
        if registry is None:
            raise ValueError("registry is required to validate raw measurements")
        executor = load_module(Path(__file__).with_name("cross_scenario_live_executor.py"))
        raw_names = {"arrival_trace.csv", "designed_rate.csv", "trace_meta.json",
                     "driver_started.json", "driver_report.json", "meta.json",
                     "sessions.csv", "client_requests.csv", "node_windows_30s.csv",
                     "jaeger_server_spans.csv", "collect_report.json"}
        recorded = {entry["path"] for entry in result["artifacts"]}
        for index, period in enumerate(periods):
            folder = "period-%d-%s" % (index + 1, period["level"])
            if not {folder + "/" + name for name in raw_names}.issubset(recorded):
                raise ValueError("missing hashed raw measurement artifacts")
            reconstructed = executor.build_period_evidence(
                registry, pair, period["level"], result["execution_id"],
                period["started_epoch"], period["completed_epoch"],
                period["cluster_before"], period["cluster_after"],
                Path(result_path).parent / folder,
                period["clock"]["error_bound_sec"], period["clock"]["offset_sec"],
                period["clock"]["uncertainty_sec"], period.get("transition_history"))
            for key in ("trace_identity", "client_counts", "generator_counts", "measurement",
                        "metrics", "window_metrics", "coverage"):
                if period[key] != reconstructed[key]:
                    raise ValueError("raw measurement content mismatch: %s" % key)
    return True


def _executor_command(args, pair, output, preflight=False, expected_background=None):
    command = [args.executor, "--registry", str(Path(args.registry).resolve()),
               "--pair-id", pair["pair_id"], "--output", str(output)]
    if preflight:
        command.append("--preflight-only")
    else:
        command.append("--approve-live")
    if expected_background is not None:
        command += ["--background-reference-json", canonical(expected_background)]
    for flag, value in (("--kube-context", getattr(args, "kube_context", None)),
                        ("--namespace", getattr(args, "namespace", None)),
                        ("--loadgen-target", getattr(args, "loadgen_target", None)),
                        ("--observability-target", getattr(args, "observability_target", None)),
                        ("--k3s-target", getattr(args, "k3s_target", None)),
                        ("--ssh-key", getattr(args, "ssh_key", None)),
                        ("--remote-dir", getattr(args, "remote_dir", None))):
        if value:
            command += [flag, value]
    command += list(args.executor_arg or [])
    return command


def execute_one(args, registry, registry_sha, state, pair):
    if not args.approve_live:
        raise RuntimeError("live execution requires --execute and --approve-live")
    if not args.executor:
        raise RuntimeError("live execution requires a reviewed --executor")
    output = Path(registry["plan"]["output_dir"]) / pair["pair_id"]
    if output.exists():
        raise FileExistsError("refusing to overwrite pair output: %s" % output)
    expected_background = state.get("background_reference")
    subprocess.run(_executor_command(args, pair, output, preflight=True,
                                     expected_background=expected_background), check=True)
    state["state"], state["active_pair"] = "MUTATING", pair["pair_id"]
    state["audit"].append({"event": "PAIR_STARTED", "pair_id": pair["pair_id"],
                           "epoch": time.time()})
    atomic_json(args.state, state)
    try:
        subprocess.run(_executor_command(args, pair, output,
                                         expected_background=expected_background), check=True)
        result_path = output / "pair_result.json"
        result = read_json(result_path)
        validate_result(result, pair, registry, result_path)
        reference = background_reference(result["pre_inventory"])
        if expected_background is not None and reference != expected_background:
            raise ValueError("campaign background reference changed")
    except BaseException:
        state["state"], state["manual_recovery_pair"] = ("MANUAL_RECOVERY_REQUIRED",
                                                          pair["pair_id"])
        state["audit"].append({"event": "PAIR_FAILED_RECOVERY_REVIEW_REQUIRED",
                               "pair_id": pair["pair_id"], "epoch": time.time()})
        atomic_json(args.state, state)
        raise
    state["completed"][pair["pair_id"]] = {"pair_result_sha256": file_sha256(result_path),
                                             "status": COMPLETE,
                                             "completed_epoch": time.time()}
    state["background_reference"] = reference
    state["state"], state["active_pair"], state["manual_recovery_pair"] = "READY", None, None
    state["audit"].append({"event": "PAIR_COMMITTED", "pair_id": pair["pair_id"],
                           "epoch": time.time()})
    atomic_json(args.state, state)
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default=str(Path(__file__).with_name(
        "cross-scenario-intervention-v3.json")))
    parser.add_argument("--registry", default="research/p2/cross_scenario_registry_v3.json")
    parser.add_argument("--state", default="research/p2/cross_scenario_progress_v3.json")
    parser.add_argument("--lock", default="research/p2/.cross_scenario_campaign.lock")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--register", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--one-pair", action="store_true")
    parser.add_argument("--executor")
    parser.add_argument("--kube-context")
    parser.add_argument("--namespace", default="online-boutique")
    parser.add_argument("--loadgen-target")
    parser.add_argument("--observability-target")
    parser.add_argument("--k3s-target")
    parser.add_argument("--ssh-key")
    parser.add_argument("--remote-dir", default="/home/ubuntu/load-testing")
    parser.add_argument("--executor-arg", action="append", default=[])
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.register:
        registry = build_registry(args.plan)
        validate_registry(registry)
        atomic_json(args.registry, registry, exclusive=True)
        print("registered %d immutable pairs; sha256=%s" % (len(registry["pairs"]), digest(registry)))
        return 0
    registry = read_json(args.registry)
    validate_registry(registry, args.plan)
    registry_sha = digest(registry)
    state = load_state(args.state, registry_sha)
    pair = next_pair(registry, state)
    if pair is None:
        print("campaign complete: %d/%d pairs" % (len(state["completed"]), len(registry["pairs"])))
        return 0
    if args.dry_run:
        print(json.dumps({"mode": "DRY_RUN", "mutates_cluster": False, "next_pair": pair,
                          "completed": len(state["completed"]),
                          "remaining": len(registry["pairs"]) - len(state["completed"]),
                          "allocation_design": registry["plan"]["allocation_design"],
                          "live_gate": "--execute --approve-live --executor PATH"},
                         indent=2, sort_keys=True))
        return 0
    if not args.executor:
        raise RuntimeError("preflight/live execution requires --executor")
    if args.preflight:
        subprocess.run(_executor_command(args, pair, Path(registry["plan"]["output_dir"]) /
                                         pair["pair_id"], preflight=True,
                                         expected_background=state.get("background_reference")), check=True)
        return 0
    with process_lock(args.lock, registry_sha):
        while pair is not None:
            started = time.time()
            execute_one(args, registry, registry_sha, state, pair)
            elapsed = time.time() - started
            remaining = len(registry["pairs"]) - len(state["completed"])
            print(json.dumps({"pair_complete": pair["pair_id"], "completed": len(state["completed"]),
                              "remaining": remaining, "observed_pair_sec": elapsed,
                              "eta_sec": elapsed * remaining}, sort_keys=True))
            if args.one_pair:
                break
            pair = next_pair(registry, state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
