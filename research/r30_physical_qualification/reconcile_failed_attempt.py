"""Read-only independent reconciliation of the stopped first attempt."""
import json
import argparse
import os
import subprocess
from pathlib import Path

here = Path(__file__).parent
parser = argparse.ArgumentParser()
parser.add_argument("--retry", action="store_true")
options = parser.parse_args()
auth = json.loads(Path("/tmp/r30-q05-retry1-owner-authorization.json" if options.retry else
                       "/tmp/r30-q05-owner-authorization.json").read_text())
folder = ("/home/ubuntu/r30-q-runs/9c7c8876-9af0-4048-9a41-7416c29b2391" if options.retry else
          "/home/ubuntu/r30-q-runs/63a3e441-c53e-45ea-8e9b-e985d09b2b45")
args = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-i", "/root/.ssh/kltn_autoscaling", "ubuntu@192.168.120.235",
        "python3", "/home/ubuntu/load-testing/r30-q-v1/r30_remote_runner.py",
        "status", "--folder", folder, "--nonce", auth["nonce"]]
result = subprocess.run(args, capture_output=True, text=True,
                        env=dict(os.environ, SSH_AUTH_SOCK="/tmp/kltn-r30-ssh-agent.sock"), timeout=15)
if result.returncode: raise RuntimeError(result.stderr[-300:])
status = json.loads(result.stdout)
receipt = {"owner_alive": status["owner_alive"], "final_exists": status["final_exists"],
           "checked_epoch": status["checked_epoch"],
           "owner_pid": status["owner"]["pid"], "owner_pgid": status["owner"]["pgid"],
           "nonce_sha256": __import__("hashlib").sha256(auth["nonce"].encode()).hexdigest()}
if receipt["owner_alive"]: raise RuntimeError("owned process remains alive")
(here / ("q_execution/retry_reconciliation.json" if options.retry else
         "q_execution/failed_attempt_reconciliation.json")).write_text(json.dumps(receipt, indent=2))
print(json.dumps(receipt))
