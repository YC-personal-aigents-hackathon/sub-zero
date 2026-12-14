# Evidence: the agent ran inside a smol machine (2026-12-13, 17:12 PST)

One command, run from the repo root on the demo laptop (smolvm 1.41, Apple Silicon):

```sh
uv run python infra/smol/spike.py --stretch --env-file .env
```

What it does: boots a microVM from `infra/smol/Smolfile` (2 vCPU, 2 GiB, explicit egress allowlist), installs
the agent's dependencies inside it, copies in `agent/`, `adapters/` and the mock-site variants, then runs a
real IronGym cancel with the production LangGraph loop, a Notte cloud browser and the policy layer. API keys
are passed at exec time with `--secret-env`. The VM is deleted at the end.

Result of the run (trimmed; the S3 replay links are presigned and expire after an hour):

```
[spike] cpus=2 memory_mib=2048 allowed_hosts=['api.notte.cc', 'us-prod.notte.cc', 'api.openai.com',
        'app.traceroot.ai', 'opjmwnbdhsukjzrwgxnk.supabase.co', 'api.photon.codes',
        'subzero-mocksites.onrender.com', 'pypi.org', 'files.pythonhosted.org']
[spike] machine subzero-spike-adb492 up (1.0s)
  cloud session 1 viewer: https://console.notte.cc/static/viewer?ws=wss://us-prod.notte.cc/sessions/81c0cb02-0...
  -> approval requested; user says yes (29s)
  cloud session 2 viewer: https://console.notte.cc/static/viewer?ws=wss://us-prod.notte.cc/sessions/29bf0e62-2...
   click L4 | allow      click B2 | allow      click B2 | allow      click L4 | allow
   select S1 Too expensive | allow      click B2 | allow      click B2 | needs_approval P3
outcome=pass | Renewal verified off. | 41s, 2 cloud sessions
evidence markers: ['plan-price = $40.00/mo', 'renewal-state = renewal: off', 'access-until = 2027-01-13']

PASS  vm_boot_with_resources     2 vCPU / 2048 MiB, 9 allowed hosts, up in 1.0s
PASS  allowlisted_host_reachable api.notte.cc -> 200
PASS  non_allowlisted_host_blocked https://example.com/ -> URLError (refused by the allowlist)
PASS  traceroot_span_emitted     span smol_spike, trace 5191bf5b6df52a3dd262e4d869577a4f
PASS  egress_denials_logged      denied dests: ['example.com']
PASS  agent_cancel_in_vm         outcome=pass | Renewal verified off. | 41s, 2 cloud sessions
OVERALL: PASS
```

All four sponsor tools appear in this one run: smol machines (the VM and its allowlist), Notte (two cloud
sessions: one up to the approval, a fresh one after it), TraceRoot (the span above) and the Notte replay
links. Photon is a separate listener (`python -m channels.photon`) calling the same API.

## Honest limits

- This is the cancel loop run inside the VM from a script. The always-on demo API (`uvicorn agent.runtime:app`)
  and the Photon listener still run on the host.
- Keys are passed with `--secret-env`, so they exist in the VM environment. `smolvm --credential` would hide
  them behind a placeholder (checked working on this machine) but is not wired in yet.
- Supabase uses a database connection string, which `--credential` cannot hide (it is not an HTTP header).

## How to show it live (about 60 seconds)

1. Run the command above in a visible terminal. Point at: the allowed-hosts list, "up (1.0s)", the P3
   "needs_approval" line, `outcome=pass | Renewal verified off`, and `non_allowlisted_host_blocked`.
2. Open the Notte viewer link it prints to watch the browser, and the TraceRoot trace id in app.traceroot.ai.
