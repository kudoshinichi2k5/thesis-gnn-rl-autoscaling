import json
import time
import os
import subprocess
import argparse
from pathlib import Path

hosts = {"node-app": "192.168.120.242", "node-loadgen": "192.168.120.235",
         "node-observability": "192.168.120.137"}
rows = []
for name, host in hosts.items():
    for _ in range(3):
        before = time.time()
        env = dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock")
        p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                            "-i", "/root/.ssh/kltn_autoscaling", "ubuntu@" + host,
                            "date", "-u", "+%s.%N"], capture_output=True, env=env, timeout=15)
        after = time.time()
        if p.returncode:
            rows.append({"host": name, "error": p.stderr.decode()})
            continue
        remote = float(p.stdout.strip())
        rows.append({"host": name, "rtt_seconds": after-before,
                     "offset_lower_seconds": remote-after,
                     "offset_upper_seconds": remote-before})
parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, default=Path(__file__).parent / "current_preflight/clock_probe.json")
options = parser.parse_args()
path = options.out
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(rows, indent=2))
print(json.dumps(rows))
