# AGENTS.md: Shared context for the Subzero team

Every human and every coding agent on this repo reads this file first. `CLAUDE.md` points here. Keep it accurate: if you change an interface or a decision, edit this file in the same commit.

## What we are building

Subzero: a chat agent that cancels a subscription on a mock site and proves renewal is off. A code-level policy layer enforces the spending cap and approval rules and every block shows in the trace. Full detail: `PRD.md`, `specs/001-cancel-subscription-agent/` (spec, plan, research, data-model, contracts, quickstart, tasks).

Hackathon: Sun 2026-12-13, SF. Held-out tasks 15:45, submit on BuilderBase by 17:00. Prompts and mock sites freeze at 15:45.

## Decisions that are settled (do not re-litigate)

- The spending cap is a **hard limit** (judging requires it). The agent refuses over-cap offers even if the user says yes. The user can raise the cap with an explicit command (`update_cap`), which is logged.
- Approval waits **indefinitely**. Ledger stays `cancel-pending`. After approval, open a fresh browser session and re-check page state before the final click.
- Pass = renewal verified off by code. A site with no online route ends as `stopped_safely`, reported separately, not a pass. A listed phone number: tell the user, and use chat or email on the site if available.
- Policy, verification and ledger changes are **code, never the model**. Credentials reach the browser only as vault placeholders.
- **Stack**: Python 3.12 + LangGraph for the agent (approval is a LangGraph `interrupt`, checkpointed to Postgres), OpenAI models, Supabase (Postgres, Realtime, RLS) for the database, Next.js for the dashboard, FastAPI for the agent API, Notte, smol machines, TraceRoot, Photon. Settled.
- **Secrets**: the Supabase service-role key and OpenAI key live only in the agent's environment; the dashboard gets the anon key only.
- **Subscription logins**: passwords enter through the credentials PUT endpoint and live in the subscription's Notte vault. The chat guard runs before intent parsing. Signed subscription links authorize the credential endpoints and vault-backed cancellation from raw web chat. See [the credentials API contract](specs/001-cancel-subscription-agent/contracts/credentials-api.md).
- **Virtual card**:
- **Benchmark**: held-out tasks are personal-agent-bench tasks released at 15:45, not our mock sites. Report public and held-out scores separately. Our variants are extra evidence.
- All four sponsor tools must appear in one run: smol machines, Notte, TraceRoot, Photon.
- Cut order if late: dashboard replay polish, then playbook replay (US6), then variants beyond 8. Never cut: cancel flow, policy, verification, eval and lessons loop, the four tools.

## Team and ownership

| Owner (GitHub) | Area | Tasks (see `tasks.md`) |
|---|---|---|
| `shyam-1905` | Agent core: loop, policy, approval, API skeleton, repo setup, Next.js dashboard + web chat | T001 T002 T003 T011 T012 T018 T019 T020 T021 T024 T025 T027 T028 T039 T053 T057 T059 T060 T044 T045 T046 T047 T048 T062 T066 T067 T068 T069 |
| `sumanthvelagala` | Browser wrapper, mock sites, smol machine, verifier, playbooks | T004 T006 T009 T010 T013 T014 T016 T037 T038 T049 T050 T051 T055 T063 T064 T065 |
| `rcvgonzales` | Photon + web channels, intent parsing, tests | T005 T015 T017 T022 T029 T030 T031 T032 T033 T034 T035 T036 |
| `cliu78` | Supabase schema, ledger, tracing, eval harness, reviewer | T007 T008 T023 T026 T040 T041 T042 T043 T054 T058 T061 |
| All | Full quickstart run, rehearsal | T052 T056 |

The person-to-area mapping is provisional. To swap, edit this table and the one in `tasks.md` in one commit.

**File ownership**: only the owner edits their files. Need a change elsewhere? Ask the owner, or make a small PR and tag them. `agent/loop.py` is shared by `shyam-1905` (T018, T039) and `sumanthvelagala` (T050, after T018 lands).

## PR merge agent

The monitor runs as a **Codex** agent in its own terminal pane (started from the lead's Orca session). Its rules are in `.claude/agents/pr-merger.md`; the Claude `pr-merger` subagent is not used. The rules define an agent that polls open PRs, reviews the diff, resolves conflicts, and squash-merges clean ones. It skips drafts and PRs labelled `hold` or `wip`. It never force-pushes and never pushes to `main`. When a conflict needs a judgement call it tags the PR author instead of guessing. To stop it from merging your PR, mark it draft or add the `hold` label.

## Interfaces to agree in the first 30 minutes

Each owner pushes a stub with signatures and docstrings before filling it in, so others can code against it.

| Module | Owner | Used by | Signature (stub first) |
|---|---|---|---|
| `agent/ledger.py` | cliu78 | all | CRUD for Subscription, CancelRequest, ActionLog, Approval, Offer, Receipt |
| `agent/trace.py` | cliu78 | all | `with trace.request(id) as trace_id`, `trace_url(trace_id)`, `traceparent()`, `with trace.resume_request(id, parent)`, `start_request(id)`, `step(name, **attrs)`, `block(rule_id, action)`, `cap_change(old_cap, new_cap)` |
| `agent/browser.py` | sumanthvelagala | loop, verify | `open`, `observe`, `act`, `screenshot`, `reload`, `viewer_url`, `close` |
| `adapters/base.py` | sumanthvelagala | loop, verify | see `contracts/site-adapter.md` |
| `supabase/migrations/` + `events` table | cliu78 | agent, dashboard | schema in data-model.md; agent writes `events`, dashboard reads via Realtime |
| `agent/policy.py` | shyam-1905 | loop, playbook | `check(action, context) -> Allow / Block / NeedsApproval`; `effective_price(action) -> Decimal | None` |
| `agent/api.py` | shyam-1905 | channels, dashboard | Subscription detail, credential PUT/DELETE and ledger login metadata in `contracts/credentials-api.md` |
| `channels/*.py` | rcvgonzales | api | `send(user_id, text, image_ref)` |

## How we stay in sync

1. **Start of work**: `git pull --rebase origin main`, then read `memory.md` (bottom 30 lines at least) and this file.
2. **Branches**: one branch per owner area, `feat/<github-login>-<area>`. Small commits. Open a PR to `main`; another person skims it. Never force-push `main`.
3. **When you finish a task or change an interface**: append an entry to `memory.md` (format below) and tick the task in `tasks.md` (`- [x]`), in the same commit as the code.
4. **Blocked?** Add a `BLOCKED` entry to `memory.md` naming who you need, and message them.
5. **Secrets**: never commit `.env`, keys or tokens. `.env.example` lists names only. Share real keys over a private channel.
6. **Agents**: if you are a coding agent, do the same on behalf of your human, and write to `memory.md` what you built, not what you plan to build.

## Tool setup (each teammate, once)

Installed on the lead's machine already: `notte` 0.0.96, `smolvm` 1.41.1, `traceroot` 0.11.0, `photon` 3.6.0, plus the Notte browser skill. Docs links and credits are in `HACKATHON.md`.

| Tool | Install | Then you must |
|---|---|---|
| Notte | `NOTTE_INSTALL_DIR=$HOME/.local/bin sh -c "$(curl -fsSL https://notte.cc/install-cli.sh)"`; `npx -y skills add nottelabs/notte-skills --skill notte-browser -y -g`; Python packages `notte` (local browser) and `notte-sdk` (cloud) are in `pyproject.toml` (T002) | `notte login` (approve the code yourself). For local browser tests, run `uv run patchright install chromium`. In CI/agent env set `NOTTE_API_KEY` |
| smol machines | `brew install smol-machines/tap/smolvm`; Python SDK package is `smolmachines` (not `smolvm` on PyPI) | Smoke test: `smolvm machine run --net --image alpine -- echo hello` |
| TraceRoot | `npm install -g traceroot-cli`; Python SDK `traceroot` in `pyproject.toml` | `traceroot login`, then claim Pro with code `PERSONALAGENT100` by Dec 16. LangChain/LangGraph auto-instrumentation exists (docs: integrations/langchain) |
| Photon | `npm install -g @photon-ai/cli` (3.x, Beta 2.0 API at `api.photon.codes/v1`) | Sign up at `app.beta.photon.codes`, create an API key, redeem the $100 credit, pair a phone for iMessage |
| Primitive | `npx primitive --help` (optional; email-only variant and email routes) | Redeem $500 on BuilderBase Resources |
| OpenAI | nothing to install | Redeem the $100 link on BuilderBase today; set `OPENAI_API_KEY` |

MCP servers (add per machine, then `/mcp` to sign in; they use browser login, no keys in the repo). `photon` is Photon's account MCP (OAuth, can change your project); `photon-docs` and `primitive-docs` are read-only docs; `smolmachines` is a local stdio server that creates microVMs on your machine:

```text
claude mcp add --transport http notte https://api.notte.cc/mcp
claude mcp add --transport http traceroot https://mcp.traceroot.ai/mcp
claude mcp add --transport http primitive-docs https://www.primitive.dev/mcp/docs
claude mcp add photon --transport http https://mcp.photon.codes/mcp
claude mcp add photon-docs --transport http https://photon.codes/docs/beta/mcp
claude mcp add smolmachines -e SMOL_TARGET=local -- npx -y smolmachines-mcp
```

The Supabase MCP is for the schema owner (`cliu78`) and the lead; ask for the project URL.

## Run and test

Filled in as the code lands (owner of each module adds their command here):

- Tracker: `python3 scripts/tracker.py` then open `tracker/index.html` (PR monitor refreshes it after each merge)
- Mock sites: `python -m mocksites.server` (sumanthvelagala)
- Agent API: `uvicorn agent.api:app` (shyam-1905)
- Deal monitor: the agent API schedules read-only searches and sends new cheaper offers through the channel router. Migration 0004 stores preference, last check and result hash. See the [deal alert controls](channels/README.md#deal-alerts).
- Tests: `PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false uv run pytest -q` (rcvgonzales). Single tests and what each proves: [tests/README.md](tests/README.md). CI runs the same on every PR.
- Photon listener: `python -m channels.photon` (rcvgonzales). Run order and the phone demo script: [channels/README.md](channels/README.md)
- Eval: `python -m eval.run_eval --version v1` or `--version v2` (cliu78). See [eval/README.md](eval/README.md). Each run saves split metrics, a local TraceRoot artifact and a separate `seen-failures.json` for T041. The built-in driver runs scripted interactions through the team graph. Use `--source team` to require the site registry or manifests.
- Reviewer: `python -m eval.reviewer` reads the newest completed v1 seen-failures.json only. Pass a specific file to pin the run and `--lessons PATH.md` for a preview. Actionable failures need MODEL_REVIEWER and OPENAI_API_KEY. The existing loop rereads agent/lessons.md on each proposal.
- Harbor public comparison runs via `python -m eval.bench --commands` and `--run` (cliu78). See [the T058 instructions](eval/README.md#reproduce). Keep the six organizer tasks separate from both the public comparison and the T040 fixtures.
- Trace checks run offline with `PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false uv run pytest -q tests/unit/test_trace.py`. Pass a request UUID, an action kind and numeric caps. The TraceRoot exporter omits raw model payloads, free text and arbitrary metadata. Run evaluation in a separate process if its text artifacts are needed.
- T023 request links use the optional `TRACEROOT_PROJECT_ID` from the hosted dashboard path `/projects/<id>/traces`. The API inserts the link with the request when hosted tracing is enabled and sampled. Otherwise `trace_url` stays null. The initial span closes when the graph returns or pauses. Each approval resumes as a child of that same root via the checkpoint's W3C `traceparent`. Use the ledger timestamps for elapsed time including the human wait. Run `tests/contract/test_request_trace.py` to check both channels and a worker restart offline.
- T048 finished runs fetch the latest closed Notte session's replay in the background and add `recording_url` to `cancel_requests` when available. The final reply can arrive before the link. Run `tests/contract/test_run_links.py` for the offline check.
- Scenarios to prove it works: `specs/001-cancel-subscription-agent/quickstart.md`

## Gotchas known so far

- Supabase service-role key bypasses RLS: keep it out of the dashboard, traces, prompts and git. The smol network allowlist must include the Supabase host and `api.openai.com`.
- OpenAI model ids are unconfirmed; check BuilderBase credits ($100 per person, redeem today).

- Judging criterion 04 lists smol machine, Notte and TraceRoot. Photon is not in it, so protect those three first. Photon still stays in the build.
- Team is 4 people. Pitch is in a room (Round 1, 17:00 to 18:30); live demos only for finalists.
- Event details, credits and codes: `HACKATHON.md`. It holds a wifi password, so keep it out of public pushes.

- Notte hosted agent APIs were removed in 1.10. Use session plus `act()`/`execute()`.
- Notte free tier caps a session at about 15 minutes. Start a fresh one before presenting.
- smol cloud networking defaults to open. Set `network.mode` and `resources` explicitly.
- The mock site must be reachable from Notte's cloud browser (public URL or tunnel).
- Photon image attachments and webhook shape are unconfirmed. Ask the Photon team.
- `.specify/memory/constitution.md` is still the blank template (T057).
