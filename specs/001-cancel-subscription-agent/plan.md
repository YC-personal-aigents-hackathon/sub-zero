# Implementation Plan: Subzero Subscription Cancellation Agent

**Branch**: `001-cancel-subscription-agent` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-cancel-subscription-agent/spec.md`

## Summary

A chat-driven agent cancels a subscription on a mock merchant site. One agent API sits behind two channels (iMessage, web chat). A code-level policy layer sits between the agent's proposed actions and the browser. The agent drives a cloud browser, verifies the result in code, and records every step and every block as a trace. A reviewer job turns failed traces into `lessons.md`, and an eval harness scores about 12 mock-site variants before and after. Approach details and open assumptions: [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.12 (agent, API, eval, reviewer); TypeScript with Next.js (App Router) for the dashboard; plain HTML for mock sites

**Primary Dependencies**: LangGraph (agent graph, `interrupt` for approval, Postgres checkpointer); OpenAI models via `langchain-openai` / `openai` behind `MODEL_LOOP` / `MODEL_REVIEWER`; FastAPI + uvicorn (agent API, mock sites); Supabase (Postgres, Realtime, Row Level Security) with `supabase-py` / `psycopg`; Next.js + `@supabase/supabase-js` (dashboard); Notte SDK (session + `act`/`execute`, vault, viewer, recordings); TraceRoot SDK (spans, eval runs); Photon SDK/webhook for iMessage; smol machines CLI/SDK for the isolated runtime. Exact SDK names/versions are unverified and confirmed in spike tasks T004, T005 (see research.md R1).

**Storage**: Supabase Postgres (ledger, cancel requests, approvals, receipts, playbooks as `jsonb`, `events` table feeding the dashboard through Realtime, LangGraph checkpoints); `lessons.md` as a plain file. Schema lives in `supabase/migrations/`

**Testing**: pytest. Unit tests for the policy layer and verifier; integration tests drive the agent against mock sites with a scripted fake model; eval harness is the end-to-end test

**Target Platform**: Agent process in a smol machine (Linux microVM); dashboard and mock sites on the host/laptop; browser is Notte cloud

**Project Type**: Web service + small web frontend (agent API with two channel adapters, dashboard, mock-site server)

**Performance Goals**: Full cancel under 3 minutes (SC-002). No throughput target; one conversation at a time

**Constraints**: Build window about 5 hours; browser session cap about 15 min; smol network mode set explicitly; hard deadline 17:00; no secrets in traces or model input

**Scale/Scope**: 1 demo user, 1 to 3 subscriptions, about 12 mock-site variants (3 held out), 5 policy rules

## Constitution Check

`.specify/memory/constitution.md` is still the unfilled template, so there are no project gates to evaluate. Gates adopted from the spec for this feature:

| Gate | Status |
|------|--------|
| Policy checks are code, not prompt (FR-010..FR-016) | Pass: policy module is a pure function called before every browser action |
| Ledger changes only after code verification (FR-007, FR-018) | Pass: verifier is separate from the model |
| All four sponsor tools in one run (FR-023) | Pass: see Structure and research R1 |
| Simplicity: no unrequested services | Pass: one agent API process; Supabase is the only external datastore; no queue or separate auth service |

Re-check after design: still passing. No complexity violations.

## Project Structure

### Documentation (this feature)

```text
specs/001-cancel-subscription-agent/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── agent-api.md
│   └── site-adapter.md
└── tasks.md             # created by /speckit-tasks
```

### Source Code (repository root)

```text
agent/
├── api.py               # FastAPI app: /chat, /approve, /ledger, /requests/{id}
├── intent.py            # LLM intent parser
├── loop.py              # LangGraph graph: observe -> propose -> policy -> execute, interrupt for approval
├── playbook.py          # save / replay with per-step checks
├── policy.py            # rules P1-P5, pure functions
├── approval.py          # pending approvals, cancel-pending state
├── verify.py            # post-condition check, receipt
├── ledger.py            # Supabase Postgres access, VirtualCard
├── trace.py             # TraceRoot span helpers
├── browser.py           # Notte session wrapper
└── lessons.md           # loaded on every run
channels/
├── photon.py            # iMessage adapter -> agent API
└── web.py               # web chat adapter
adapters/                # site adapters, one per domain, shared interface
mocksites/
├── server.py
└── variants/            # about 12 variants, seen/ and heldout/
eval/
├── run_eval.py          # runs all variants, reports pass rate + avg steps
└── reviewer.py          # failed traces -> lessons.md
dashboard/               # Next.js app: chat panel, ledger, live viewer, replays (Supabase Realtime)
supabase/
└── migrations/          # SQL schema, RLS policies, Realtime publication
infra/
└── smol/                # machine config (network mode, resources)
tests/
├── unit/                # policy, verify, intent
├── integration/         # agent vs mock sites with scripted model
└── contract/            # agent API shape
```

**Structure Decision**: Single Python repo for the agent, plus a Next.js app in `dashboard/` and SQL in `supabase/`. The agent runs inside the smol machine. Mock sites run outside it. Channels are thin adapters over one agent API so FR-004 holds by construction. The dashboard reads from Supabase (anon key, read-only RLS) and sends chat and approvals to the agent API.

## Complexity Tracking

No violations to justify.
