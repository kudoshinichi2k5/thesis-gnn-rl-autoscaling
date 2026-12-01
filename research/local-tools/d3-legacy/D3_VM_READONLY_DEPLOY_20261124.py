#!/usr/bin/env python3
"""Deploy verified D3 Python source to two existing VMs, without live experiments.

Run from WSL repo. Explicit --apply required. Does not invoke Kubernetes,
Locust, git, or any workload. Checks strict SSH host keys, compilation, SHA256,
and basic remote prerequisites; all failures remain NO-GO.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

APP_PATHS = [
    "research/d3/d3_prospective_collection.py",
    "load-testing/d3_e2e_contract.py",
    "load-testing/d3_ssh_bridge.py",
    "load-testing/d3_grouped_prometheus.py",
]
LOADGEN_PATHS = [
    "load-testing/d3_locust_adapter.py",
    "load-testing/d3_e2e_contract.py",
    "load-testing/d3_remote_runner.py",
]
OLD = "    locust = Path(args.locust_bin)\n    if not locust.exists():"
NEW = (
    "    locust = Path(args.locust_bin)\n"
    "    if not locust.is_absolute():\n"
    "        locust = HERE / locust\n"
    "    if not locust.is_file():"
)


def check_host(host: str) -> str:
    if not re.fullmatch(r"(?:[A-Za-z0-9_-]+@)?[A-Za-z0-9._-]+", host):
        raise ValueError(f"unsafe SSH destination: {host!r}")
    if host in {"root", "ubuntu", "localhost"}:
        raise ValueError("provide explicit remote host IP or DNS")
    return host


def prepared_remote_runner(repo: Path, apply: bool) -> None:
    p = repo / "load-testing/d3_remote_runner.py"
    s = p.read_text(encoding="utf-8")
    if NEW in s:
        print("ALREADY_FIXED load-testing/d3_remote_runner.py (Locust path anchored to script)")
        return
    if s.count(OLD) != 1:
        raise RuntimeError("STOP: remote runner differs from expected source; no automatic patch")
    patched = s.replace(OLD, NEW, 1)
    compile(patched, str(p), "exec")
    if not apply:
        print("NEEDS_FIX load-testing/d3_remote_runner.py (relative Locust path)")
        return
    backup = p.with_name(p.name + ".before_vm_deploy_20261124.bak")
    if backup.exists():
        raise RuntimeError(f"STOP: backup already exists, refuse overwrite: {backup}")
    backup.write_text(s, encoding="utf-8")
    p.write_text(patched, encoding="utf-8")
    print("PATCHED load-testing/d3_remote_runner.py; backup:", backup.name)


def checksum(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ssh_base(host: str, identity: Path | None) -> list[str]:
    opts = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=8", "-o", "NumberOfPasswordPrompts=0"]
    if identity:
        opts += ["-i", str(identity), "-o", "IdentitiesOnly=yes"]
    return opts + [host]


def scp_base(identity: Path | None) -> list[str]:
    opts = ["scp", "-B", "-q", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=8", "-o", "NumberOfPasswordPrompts=0"]
    if identity:
        opts += ["-i", str(identity), "-o", "IdentitiesOnly=yes"]
    return opts


def run(args: list[str], name: str, timeout: int = 25) -> str:
    try:
        proc = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"{name}: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"{name}: exit={proc.returncode}\n{proc.stderr.strip()[-1200:]}")
    return proc.stdout.strip()


def remote(host: str, identity: Path | None, shell_command: str, title: str) -> str:
    return run(ssh_base(host, identity) + [shell_command], title)


def check_remote_hashes(host: str, identity: Path | None, repo: Path,
                        entries: list[tuple[str, str]], remote_base: str) -> None:
    # entries: local relative path, relative path under remote_base
    quoted_paths = " ".join(shlex.quote(dst) for _, dst in entries)
    command = f"cd {remote_base} && sha256sum {quoted_paths}"
    output = remote(host, identity, command, f"remote hashes: {host}")
    observed = {}
    for line in output.splitlines():
        if "  " not in line:
            raise RuntimeError(f"bad sha256sum output from {host}")
        digest, file_name = line.split("  ", 1)
        observed[file_name] = digest
    for src, dst in entries:
        expected = checksum(repo / src)
        if observed.get(dst) != expected:
            raise RuntimeError(f"SHA256_MISMATCH {host}:{dst}")
    print(f"HASH_OK {host}: {len(entries)} files, byte-identical")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--node-app", default="ubuntu@192.168.120.242")
    parser.add_argument("--node-loadgen", required=True, help="ubuntu@actual-IP (do not enter placeholder <...>)")
    parser.add_argument("--identity", type=Path, default=Path.home() / ".ssh/kltn_autoscaling")
    parser.add_argument("--apply", action="store_true", help="patch local Locust path and copy/verify on VMs")
    args = parser.parse_args()
    repo = args.repo.resolve()
    app = check_host(args.node_app)
    loadgen = check_host(args.node_loadgen)
    if app == loadgen:
        raise RuntimeError("STOP: node-app and node-loadgen cannot be the same host")
    identity = args.identity.expanduser()
    if not identity.is_file():
        print("INFO: SSH identity not present; using existing SSH agent/config")
        identity = None
    all_files = set(APP_PATHS + LOADGEN_PATHS)
    for filename in sorted(all_files):
        p = repo / filename
        if not p.is_file():
            raise RuntimeError(f"STOP: missing WSL source: {p}")
        compile(p.read_bytes(), str(p), "exec")
    prepared_remote_runner(repo, apply=args.apply)
    print(f"LOCAL_SOURCE_OK: {len(all_files)} unique Python files compile")
    if not args.apply:
        print("CHECK_ONLY: no source/VM mutations; rerun with --apply to sync")
        return 0

    print("Testing SSH access first; strict host key validation is mandatory ...")
    for host in [app, loadgen]:
        reply = remote(host, identity, "printf 'SSH_READY\\n'", f"SSH {host}")
        if reply != "SSH_READY":
            raise RuntimeError(f"unexpected SSH reply from {host}: {reply!r}")
        print("SSH_OK", host)

    remote(app, identity, 'mkdir -p "$HOME/thesis-controller/research/d3" "$HOME/thesis-controller/load-testing"', "mkdir node-app paths")
    remote(loadgen, identity, 'mkdir -p "$HOME/load-testing"', "mkdir node-loadgen paths")
    for filename in APP_PATHS:
        dest = filename
        run(scp_base(identity) + [str(repo / filename), f"{app}:thesis-controller/{dest}"],
            f"scp node-app:{filename}", timeout=30)
    print("COPIED node-app:", len(APP_PATHS), "files")
    for filename in LOADGEN_PATHS:
        dest = filename[len("load-testing/"):]
        run(scp_base(identity) + [str(repo / filename), f"{loadgen}:load-testing/{dest}"],
            f"scp node-loadgen:{filename}", timeout=30)
    print("COPIED node-loadgen:", len(LOADGEN_PATHS), "files")

    check_remote_hashes(app, identity, repo, [(p, p) for p in APP_PATHS], '"$HOME/thesis-controller"')
    check_remote_hashes(loadgen, identity, repo,
                        [(p, p[len("load-testing/"):]) for p in LOADGEN_PATHS],
                        '"$HOME/load-testing"')

    app_files = " ".join(shlex.quote(p) for p in APP_PATHS)
    remote(app, identity,
           f'cd "$HOME/thesis-controller" && python3 -m py_compile {app_files} && '
           'test -f load-testing/locustfile.py && command -v kubectl >/dev/null && '
           'printf "APP_COMPILE_OK\\n"',
           "node-app compile and prerequisites")
    loadgen_files = " ".join(shlex.quote(p[len("load-testing/"):]) for p in LOADGEN_PATHS)
    remote(loadgen, identity,
           f'cd "$HOME/load-testing" && python3 -m py_compile {loadgen_files} && '
           'test -f locustfile.py && test -f arrival_models.py && '
           'test -x .venv/bin/locust && printf "LOADGEN_COMPILE_OK\\n"',
           "node-loadgen compile and prerequisites")
    print("VM_CODE_OK: Python syntax, paths, Locust binary and kubectl presence")

    # Do NOT use SSH agent forwarding, copy private keys, run Locust, or scale K8s.
    # A real bridge requires node-app -> node-loadgen authenticated SSH separately.
    print("\nDEPLOYMENT_OK: byte-identical source on both VMs (NO K8s mutation, NO Locust run)")
    print("NEXT_GATES: node-app -> loadgen SSH; loadgen -> frontend HTTP; capacity/baseline proof")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        print("VM_PREP_NO_GO:", exc, file=sys.stderr)
        raise SystemExit(2)
