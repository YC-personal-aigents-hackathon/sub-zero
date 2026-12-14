"""T004 spike: run Subzero's browser + tracing calls inside a smol machine with an egress allowlist.

Usage (from the repo root):
    .venv/bin/python infra/smol/spike.py [--env-file ../.env] [--keep]

What it does:
  1. `smolvm machine create` with explicit --cpus/--mem and --allow-host entries
     (egress allowlist; anything else is refused by the host-side network stack).
  2. starts it, installs notte-sdk + traceroot inside (pypi hosts are on the allowlist for this).
  3. copies infra/smol/guest_check.py in and runs it with secrets passed by --secret-env
     (smolvm resolves the host env var at exec time; values never touch argv or files).
  4. guest checks: allowlisted host reachable, example.com blocked, Notte cloud session opens
     the mock site and reads its title, one TraceRoot span "smol_spike" is flushed.
  5. prints PASS/FAIL per check, then always stops and deletes the machine.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = "python:3.12-slim"
CPUS = 2
MEM_MIB = 2048

# Hosts the agent process needs at runtime.
RUNTIME_HOSTS = [
    "api.notte.cc",              # Notte API (session start/execute/observe/stop)
    "us-prod.notte.cc",          # Notte session websocket / CDP endpoint
    "api.openai.com",            # LLM
    "app.traceroot.ai",          # TraceRoot OTLP export (SDK default host)
    "opjmwnbdhsukjzrwgxnk.supabase.co",  # Supabase ledger / events
    "api.photon.codes",          # Photon channel
    "subzero-mocksites.onrender.com",    # mock-site truth API
]
# Only needed so `pip install` works inside the VM during setup.
SETUP_HOSTS = ["pypi.org", "files.pythonhosted.org"]
SECRETS = ["NOTTE_API_KEY", "TRACEROOT_API_KEY"]
BLOCKED_URL = "https://example.com/"
MOCK_URL = "https://subzero-mocksites.onrender.com/irongym/"


def load_env(path):
    """Load KEY=VALUE lines into os.environ without printing anything."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def smol(*args, check=True, timeout=600, capture=True):
    cmd = ["smolvm", "machine", *args]
    r = subprocess.run(cmd, text=True, capture_output=capture, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed rc={r.returncode}")
    return r


AGENT_SECRETS = ["NOTTE_API_KEY", "OPENAI_API_KEY", "VAULT_EMAIL", "VAULT_PASSWORD"]
AGENT_DEPS = ["langgraph", "langgraph-checkpoint-postgres", "psycopg[binary]", "openai", "notte-sdk", "traceroot", "python-dotenv", "httpx", "supabase", "fastapi"]  # supabase: agent.ledger (virtual card) is imported by the loop


def run_agent_cancel(name, results):
    """Copy agent/, adapters/, mocksites/{__init__,variants}.py into /app and run agent_run.py."""
    repo = HERE.parents[1]
    smol("exec", "--name", name, "--", "pip", "install", "-q", "--disable-pip-version-check",
         "--root-user-action=ignore", *AGENT_DEPS)
    smol("exec", "--name", name, "--", "mkdir", "-p", "/app/mocksites")
    for d in ("agent", "adapters"):
        smol("cp", str(repo / d), f"{name}:/app/{d}")
    for f in ("mocksites/__init__.py", "mocksites/variants.py"):
        smol("cp", str(repo / f), f"{name}:/app/{f}")
    smol("cp", str(HERE / "agent_run.py"), f"{name}:/app/agent_run.py")
    ex = ["exec", "--name", name, "--timeout", "900s", "-w", "/app",
          "-e", "MOCKSITE_URL=https://subzero-mocksites.onrender.com",
          "-e", "TRACEROOT_ENABLED=false", "-e", "PYTHONUNBUFFERED=1"]
    for k in AGENT_SECRETS:
        if os.environ.get(k):
            ex += ["--secret-env", f"{k}={k}"]
    ex += ["--", "python", "/app/agent_run.py"]
    t = time.time()
    r = smol(*ex, check=False, timeout=1000)
    # Presigned replay URLs are long and expire in 1 h: show them truncated.
    shown = [l[:110] + ("..." if len(l) > 110 else "") for l in r.stdout.splitlines()]
    print("[spike] --- agent run inside VM ---\n" + "\n".join(shown[-40:]), flush=True)
    out = r.stdout
    ok = "outcome=pass" in out and "Renewal verified off" in out
    detail = next((l for l in out.splitlines() if l.startswith("outcome=")), (r.stderr or "")[-400:])
    results["agent_cancel_in_vm"] = (ok, f"{detail} ({time.time()-t:.0f}s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default=str(HERE.parents[2] / ".env"))
    ap.add_argument("--flags", action="store_true",
                    help="pass resources/allowlist as CLI flags instead of the Smolfile")
    ap.add_argument("--stretch", action="store_true",
                    help="also run the real IronGym cancel (agent/ + adapters/) inside the VM")
    ap.add_argument("--keep", action="store_true", help="do not delete the machine at the end")
    a = ap.parse_args()
    load_env(a.env_file)
    os.environ.setdefault("TRACEROOT_HOST_URL", "https://app.traceroot.ai")
    missing = [k for k in SECRETS if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing env vars: {missing}")

    name = f"subzero-spike-{uuid.uuid4().hex[:6]}"
    results = {}
    if a.flags:  # same policy expressed as CLI flags
        create = ["create", "--name", name, "--image", IMAGE,
                  "--cpus", str(CPUS), "--mem", str(MEM_MIB)]
        for h in RUNTIME_HOSTS + SETUP_HOSTS:
            create += ["--allow-host", h]
    else:        # default: the checked-in Smolfile is the single source of truth
        create = ["create", "--name", name, "--smolfile", str(HERE / "Smolfile")]
    create += ["--", "sleep", "infinity"]  # keep the VM alive; work comes in via `exec`

    t0 = time.time()
    try:
        smol(*create)
        smol("start", "--name", name)
        info = json.loads(smol("ls", "--json").stdout)
        info = info if isinstance(info, list) else info.get("machines", [])
        m = next(x for x in info if x.get("name") == name)
        print(f"[spike] cpus={m.get('cpus')} memory_mib={m.get('memory_mib')} "
              f"allowed_hosts={m.get('allowed_hosts')}", flush=True)
        results["vm_boot_with_resources"] = (bool(m.get("cpus") and m.get("memory_mib") and m.get("allowed_hosts")),
                                             f"{m.get('cpus')} vCPU / {m.get('memory_mib')} MiB, "
                                             f"{len(m.get('allowed_hosts') or [])} allowed hosts, up in {time.time()-t0:.1f}s")
        print(f"[spike] machine {name} up ({time.time()-t0:.1f}s)", flush=True)

        t1 = time.time()
        smol("exec", "--name", name, "--", "pip", "install", "-q", "--disable-pip-version-check",
             "--root-user-action=ignore", "notte-sdk", "traceroot")
        print(f"[spike] pip install inside VM ok ({time.time()-t1:.1f}s)", flush=True)
        smol("cp", str(HERE / "guest_check.py"), f"{name}:/root/guest_check.py")

        ex = ["exec", "--name", name, "--timeout", "300s",
              "-e", f"SPIKE_MOCK_URL={MOCK_URL}", "-e", f"SPIKE_BLOCKED_URL={BLOCKED_URL}",
              "-e", f"TRACEROOT_HOST_URL={os.environ['TRACEROOT_HOST_URL']}"]
        for k in SECRETS:
            ex += ["--secret-env", f"{k}={k}"]
        ex += ["--", "python", "/root/guest_check.py"]
        if a.stretch:  # the agent run opens its own Notte sessions; skip the extra one
            ex += ["allowlist", "traceroot"]
        r = smol(*ex, check=False)
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                d = json.loads(line[7:])
                check, ok = d.pop("check"), d.pop("ok")
                results[check] = (ok, json.dumps(d))
        if r.returncode != 0:
            results["guest_script"] = (False, (r.stderr or "")[-400:])

        ev = smol("egress-events", "--name", name, "--json", check=False)
        try:
            dests = sorted({e.get("dest") for e in json.loads(ev.stdout or "[]")})
        except ValueError:
            dests = []
        results["egress_denials_logged"] = ("example.com" in dests, f"denied dests: {dests}")

        if a.stretch:
            run_agent_cancel(name, results)
    except Exception as e:  # noqa: BLE001
        results["spike_error"] = (False, type(e).__name__)
    finally:
        if not a.keep:
            smol("stop", "--name", name, check=False, timeout=120)
            smol("delete", "--name", name, "--cascade", check=False, timeout=120)
            print(f"[spike] machine {name} stopped and deleted", flush=True)

    print("\n=== T004 smol spike summary ===")
    ok_all = True
    for k, (ok, detail) in results.items():
        ok_all &= bool(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {k}  {detail}")
    print("OVERALL:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
