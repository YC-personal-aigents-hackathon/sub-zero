# Subzero

[![TraceRoot](https://img.shields.io/badge/Tracing-TraceRoot-blue)](https://traceroot.ai/docs)

Subzero is a chat agent being built to cancel subscriptions on mock merchant sites and prove renewal is off. Users can chat through iMessage or the web, set a hard spending cap, and approve the final cancellation. Code checks every proposed browser action, refuses over-cap offers even after a “yes,” and marks a subscription cancelled only after code verifies renewal is off with no renewal date. Traces record steps and policy blocks; an evaluation and lessons loop measures improvement. This hackathon repository is under active development: see the [task list](specs/001-cancel-subscription-agent/tasks.md) for implementation status.

## Tools used

| Tool | Role |
| --- | --- |
| smol machines | Isolated agent runtime with explicit network and resource limits |
| Notte | Browser sessions, vault placeholders, live view and recordings |
| TraceRoot | Request traces, policy blocks and evaluation visibility |
| Photon | iMessage chat and approvals |
| Supabase | Postgres ledger, approval checkpoints, Realtime and RLS |
| LangGraph | Agent graph and indefinite approval interrupts |
| OpenAI | Configurable loop and reviewer models |
| Next.js | Dashboard for chat, ledger, live browser and replays |
| FastAPI | Shared agent API for both chat channels |

The demo must show smol machines, Notte, TraceRoot and Photon together in one run. Components still being implemented are tracked in the task list above.

## Quickstart

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then run from the repository root:

```sh
uv sync --python 3.12
cp .env.example .env
# Fill the local .env with your team's configuration; never commit it.
uv run python -m agent.config
TRACEROOT_ENABLED=false PYTHON_DOTENV_DISABLED=1 uv run pytest
uv run uvicorn agent.api:app
```

`agent.config` lists missing required key names, never values. Configure `MODEL_LOOP`, `MODEL_REVIEWER`, `SUPABASE_DB_URL` and `MOCKSITE_URL` as well as the service keys in `.env.example`; the key check does not validate those settings or service connectivity. Keep OpenAI and Supabase service-role keys in the agent environment only. The dashboard receives only the Supabase URL and anon key.

Tests use fakes or scripted models, with tracing and `.env` loading disabled. Starting the API with configured credentials enables its TraceRoot startup integration. The API and other components may still contain stubs; a running server alone does not prove cancellation works. Full demo scenarios are in [quickstart.md](specs/001-cancel-subscription-agent/quickstart.md). Design and interfaces are in [AGENTS.md](AGENTS.md) and the [specification](specs/001-cancel-subscription-agent/spec.md).

## Team

| GitHub | Area |
| --- | --- |
| [shyam-1905](https://github.com/shyam-1905) | Agent core, policy, approval, API and repo setup |
| [sumanthvelagala](https://github.com/sumanthvelagala) | Browser, mock sites, smol runtime, verification and playbooks |
| [rcvgonzales](https://github.com/rcvgonzales) | Photon, web channels, intent parsing and tests |
| [cliu78](https://github.com/cliu78) | Supabase, ledger, tracing, evaluation and dashboard |

## BuilderBase submission checklist

Submit by **December 13, 2026, 17:00 PST**. This checklist prepares the submission; it does not indicate it has been submitted.

- [ ] Repo: https://github.com/YC-personal-aigents-hackathon/sub-zero
- [ ] One line: Subzero cancels subscriptions through chat with hard spending limits, explicit approval and code-verified proof that renewal is off.
- [ ] Tools: smol machines, Notte, TraceRoot, Photon, Supabase, LangGraph, OpenAI, Next.js and FastAPI.
- [x] Benchmark: our 12-site live run of the real agent (full write-up: [eval/LIVE_BENCHMARK.md](eval/LIVE_BENCHMARK.md)): baseline 5/12 verified (seen 3/9, held-out 2/3) → 10/12 (seen 8/9, held-out 2/3) after a one-setting fix found from the traces, at about 45 s per cancel; Old Iron Club is a correct `stopped_safely`, reported separately. personal-agent-bench: **no agent score**. We ran scripted Harbor adapters (no model) on the public tasks (0/5 → 5/5 trusted); TraceRoot's maintainers pointed out in review of their PR #5 that scripted solvers only show a script can pass those tasks, so we do not count that as an agent result. Official held-out tasks: not run.
- [ ] Attach evidence of all four sponsor tools in one run and the relevant trace/demo links.
- [ ] Complete and submit the BuilderBase form before 17:00 PST.
