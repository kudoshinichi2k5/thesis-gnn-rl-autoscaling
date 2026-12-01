"""Read-only WSL/SSH Kubernetes snapshot. Never reads kubeconfig or secrets."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import time
from pathlib import Path


def run_ssh(host, args, timeout=45):
    cmd = ["wsl", "-d", "Ubuntu-20.04", "--", "env",
           "SSH_AUTH_SOCK=/tmp/kltn-r30-ssh-agent.sock", "ssh",
           "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=8", "-i", "/root/.ssh/kltn_autoscaling",
           f"ubuntu@{host}", *args]
    before = time.time()
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    after = time.time()
    return {"exit_code": p.returncode, "stdout": p.stdout.decode("utf-8", "replace"),
            "stderr": p.stderr.decode("utf-8", "replace"),
            "local_before_epoch": before, "local_after_epoch": after}


def collect(host, namespace, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    commands = {
        "hostname": ["hostname"],
        "clock": ["date", "-u", "+%s.%N"],
        "context": ["sudo", "-n", "k3s", "kubectl", "config", "current-context"],
        "namespace": ["sudo", "-n", "k3s", "kubectl", "get", "namespace", namespace, "-o", "json"],
        "nodes": ["sudo", "-n", "k3s", "kubectl", "get", "nodes", "-o", "json"],
        "pods_all": ["sudo", "-n", "k3s", "kubectl", "get", "pods", "-A", "-o", "json"],
        "deployments": ["sudo", "-n", "k3s", "kubectl", "-n", namespace, "get", "deployments", "-o", "json"],
        "hpa": ["sudo", "-n", "k3s", "kubectl", "-n", namespace, "get", "hpa", "-o", "json"],
        "quotas": ["sudo", "-n", "k3s", "kubectl", "-n", namespace, "get", "resourcequota", "-o", "json"],
        "limits": ["sudo", "-n", "k3s", "kubectl", "-n", namespace, "get", "limitrange", "-o", "json"],
        "services": ["sudo", "-n", "k3s", "kubectl", "get", "services", "-A", "-o", "json"],
    }
    receipts = {}
    for name, args in commands.items():
        try:
            r = run_ssh(host, args)
        except Exception as exc:
            r = {"exit_code": None, "stdout": "", "stderr": type(exc).__name__ + ": " + str(exc)}
        raw = r.pop("stdout")
        r["stdout_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        if r["exit_code"] == 0:
            (out / f"{name}.json" if name in {"namespace", "nodes", "pods_all", "deployments", "hpa", "quotas", "limits", "services"} else out / f"{name}.txt").write_text(raw, encoding="utf-8")
        receipts[name] = r
    receipts["captured_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    receipts["metadata"] = {"host": host, "namespace": namespace}
    (out / "receipts.json").write_text(json.dumps(receipts, indent=2), encoding="utf-8")
    print(json.dumps({k: v.get("exit_code") for k, v in receipts.items() if isinstance(v, dict)}))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", required=True)
    p.add_argument("--namespace", default="online-boutique")
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    collect(a.host, a.namespace, a.out)


if __name__ == "__main__":
    main()
