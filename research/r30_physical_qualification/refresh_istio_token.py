"""Owner-approved dedicated Istio token refresh; never prints or saves token."""
from __future__ import annotations

import base64
import argparse
import datetime as dt
import json
import subprocess
import time
import urllib.request
from pathlib import Path

APP = "192.168.120.242"
OBS = "192.168.120.137"
KEY = "/root/.ssh/kltn_autoscaling"
SOCK = "/tmp/kltn-r30-ssh-agent.sock"
TOKEN = "/home/ubuntu/monitoring-stack/p2-istio-token.txt"
OUT = Path(__file__).parent / "current_preflight" / "istio_token_refresh_receipt.json"


def ssh(host, command, input_data=None, timeout=40):
    argv = ["wsl", "-d", "Ubuntu-20.04", "--", "env", "SSH_AUTH_SOCK=" + SOCK,
            "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=8", "-i", KEY, "ubuntu@" + host, command]
    result = subprocess.run(argv, input=input_data, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError("SSH command failed on " + host + ": " + result.stderr.decode("utf-8", "replace")[-300:])
    return result.stdout


def targets():
    with urllib.request.urlopen("http://192.168.120.137:9090/api/v1/targets?state=active", timeout=8) as r:
        payload = json.load(r)
    rows = [t for t in payload["data"]["activeTargets"] if t["labels"].get("job") == "p2-istio-envoy"]
    return {"count": len(rows), "up": sum(t["health"] == "up" for t in rows),
            "errors": sorted({t["lastError"] for t in rows if t.get("lastError")})}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args()
    record = {"started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "scope": "existing p2-istio-reader token and Prometheus-only recreate",
              "before_targets": targets(), "token_material_recorded": False}
    try:
        ssh(APP, "sudo -n k3s kubectl -n online-boutique get serviceaccount p2-istio-reader -o name")
        token = ssh(APP, "sudo -n k3s kubectl -n online-boutique create token p2-istio-reader --duration=8h").strip()
        fields = token.split(b".")
        if len(fields) != 3: raise RuntimeError("issued token malformed")
        claims = json.loads(base64.urlsafe_b64decode(fields[1] + b"=" * (-len(fields[1]) % 4)))
        remaining = claims["exp"] - time.time()
        if remaining < 7200: raise RuntimeError("issued token valid under two hours")
        record["issued_remaining_hours"] = round(remaining / 3600, 2)
        suffix = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = TOKEN + ".backup-" + suffix
        ssh(OBS, "sudo -n cp -p " + TOKEN + " " + backup)
        record["backup_path"] = backup
        ssh(OBS, "sudo -n tee " + TOKEN + " >/dev/null", input_data=token + b"\n")
        token = b""  # do not retain the credential beyond the transfer
        record["token_replaced"] = True
        ssh(OBS, "cd /home/ubuntu/monitoring-stack && sudo -n docker compose up -d --no-deps --force-recreate prometheus", timeout=90)
        record["prometheus_recreated"] = True
        time.sleep(15)
        record["after_targets"] = targets()
        record["status"] = "PASS" if record["after_targets"]["count"] == 13 and record["after_targets"]["up"] == 13 else "PARTIAL_RECONCILE"
    except Exception as exc:
        record["status"] = "FAILED_RECONCILE"
        record["error"] = str(exc)
    finally:
        record["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        options.out.parent.mkdir(parents=True, exist_ok=True)
        options.out.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(json.dumps(record))
    if record["status"] != "PASS": raise SystemExit(1)


if __name__ == "__main__": main()
