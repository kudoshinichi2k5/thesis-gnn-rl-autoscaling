from readonly_preflight import run_ssh
import json
from pathlib import Path

out = []
verify_rows = []
for level in (0.5, 1.0):
    code = ('import sys,json;sys.path.insert(0,"/home/ubuntu/load-testing/r30-q-v1");'
            'import d3_locust_adapter as d;'
            f't=d.build_trace_from_registration("nhpp",220100,900,{level});'
            'print(json.dumps({"trace_identity":d.am.trace_identity(t),'
            '"event_hash":d.planned_event_hash(t),"event_count":len(t["events"]),'
            '"rate_first":t["rate"][0],"rate_last":t["rate"][-1],'
            '"meta":t["meta"],"rate_hash":__import__("hashlib").sha256(json.dumps(t["rate"],sort_keys=True,separators=(",",":")).encode()).hexdigest()}))')
    r = run_ssh("192.168.120.235", ["python3", "-c", "'" + code + "'"])
    frozen = json.loads((Path(__file__).parents[2] / "research/digital-twin/history/E24_PHYSICAL_PREFLIGHT_RESULTS" /
                        "QUALIFICATION/CAMPAIGN/REGISTRATION/traces" /
                        f"nhpp-220100-{level:g}.json").read_text())
    actual = json.loads(r["stdout"]) if r["exit_code"] == 0 else r
    out.append({"level": level, "remote": actual,
                "frozen_rate_first": frozen["rate"][0], "frozen_rate_last": frozen["rate"][-1],
                "frozen_meta": frozen["meta"],
                "frozen_rate_hash": __import__("hashlib").sha256(json.dumps(frozen["rate"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()})
    if r["exit_code"] == 0:
        args = ["python3", "/home/ubuntu/load-testing/r30-q-v1/r30_remote_runner.py",
                "verify-trace", "--family", "nhpp", "--seed", "220100", "--duration", "900",
                "--multiplier", str(level), "--trace-identity", actual["trace_identity"],
                "--event-hash", actual["event_hash"], "--event-count", str(actual["event_count"])]
        check = run_ssh("192.168.120.235", args)
        verify_rows.append({"level": level, "exit_code": check["exit_code"],
                            "stdout": check["stdout"], "stderr": check["stderr"]})
(Path(__file__).parent / "current_preflight/remote_trace_probe.json").write_text(json.dumps(out, indent=2))
(Path(__file__).parent / "current_preflight/remote_trace_verification.json").write_text(json.dumps(verify_rows, indent=2))
print(json.dumps(out, indent=2))
print(json.dumps(verify_rows, indent=2))
