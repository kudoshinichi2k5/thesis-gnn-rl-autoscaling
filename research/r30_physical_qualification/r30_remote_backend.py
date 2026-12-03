"""Real Q backend: E24 Kubernetes primitives over node-app SSH and D3 on loadgen."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import time
import datetime as dt
from pathlib import Path

import integrated_pipeline as r30


class RemoteBackend(r30.e24.SubprocessBackend):
    def __init__(self, manifest, root, authorization):
        if os.name != "posix": raise r30.GateError("remote_backend_requires_WSL_POSIX")
        self.m = manifest
        self.nonce = authorization["nonce"]
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.process = None
        self.owner = None
        self.active_arm = None
        self.started = None
        self.log_handle = None
        self.evidence_copied = False

    def ssh(self, host, argv, timeout=30):
        command = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                   "-o", "ConnectTimeout=8", "-i", "/root/.ssh/kltn_autoscaling",
                   "ubuntu@" + host, shlex.join([str(x) for x in argv])]
        env = dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock")
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=timeout)

    def command(self, args, namespace=True):
        command = ["sudo", "-n", "k3s", "kubectl"]
        if namespace: command += ["-n", self.m["namespace"]]
        result = self.ssh(self.m["node_app_ip"], command + args)
        if result.returncode: raise r30.GateError("kubectl_read_or_write_failed:" + result.stderr[-300:])
        return json.loads(result.stdout)

    def node_metrics(self):
        return self.command(["get", "--raw", "/apis/metrics.k8s.io/v1beta1/nodes"], namespace=False)

    def remote_runner(self, *args):
        return ["python3", self.m["remote_bundle_dir"] + "/r30_remote_runner.py", *args]

    def remote_folder(self, attempt):
        return self.m["remote_out_base"].rstrip("/") + "/" + attempt

    def verify_bundle(self):
        result = self.ssh(self.m["loadgen_ip"], ["sha256sum", self.m["remote_bundle_dir"] + "/source_manifest.json"])
        if result.returncode or result.stdout.split()[0] != self.m["remote_source_manifest_sha256"]:
            raise r30.GateError("remote_bundle_manifest_mismatch")
        result = self.ssh(self.m["loadgen_ip"], self.remote_runner("verify-source",
                          "--source-manifest", self.m["remote_bundle_dir"] + "/source_manifest.json"))
        if result.returncode: raise r30.GateError("remote_dependency_hash_mismatch")

    def verify_idle(self):
        result = self.ssh(self.m["loadgen_ip"], ["ps", "-eo", "comm=,args="], timeout=12)
        if result.returncode: raise r30.GateError("loadgen_process_inventory_unavailable")
        busy = [line for line in result.stdout.splitlines()
                if ("/locust" in line and "--headless" in line) or
                   ("r30_remote_runner.py run" in line)]
        if busy: raise r30.GateError("loadgen_workload_already_active")

    def launch(self, arm, attempt):
        self.verify_bundle()
        self.verify_idle()
        self.evidence_copied = False
        self.active_arm = arm
        self.owner = attempt
        folder = self.root / attempt
        folder.mkdir(parents=True, exist_ok=False)
        argv = self.remote_runner("run", "--attempt-id", attempt,
            "--nonce", self.nonce, "--family", arm["family"],
            "--seed", str(arm["seed"]), "--duration", str(arm["duration_seconds"]),
            "--drain", str(arm["drain_seconds"]), "--multiplier", str(arm["load_level"]),
            "--trace-identity", arm["trace_identity"], "--event-hash", arm["event_hash"],
            "--event-count", str(arm["planned_session_events"]),
            "--frontend-url", self.m["workload_host"],
            "--out-base", self.m["remote_out_base"],
            "--source-manifest", self.m["remote_bundle_dir"] + "/source_manifest.json",
            "--max-concurrent", str(self.m["safety"]["max_concurrency"]),
            "--startup-timeout", str(self.m["origin_receipt_timeout_seconds"]),
            "--abort-rules", json.dumps(self.m["native_abort_rules"], separators=(",", ":")))
        command = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                   "-o", "ConnectTimeout=8", "-i", "/root/.ssh/kltn_autoscaling",
                   "ubuntu@" + self.m["loadgen_ip"], shlex.join(argv)]
        self.log_handle = (folder / "remote_ssh.log").open("w", encoding="utf-8")
        self.started = time.time()
        self.process = subprocess.Popen(command, env=dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock"),
                                        stdout=self.log_handle, stderr=subprocess.STDOUT,
                                        start_new_session=True)
        return {"local_ssh_pid": self.process.pid, "owner": attempt,
                "remote_bundle_sha256": self.m["remote_source_manifest_sha256"],
                "launch_epoch": self.started}

    def poll(self):
        return None if self.process is None else self.process.poll()

    def status(self, attempt):
        result = self.ssh(self.m["loadgen_ip"], self.remote_runner("status",
                          "--folder", self.remote_folder(attempt),
                          "--nonce", self.nonce), timeout=12)
        if result.returncode: raise r30.GateError("remote_status_unavailable:" + result.stderr[-300:])
        status = json.loads(result.stdout)
        folder = self.root / attempt
        with (folder / "remote_status.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(status, allow_nan=False) + "\n")
        if status.get("driver_marker"):
            (folder / "driver_started.json").write_text(json.dumps(status["driver_marker"]), encoding="utf-8")
        return status

    def health(self, attempt):
        try: status = self.status(attempt)
        except Exception:
            if time.time() - self.started < self.m["safety"]["progress_start_grace_seconds"]:
                return
            raise
        health = status.get("health")
        if health is None:
            if time.time() - self.started < self.m["safety"]["progress_start_grace_seconds"]: return
            self.safety_trigger(attempt, status, "health_missing", None, None, "infrastructure_safety")
            raise r30.GateError("remote_health_missing")
        if status.get("owner_alive") is not True and not status.get("final_exists"):
            self.safety_trigger(attempt, status, "owner_lost", status.get("owner_alive"), True,
                                "infrastructure_safety")
            raise r30.GateError("remote_owner_lost")
        terminal_verified = (health.get("status") == "STOPPED_VERIFIED" and
                             status.get("final_exists") is True and
                             status.get("owner_alive") is False and
                             health.get("recorder_closed") is True)
        if (time.time() - float(health["observed_epoch"]) > self.m["safety"]["max_progress_age_seconds"] or
            (health.get("status") not in ("RUNNING", "COMPLETED") and not terminal_verified) or
            health.get("recorder_error") or
            health.get("driver_exceptions", 0) > 0 or health.get("dropped", 0) > 0):
            self.safety_trigger(attempt, status, "remote_health", health, self.m["safety"],
                                "infrastructure_safety")
            raise r30.GateError("remote_health_abort")
        for observed, ceiling, name in ((status.get("recent_p95_ms"), self.m["safety"]["max_p95_ms"], "p95"),
                                        (status.get("recent_error_fraction"), self.m["safety"]["max_error_fraction"], "error"),
                                        (status.get("max_scheduler_lag_ms"), self.m["safety"]["max_scheduler_lag_ms"], "lag")):
            if observed is not None and observed > ceiling:
                # The raw remote status was already appended. Keep a compact
                # trigger record with the dispatch row and both lag statistics.
                self.safety_trigger(attempt, status, name, observed, ceiling,
                                    "trace_fidelity" if name == "lag" else "client_safety")
                raise r30.GateError("remote_safety_" + name)

    def safety_trigger(self, attempt, status, guard, observed, ceiling, guard_class):
        trigger = {"schema": "r30-safety-trigger-v1", "attempt_id": attempt,
                   "observed_epoch": status.get("checked_epoch", time.time()), "guard": guard,
                   "observed": observed, "ceiling": ceiling, "guard_class": guard_class,
                   "raw_status": status, "lag_contract": status.get("lag_contract"),
                   "remote_status_sequence": len((self.root / attempt / "remote_status.jsonl").read_text().splitlines())}
        (self.root / attempt / "safety_trigger.json").write_text(
            json.dumps(trigger, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    def stop(self, attempt):
        if self.owner != attempt: raise r30.GateError("remote_attempt_owner_mismatch")
        result = self.ssh(self.m["loadgen_ip"], self.remote_runner("stop-owned",
                          "--folder", self.remote_folder(attempt),
                          "--nonce", self.nonce), timeout=25)
        if result.returncode: raise r30.GateError("remote_stop_uncertain:" + result.stderr[-300:])
        receipt = self.ssh(self.m["loadgen_ip"], ["cat", self.remote_folder(attempt) + "/stop_receipt.json"])
        if receipt.returncode: raise r30.GateError("remote_stop_receipt_missing")
        parsed = json.loads(receipt.stdout)
        if parsed.get("status") not in {"STOPPED", "ALREADY_EXITED", "KILLED_OWNED_GROUP"}:
            raise r30.GateError("remote_stop_receipt_invalid")
        (self.root / attempt / "stop_receipt.json").write_text(receipt.stdout, encoding="utf-8")
        if self.process is not None:
            try: self.process.wait(timeout=20)
            except subprocess.TimeoutExpired: raise r30.GateError("ssh_process_stop_uncertain")
            self.process = None
        if self.log_handle: self.log_handle.close()

    def copy_remote_evidence(self, attempt):
        if self.owner != attempt: raise r30.GateError("remote_attempt_owner_mismatch")
        if self.evidence_copied: return
        folder = self.root / attempt
        temporary = folder.with_name(folder.name + ".remote-copy")
        if temporary.exists(): raise r30.GateError("remote_copy_destination_exists")
        command = ["scp", "-r", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                   "-i", "/root/.ssh/kltn_autoscaling",
                   "ubuntu@" + self.m["loadgen_ip"] + ":" + self.remote_folder(attempt), str(temporary)]
        result = subprocess.run(command, env=dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock"),
                                capture_output=True, text=True, timeout=90)
        if result.returncode: raise r30.GateError("remote_evidence_copy_failed:" + result.stderr[-300:])
        if not temporary.is_dir(): raise r30.GateError("remote_evidence_copy_missing")
        for source in temporary.iterdir():
            target = folder / source.name
            if target.exists():
                if source.is_file() and target.is_file() and hashlib.sha256(source.read_bytes()).digest() == hashlib.sha256(target.read_bytes()).digest():
                    source.unlink()
                    continue
                if (source.name == "driver_started.json" and source.is_file() and target.is_file() and
                    json.loads(source.read_text()) == json.loads(target.read_text())):
                    target.unlink()
                    shutil.move(str(source), str(target))
                    continue
                raise r30.GateError("remote_evidence_conflict:" + source.name)
            shutil.move(str(source), str(target))
        temporary.rmdir()
        self.evidence_copied = True

    def receipt(self, attempt):
        if self.owner != attempt: raise r30.GateError("remote_attempt_owner_mismatch")
        folder = self.root / attempt
        self.copy_remote_evidence(attempt)
        contract = r30.load_module("r30_d3_contract", r30.ROOT / "load-testing" / "d3_e2e_contract.py")
        start = json.loads((folder / "start_receipt.json").read_text())
        if start.get("arrival_trace_hash") != self.active_arm["trace_identity"] or start.get("planned_event_hash") != self.active_arm["event_hash"]:
            raise r30.GateError("remote_start_trace_mismatch")
        contract.verify_final(folder / "final_receipt.json", start, folder / "client_requests.csv",
                              self.active_arm["duration_seconds"] + self.active_arm["drain_seconds"])
        marker = json.loads((folder / "driver_started.json").read_text())
        start_epoch = float(marker["trace_start_epoch"])
        end_epoch = start_epoch + self.active_arm["duration_seconds"]
        measurement = r30.load_module("r30_remote_measurement", r30.E24 / "measurement.py")
        raw = measurement.ingest(folder, start_epoch, end_epoch + self.active_arm["drain_seconds"],
                                 max_lag_ms=self.m["safety"]["max_scheduler_lag_ms"],
                                 max_concurrency=self.m["safety"]["max_concurrency"],
                                 measurement_start=start_epoch + self.active_arm["steady_start_seconds"],
                                 measurement_end=end_epoch, arrival_stop=end_epoch,
                                 drain_end=end_epoch + self.active_arm["drain_seconds"])
        telemetry = measurement.collect(self.m["prometheus"], self.m["namespace"],
                                        start_epoch, end_epoch + self.active_arm["drain_seconds"])
        import telemetry_native
        telemetry = telemetry_native.enrich(self.m["prometheus"], self.m["namespace"],
                                           telemetry, measurement.queries(self.m["namespace"]))
        r30.e24.atomic(folder / "telemetry_raw.json", telemetry)
        if any(k not in telemetry["series"] for k in self.m["required_metrics"]):
            raise r30.GateError("required_telemetry_missing")
        if self.m.get("r31_campaign"):
            collector = r30.ROOT / "load-testing" / "collect_metrics.py"
            expected = self.m["r31_campaign"].get("collector_sha256")
            if not expected or hashlib.sha256(collector.read_bytes()).hexdigest() != expected:
                raise r30.GateError("d0_d1_collector_source_drift")
            remote_collector = "/home/ubuntu/load-testing/collect_metrics.py"
            remote_hash = self.ssh(self.m["loadgen_ip"], ["sha256sum", remote_collector])
            if remote_hash.returncode or remote_hash.stdout.split()[0] != expected:
                raise r30.GateError("d0_d1_remote_collector_source_drift")
            jaeger = self.m["r31_campaign"].get("jaeger")
            if not jaeger: raise r30.GateError("d0_d1_jaeger_unregistered")
            remote_out = self.remote_folder(attempt) + "/d0_d1_telemetry"
            cmd = ["python3", remote_collector, "--start", str(int(start_epoch)),
                   "--end", str(int(end_epoch + self.active_arm["drain_seconds"])),
                   "--out", remote_out,
                   "--prometheus", self.m["prometheus"], "--jaeger", jaeger,
                   "--namespace", self.m["namespace"], "--pilot-telemetry",
                   "--raw-spans-out", remote_out + "/jaeger_server_spans.csv"]
            collected = self.ssh(self.m["loadgen_ip"], cmd, timeout=900)
            (folder / "d0_d1_telemetry").mkdir(exist_ok=True)
            (folder / "d0_d1_telemetry" / "collector.log").write_text(
                collected.stdout + collected.stderr, encoding="utf-8")
            if collected.returncode:
                raise r30.GateError("d0_d1_collector_failed")
            copy = ["scp", "-r", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                    "-i", "/root/.ssh/kltn_autoscaling",
                    "ubuntu@" + self.m["loadgen_ip"] + ":" + remote_out + "/.",
                    str(folder / "d0_d1_telemetry")]
            copied = subprocess.run(copy, env=dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock"),
                                    capture_output=True, text=True, timeout=120)
            if copied.returncode: raise r30.GateError("d0_d1_remote_copy_failed:" + copied.stderr[-300:])
            report = json.loads((folder / "d0_d1_telemetry" / "collect_report.json").read_text())
            if (report.get("prometheus_query_failures") or report.get("jaeger_failed_queries") or
                report.get("jaeger_truncated_windows")):
                raise r30.GateError("d0_d1_collector_incomplete")
        receipt = {"attempt_id": attempt, "trace_hash": self.active_arm["trace_hash"],
                "start_epoch": start_epoch, "end_epoch": end_epoch,
                "drain_seconds": self.active_arm["drain_seconds"],
                "quality_pass": raw["quality_pass"], "metrics": raw["metrics"],
                "censored_count": raw["censored_count"], "failed_count": len(raw["violations"]),
                "remote_final_sha256": hashlib.sha256((folder / "final_receipt.json").read_bytes()).hexdigest()}
        r30.e24.atomic(folder / "receipt.json", receipt)
        return receipt
