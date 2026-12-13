# smol machine sandbox for the agent (T004)

The agent process runs inside a local smol machine (smolvm 1.41.0, Apple Silicon) with explicit
resources and an egress allowlist. `spike.py` proves it end to end and prints PASS/FAIL per check.

## Run

```bash
# from the repo root; secrets are read from ../.env (outside the repo) and never printed
.venv/bin/python infra/smol/spike.py              # core: boot, allowlist, Notte, TraceRoot (1 Notte session)
.venv/bin/python infra/smol/spike.py --stretch    # + the real IronGym cancel inside the VM (2 Notte sessions, ~50 s)
# options: --env-file PATH, --flags (pass policy as CLI flags instead of the Smolfile), --keep (don't delete the VM)
```

Last results (2026-12-13): all PASS. Boot in about 2 to 9 s, pip install in the VM about 11 s.
The guest opened a Notte cloud session, loaded `https://subzero-mocksites.onrender.com/irongym/` (title
"Home | IronGym") and sent span `smol_spike` to TraceRoot. `https://example.com` was refused.
With `--stretch` the run printed `outcome=pass | Renewal verified off.`

## What the spike does (real CLI calls)

```bash
smolvm machine create --name subzero-spike-XXXX --smolfile infra/smol/Smolfile -- sleep infinity
#   (same policy as flags: --image python:3.12-slim --cpus 2 --mem 2048 --allow-host api.notte.cc --allow-host ...)
smolvm machine start --name NAME
smolvm machine ls --json                     # shows cpus, memory_mib, allowed_hosts
smolvm machine exec --name NAME -- pip install notte-sdk traceroot
smolvm machine cp infra/smol/guest_check.py NAME:/root/guest_check.py
smolvm machine exec --name NAME --timeout 300s --secret-env NOTTE_API_KEY=NOTTE_API_KEY \
    --secret-env TRACEROOT_API_KEY=TRACEROOT_API_KEY -e TRACEROOT_HOST_URL=https://app.traceroot.ai \
    -- python /root/guest_check.py
smolvm machine egress-events --name NAME --json   # the refused destinations, e.g. example.com
smolvm machine stop --name NAME && smolvm machine delete --name NAME --cascade
```

Inside the VM (`guest_check.py`):
- Notte: `NotteClient().Session(solve_captchas=False, idle_timeout_minutes=5, max_duration_minutes=10)`, then
  `start()`, `execute(type="goto", url=...)`, `observe().metadata.title`, and `stop()` in a `finally`.
- TraceRoot: `traceroot.initialize()` (reads `TRACEROOT_API_KEY`, `TRACEROOT_HOST_URL`), a function wrapped in
  `@traceroot.observe(name="smol_spike")`, then `traceroot.flush()`. The trace id is printed.
- Allowlist: `urllib` to `https://api.notte.cc/health` returns 200. `https://example.com` raises URLError.

`--stretch` copies `agent/`, `adapters/`, `mocksites/__init__.py` and `mocksites/variants.py` to `/app`. It
installs `langgraph langgraph-checkpoint-postgres psycopg[binary] openai notte-sdk traceroot python-dotenv httpx`,
then runs `agent_run.py` (the team `cloud_run` script) with `MOCKSITE_URL=https://subzero-mocksites.onrender.com`.

## Allowlist (Smolfile `[network] allow_hosts`)

| Host | Why |
|---|---|
| api.notte.cc, us-prod.notte.cc | Notte API and session endpoint |
| api.openai.com | LLM |
| app.traceroot.ai | TraceRoot export (SDK default `DEFAULT_HOST_URL`) |
| opjmwnbdhsukjzrwgxnk.supabase.co | Supabase |
| api.photon.codes | Photon |
| subzero-mocksites.onrender.com | mock-site truth API (Notte's cloud browser loads the site itself) |
| pypi.org, files.pythonhosted.org | setup only, for `pip install` in the VM. Drop them after baking an image |

## Gotchas

- Smolfile schema in 1.41: top level `image`, `cpus`, `memory` (MiB), `net`. Then `[network]` with
  `allow_hosts`, `allow_host_patterns`, `allow_cidrs`, `deny_cidrs`, `block_private`, `credentials`. There is no
  `network.mode` key locally: `--allow-host` / `allow_hosts` turns on an allowlist, and everything else is denied.
  (A typo'd key makes smolvm list the valid fields.)
- `allow_hosts` are resolved to IPs **at VM start**. If a CDN host rotates IPs while the VM runs, restart it.
- Keep the VM alive with `-- sleep infinity` and run work through `machine exec`.
- Secrets go in with `exec --secret-env GUEST=HOST_VAR`. smolvm reads the host env var at launch and stores only
  the reference, so values never appear in argv or files. `--credential NAME=ENV@host` would hide the key from
  the guest entirely (placeholder plus host-side substitution). That is a possible hardening step and was not tested.
- notte-sdk calls `scarf.notte.cc` and `us.i.posthog.com` (telemetry). The allowlist refuses both, and nothing
  breaks.
- `agent_run.py` prints Notte replay URLs, which are presigned S3 links that expire after 1 h. The VM only gets
  them from the Notte API and never downloads them, so S3 does not need to be on the allowlist.
