#!/usr/bin/env python3
"""Rotate only the P2 Istio scrape token from node-observability."""
import json
import os
import pathlib
import ssl
import subprocess
import tempfile
import time
import urllib.request

ROOT = pathlib.Path('/home/ubuntu/monitoring-stack')
AUTH = ROOT / 'prometheus-remote-token.txt'
DEST = ROOT / 'p2-istio-token.txt'
CA = ROOT / 'k3s-ca.crt'
URL = 'https://10.42.0.208:6443/api/v1/namespaces/online-boutique/serviceaccounts/p2-istio-reader/token'
TARGETS = 'http://127.0.0.1:9090/api/v1/targets'


def check_targets():
    with urllib.request.urlopen(TARGETS, timeout=8) as response:
        rows = json.load(response)['data']['activeTargets']
    istio = [row for row in rows if row['labels'].get('job') == 'p2-istio-envoy']
    return len(istio) == 13 and all(row['health'] == 'up' for row in istio)


def main():
    body = json.dumps({'apiVersion': 'authentication.k8s.io/v1', 'kind': 'TokenRequest',
                       'spec': {'audiences': ['https://kubernetes.default.svc.cluster.local', 'k3s'],
                                'expirationSeconds': 28800}}).encode()
    request = urllib.request.Request(URL, data=body, method='POST', headers={
        'Authorization': 'Bearer ' + AUTH.read_text().strip(),
        'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, context=ssl.create_default_context(cafile=str(CA)), timeout=10) as response:
        status = json.load(response)['status']
    token = status['token']
    expiry = status['expirationTimestamp']
    if not token or not expiry:
        raise RuntimeError('TokenRequest omitted token or expiration')
    old = DEST.read_bytes()
    stat = DEST.stat()
    fd, name = tempfile.mkstemp(prefix='.p2-istio-token-', dir=ROOT)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write((token + '\n').encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.chown(name, stat.st_uid, stat.st_gid)
        os.chmod(name, 0o400)
        os.replace(name, DEST)
        try:
            subprocess.run(['docker', 'compose', 'up', '-d', '--no-deps', '--force-recreate', 'prometheus'],
                           cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
            for _ in range(12):
                time.sleep(5)
                try:
                    if check_targets():
                        print('P2 token rotated; 13/13 Istio targets UP; expires ' + expiry)
                        return
                except Exception:
                    pass
            raise RuntimeError('Istio targets did not recover after rotation')
        except Exception:
            # Roll back only to the prior file; do not log either credential.
            fd, rollback = tempfile.mkstemp(prefix='.p2-istio-rollback-', dir=ROOT)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(old)
            os.chown(rollback, stat.st_uid, stat.st_gid)
            os.chmod(rollback, 0o400)
            os.replace(rollback, DEST)
            subprocess.run(['docker', 'compose', 'up', '-d', '--no-deps', '--force-recreate', 'prometheus'],
                           cwd=ROOT, stdout=subprocess.DEVNULL)
            raise
    finally:
        if os.path.exists(name):
            os.unlink(name)


if __name__ == '__main__':
    main()
