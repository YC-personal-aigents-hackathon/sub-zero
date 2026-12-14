# memory.md: Team build log

Append-only. Newest entry at the bottom. One entry per finished task, interface change, decision or blocker. Humans and agents both write here. Read the last 30 lines before you start.

## Entry format

```
### YYYY-MM-DD HH:MM | <github-login> | <T-ids or topic> | DONE | CHANGED | DECISION | BLOCKED
What: one or two lines on what exists now.
Files: paths touched.
Interface: signature or contract others rely on (if any).
Gotchas: anything that will bite the next person (if any).
Needs: who or what you are waiting on (BLOCKED only).
```

Do not put secrets or personal data here.

---

### 2026-12-13 | shyam-1905 | planning | DECISION
What: Spec, plan, research, data model, contracts, quickstart and 57 tasks created under `specs/001-cancel-subscription-agent/`. Spending cap is a guardrail the user can override; approval waits indefinitely; no-online-route runs end as `stopped_safely`.
Files: `PRD.md`, `specs/001-cancel-subscription-agent/*`, `AGENTS.md`, `memory.md`, `CLAUDE.md`.
Gotchas: Person-to-area mapping is provisional (see `AGENTS.md`). SDK names for Notte, TraceRoot, Photon and smol are unverified until spikes T004 and T005 finish.

### 2026-12-13 | shyam-1905 | HACKATHON.md review | DECISION
What: Added bench runner (T058, cliu78), virtual-card hard limit rule P6 (T059, shyam-1905) and README badge plus submission (T060, shyam-1905). Spec gains FR-026, FR-027, SC-009, SC-010. Team is 4, not 3.
Files: `PRD.md`, `AGENTS.md`, `specs/001-cancel-subscription-agent/{spec,research,data-model,tasks}.md`.
Gotchas: How our agent plugs into Harbor is unverified; cliu78 should spike it early. Held-out tasks are bench tasks, so avoid site-specific rules in lessons.

### 2026-12-13 | shyam-1905 | spending cap | DECISION
What: Reversed the guardrail decision. The cap is now a HARD limit: over-cap offers are refused even if the user says yes. The user can raise the cap only with an explicit `update_cap` command (logged). The virtual card limit always equals the cap, so a charge above it is declined independently of policy. No separate rule P6.
Files: `AGENTS.md`, `specs/001-cancel-subscription-agent/{spec,research,data-model,tasks,quickstart}.md`, `contracts/agent-api.md`.
Interface: intent set gains `update_cap` (T015, rcvgonzales). `agent/trace.py` no longer needs an `override(...)` helper.
Gotchas: Earlier memory entries that say "guardrail" or "override" are superseded by this one.

### 2026-12-13 | shyam-1905 | tech stack | DECISION
What: Stack settled: Next.js dashboard, Supabase (Postgres, Realtime, RLS) replacing SQLite, LangGraph for the agent graph (approval via `interrupt` + Postgres checkpointer), OpenAI models. The `/events` SSE route is gone; the agent writes an `events` table and the dashboard subscribes via Realtime. New tasks T061 (Supabase project, cliu78), T062 (Next.js scaffold, cliu78).
Files: `PRD.md`, `AGENTS.md`, `specs/001-cancel-subscription-agent/{plan,research,data-model,tasks}.md`, `contracts/agent-api.md`.
Interface: `supabase/migrations/0001_init.sql` and the `events` table are the contract between agent and dashboard.
Gotchas: Service-role key and OpenAI key only in the agent env. OpenAI model ids and LangGraph + TraceRoot tracing are unverified; spike in T004.

### 2026-12-13 | rcvgonzales | T015 | DONE
What: `agent/intent.py` parses track / cancel / status / update_cap / unknown. Rules handle explicit phrasings first; optional LLM classifier (`openai_classifier()`, uses `MODEL_LOOP`) only for the rest. `update_cap` needs an explicit amount and is never produced from a model guess. Unknown returns a clarifying question.
Files: `agent/intent.py`, `tests/unit/test_intent.py`, `agent/__init__.py`, `tests/__init__.py`, `tests/unit/__init__.py`.
Interface: `parse_intent(text, classifier=None) -> Intent(name, service, monthly_price, cap, clarification)`; `parse_decision(text) -> "approved"|"declined"|None` for yes/no replies (use in T032).
Gotchas: Empty `__init__.py` files overlap with T001 (shyam-1905); harmless on merge. Caller applies the cap change to Subscription and VirtualCard and logs it.

### 2026-12-13 | shyam-1905 | T061, T007 (schema half) | DONE
What: Applied `supabase/migrations/0001_init.sql` to the Subzero Supabase project via the Supabase MCP. 9 tables (subscriptions, virtual_cards, cancel_requests, action_log, approvals, offers, receipts, playbooks, events), enums, RLS on all, anon read-only on all but `playbooks`, Realtime on `events`, `subscriptions`, `cancel_requests`. A trigger keeps `virtual_cards.limit` equal to `subscriptions.cap`.
Files: `supabase/migrations/0001_init.sql`.
Interface: `subscriptions.user_ref` is the channel user id. `events.type` is one of step, block, approval_requested, viewer_url, done. Agent writes with the service-role key; dashboard reads with the anon key.
Gotchas: Anon read is public, so demo data only. `playbooks` has no anon policy on purpose. The `rls_auto_enable()` advisory is a Supabase-provided function, not ours. The access layer `agent/ledger.py` (rest of T007) is still to write. Project URL: https://opjmwnbdhsukjzrwgxnk.supabase.co

### 2026-12-13 | rcvgonzales | T005 | CHANGED
What: `channels/photon_spike.py` written (Socket.IO in, `send_message` out, stub agent uses `parse_intent`). Imports verified; NOT yet run live: needs `PHOTON_PROJECT_ID` (`pho_prj_...`) and a paired phone. Our key is Photon Beta (2.0), so `photonhq-api==0.6.0`, host `api.photon.codes`. Image support: Beta iMessage supports attachments; send shape still to confirm live.
Files: `channels/photon_spike.py`, `channels/__init__.py`, `research.md` (R2 note).
Gotchas: Add `photonhq-api==0.6.0`, `python-socketio[asyncio_client]`, `aiohttp` to pyproject (T002, shyam-1905). Env names: `PHOTON_API_KEY`, `PHOTON_PROJECT_ID`.

### 2026-12-13 | shyam-1905 | tool install | DONE
What: Installed on the lead's machine: Notte CLI 0.0.96 (~/.local/bin), smolvm 1.41.1 (brew), traceroot-cli 0.11.0 and @photon-ai/cli 3.6.0 (npm global), Notte browser skill. Added MCP servers (project scope, local `.mcp.json`, not pushed): notte, traceroot, primitive-docs, plus supabase.
Files: `AGENTS.md` (new "Tool setup" section), `research.md` R3b.
Needs: Each person must log in themselves: `notte login`, `traceroot login`, Photon sign-up and key, then `/mcp` sign-in for notte, traceroot. OpenAI, Photon, Primitive credits must be redeemed on BuilderBase.
Gotchas: TraceRoot has LangGraph, Notte and smol machines integrations, so the tracing risk is smaller. Python SDKs (notte-sdk, smolmachines, traceroot, langgraph, openai) are not installed yet; they go in `pyproject.toml` (T002, shyam-1905). System Python is 3.9, the project needs 3.12 (use `uv`).

### 2026-12-13 | shyam-1905 | T002 (partial) | DONE
What: Created `pyproject.toml` (Python >=3.12, managed by uv) with `smolmachines` (import `from smol import Machine`) and `photonhq-api==0.6.0` (import `from photon_api import Photon`). Both import cleanly. Added `.gitignore` (`.venv/`, `.env`, `__pycache__/`).
Files: `pyproject.toml`, `uv.lock`, `.gitignore`.
Gotchas: Use `uv sync` then `uv run ...`; do not pip install into system Python 3.9. `smolvm` on PyPI is a different project, use `smolmachines`. Still to add under T002: fastapi, uvicorn, pytest, langgraph, langgraph-checkpoint-postgres, langchain-openai, openai, supabase, psycopg, notte-sdk, traceroot, `.env.example`.

### 2026-12-13 | shyam-1905 | T002 + skeleton | DONE
What: Added all Python deps (fastapi, langgraph, openai, supabase, notte-sdk, traceroot, pytest...) and `.env.example`. Created stubs matching the AGENTS.md interfaces: `agent/{api,loop,policy,approval,verify,ledger,trace,browser,playbook,config}.py`, `adapters/base.py`, `channels/{photon,web}.py`, `mocksites/server.py`, `eval/*`, `infra/smol/Smolfile`. `policy.check` already enforces the hard cap (P1). Everything else raises NotImplementedError or returns placeholders.
Files: see above. Owners fill in their own stubs; do not rename modules or signatures without updating AGENTS.md.
Needs: `cp .env.example .env`, fill keys, then `uv sync` and `uv run python -m agent.config` (lists missing keys). Photon and TraceRoot projects are created by each person logging in (`photon login`, `traceroot login`); put keys in `.env` only.
Gotchas: traceroot SDK on PyPI is 0.5.2 (CLI is 0.11.0). Smol allowlist in `infra/smol/Smolfile` is a comment until T004.

### 2026-12-13 | shyam-1905 | TraceRoot setup | DONE
What: Ran `npx -y traceroot-cli@0.10.0 setup --project 81a34196-e79d-4f35-987b-b1d8a147bfd3`; smoke trace sent and setup reported complete. `agent/trace.init()` enables LANGCHAIN and OPENAI integrations and runs on FastAPI startup.
Files: `agent/trace.py`, `agent/api.py`, `.env.example`, `.claude/skills/traceroot-instrument-repo/`.
Needs: Each teammate gets the TraceRoot key privately and sets `TRACEROOT_API_KEY` and `TRACEROOT_HOST_URL=https://app.traceroot.ai` in `.env`. Load `.env` with `load_dotenv()` before use. Run tests with `TRACEROOT_ENABLED=false`.
Gotchas: `.traceroot/` is self-gitignored (holds the key). Still to do: Photon project, then wrap `/chat` in an outer `@observe` span once it exists.

### 2026-12-13 | rcvgonzales | T005 | DONE
What: Photon round trip proven live on WhatsApp (in via Socket.IO, stub reply delivered). iMessage inbound also works on the shared line; a threaded iMessage reply failed (502), unthreaded dispatched. Findings in `research.md` R2.
Files: `channels/photon_spike.py`, `research.md`, `tasks.md`.
Interface: Send with `projects.send_message(spaceId=message.space.id, senderId=message.receivedBy.id, content={type:"text",format:"plain",text})`, header `idempotency-key`, no `parentMessageId`. Env: `PHOTON_API_KEY`, `PHOTON_PROJECT_ID`.
Gotchas: Attachments untested. SDK `projects.get` breaks; use `list_messages`. Delivery failure shows only in the sent message's `status`/`failure`.

### 2026-12-13 | rcvgonzales | T031 | DONE
What: `channels/photon.py`: Socket.IO inbound -> `POST {AGENT_API_URL}/chat` (channel `imessage`, also used for WhatsApp) -> reply sent back; `send(user_id, text, image_ref)` for the API to call. Image goes out as a "Screenshot: <url>" link (attachments untested). Run: `python -m channels.photon`.
Files: `channels/photon.py`, `tests/unit/test_channels.py`, `pyproject.toml` (added python-dotenv, python-socketio[asyncio_client], aiohttp, httpx).
Interface: `send(user_id, text, image_ref=None)`; `user_id` = the sender's handle and must have messaged us before (raises `LookupError` otherwise). shyam-1905: call `channels.photon.send(...)` for approval requests when `Approval.channel == "imessage"`.
Gotchas: Cursor is in memory, so a restart skips messages sent while down. Not yet run against the real /chat (T012 still stubs).

### 2026-12-13 | rcvgonzales | T033 | DONE
What: `channels/web.py`: `POST /web/chat {user_id,text}` forwards with `channel="web"`; `GET /web/messages/{user_id}?after=` returns agent-initiated messages (approval requests, receipts) for the page to poll; `send(user_id, text, image_ref)` is the outbound.
Files: `channels/web.py`, `tests/unit/test_channels.py`.
Interface: shyam-1905: `app.include_router(channels.web.router)` in `agent/api.py`; optionally set `channels.web.chat_fn` to the in-process chat handler to avoid the loopback HTTP call. cliu78: the dashboard chat polls `/web/messages/{user_id}`.
Gotchas: Outbox is in memory (demo scale), lost on restart.

### 2026-12-13 | rcvgonzales | T031 | CHANGED
What: `channels.photon.send` now sends the text, then tries the image as a real attachment (upload + attachment send); if refused it sends a "Screenshot: <ref>" link. Live: WhatsApp refuses attachments (422 UNSUPPORTED_CONTENT), fallback verified delivered. iMessage attachment not tested.
Files: `channels/photon.py`, `tests/unit/test_channels.py` (34 tests), `research.md` R2.
Gotchas: For the fallback to be useful, `image_ref` should be a public URL (e.g. the dashboard screenshot link), not a local path. A local path works for the attachment attempt only. Logs now carry metadata only (P5).

### 2026-12-13 | rcvgonzales | T033 | CHANGED
What: Web chat no longer trusts a client-sent user ID (review by shyam-1905). `POST /web/session` returns an opaque token; `/web/chat` and `GET /web/messages` need `Authorization: Bearer <token>` and derive the user ID server-side. Routes: `/web/chat {text}`, `/web/messages?after=`. Photon: a failed reply send no longer stops the listener or reruns the agent; replies are parked and resent by `retry_pending`.
Files: `channels/web.py`, `channels/photon.py`, `tests/unit/test_channels.py`, `uv.lock`.
Interface: cliu78: dashboard chat calls `/web/session` once, keeps the token, polls `/web/messages`. shyam-1905: use the `user_id` that `/chat` receives (server-derived) when calling `channels.web.send`.
Gotchas: Sessions and outbox are in memory (lost on restart). Personal WhatsApp is not released by Photon, so attachments fail there; images work only on the iMessage line.

### 2026-12-13 | rcvgonzales | T031 | CHANGED
What: Image attachment sent to the iMessage line (teammate's number, with their OK): upload + attachment send accepted by Photon, status `dispatched`, no failure. Visual confirmation on the phone still pending.
Files: `research.md` R2.
Gotchas: rcvgonzales cannot use their own iMessage (Apple ID issue), so iMessage tests go through a teammate's number.

### 2026-12-13 | rcvgonzales | T031 | DECISION
What: Screenshots go out as a link in the message text, always. Live tests: iMessage accepts attachments (`dispatched`) but the image never appeared on the teammate's phone (PNG and JPEG); personal WhatsApp refuses them. Real attachments are opt-in with `PHOTON_SEND_ATTACHMENTS=1`, sent in addition to the link.
Files: `channels/photon.py`, `tests/unit/test_channels.py`, `research.md` R2.
Interface: unchanged `send(user_id, text, image_ref)`. shyam-1905 and cliu78: pass `image_ref` as a PUBLIC URL (e.g. the dashboard screenshot link). A local path is useless on a phone. Needs a stable screenshot URL from whoever stores screenshots (Supabase Storage public bucket or dashboard route).

### 2026-12-13 13:16 | shyam-1905 | T001 | DONE
What: Verified every directory in plan.md and existing Python package initializers. Added tracked placeholders for the dashboard, seen/held-out mock variants, and integration/contract tests. Static fixture and empty test directories do not need Python initializers.
Files: dashboard/.gitkeep, mocksites/variants/{seen,heldout}/.gitkeep, tests/{integration,contract}/.gitkeep, specs/001-cancel-subscription-agent/tasks.md.
Gotchas: Existing supabase/migrations and infra/smol retained.

### 2026-12-13 13:16 | shyam-1905 | T003 | DONE
What: Confirmed unchanged config.get(name, default) loads model names, service keys, SUPABASE_DB_URL and MOCKSITE_URL using dummy environment values; checked missing-value failure and default behavior. MOCKSITE_URL already exists in .env.example, so no config change was needed.
Files: specs/001-cancel-subscription-agent/tasks.md (verification tick only).
Gotchas: Config CLI checks only its REQUIRED key list; models, DB URL and mock-site URL must also be configured. Checks disabled dotenv loading; no .env or live service access.

### 2026-12-13 13:16 | shyam-1905 | T057 | DONE
What: Replaced the blank constitution with P1-P5, code-owned policy/verification/ledger changes, hard cap, indefinite approval, fresh-session checks, credential isolation and verified completion.
Files: .specify/memory/constitution.md, specs/001-cancel-subscription-agent/tasks.md.
Gotchas: AGENTS.md and plan.md still describe the constitution as blank; those files are outside this task's edit allowlist. Settled decisions and interfaces are unchanged.

### 2026-12-13 13:16 | shyam-1905 | T060 | DONE
What: Added README with project description, tool roles, quickstart, team table, TraceRoot badge and BuilderBase submission checklist due 17:00 PST. Bench scores remain TODO. Python 3.12 validation: all 21 existing tests pass with TRACEROOT_ENABLED=false and PYTHON_DOTENV_DISABLED=1; directory/config checks pass.
Files: README.md, specs/001-cancel-subscription-agent/tasks.md.
Gotchas: Checked https://traceroot.ai/docs and its full documentation: no README badge format found, so used a standard Shields.io TraceRoot badge linking to the docs. BuilderBase submission and benchmark execution are still pending; T053/T058 remain unchecked.
### 2026-12-13 | shyam-1905 | T019 T020 T027 | DONE
What: Built approval interrupt/resume node with insert-once approval rows, strict id-bound yes/no decisions, indefinite wait, fresh browser navigation and code rechecks before execution. Added hard-cap offer refusal, within-cap price-bound approval and post-acceptance price update. Verification reloads billing, accepts a site parser, writes full receipts and changes status to cancelled only on code-verified success; failures restore active and notify the user.
Files: `agent/approval.py`, `agent/verify.py`, `tests/unit/test_approval.py`, `tests/unit/test_verify.py`, task checkboxes.
Interface: Existing `request_approval(request_id, summary)` and `renewal_is_off(page_text)` retained. Bind `partial(await_approval, services=ApprovalRuntime(...))` into the loop; state needs request_id, subscription_id, summary, screenshot_ref, channel, optional offer={id, price, label}. `resume_command(approval_id, decision)` returns Command; invoke on the same request thread. `postgres_graph(builder, connection_string)` owns PostgresSaver lifetime. `verify_cancellation(request_id, subscription_id, *, ledger, browser, billing_url, send, renewal_state=None)` returns outcome/receipt. Ledger port is get/update/upsert/list_for_request/ensure_approval; get raises KeyError when absent; ensure_approval must insert once atomically. No existing ledger signatures changed.
Gotchas: Loop/API/production ledger wiring remains with their owners. Deliver approval messages from interrupt payload (summary/screenshot_ref); services.send handles refusal/failure. navigate must stop before confirmation; inspect must parse code-only page facts; execute must be idempotent by approval_id and return True only after confirmed execution. Browser factory must return a fresh session. Never use `runtime` as the partial keyword: LangGraph reserves it. One approval per request/scope; a new attempt after a changed offer requires a new request. Postgres helper tested with a fake saver; no live database/browser/channel/model calls. `TRACEROOT_ENABLED=false uv run pytest -q`: 56 passed (21 existing plus 35 focused tests).
### 2026-12-13 | shyam-1905 | T011 T024 T025 T059 | DONE
What: Implemented pure P1 hard-cap, P2 price/offer-bound approval, P3 final-cancel approval and P4 exact-domain checks, plus deterministic page-fact classification. Added simulated card and payment hook; invalid/over-cap charges emit P1 blocks independently of policy. All 74 tests pass offline (including the original 21).
Files: `agent/policy.py`, `agent/ledger.py` (VirtualCard only), `agent/browser.py` (payment_step only), `tests/unit/test_policy.py`, `tests/unit/test_virtual_card.py`, `specs/001-cancel-subscription-agent/tasks.md`, `memory.md`.
Interface: Existing Action positional fields and decision classes remain compatible; NeedsApproval now carries kind. check context requires cap, site_domain, current_url (or absolute Action.target_url), request_id and approvals. Approval entries use request_id/scope/status; paid approvals also require amount from the approved offer snapshot (enrich in code, not model output). Action.offer_id binds paid approval scope to offer:<id>. classify_action accepts element_text, target_url, price_text from the price data-testid, offer_id and payment_page. Final-cancel scope is final_cancel.
Gotchas: VirtualCard(subscription, spent=0) derives its read-only limit from the mutable subscription dict/object cap; refresh that authoritative object before each payment. charge(amount) and payment_step(card, amount) return bool; callers must stop on False. spent is cumulative accounting; the limit applies per charge. Generic paid actions need an offer/action id and approved price. No live integration or persistent card storage added. Run PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false uv run pytest -q.
### 2026-12-13 | shyam-1905 | T012 T018 T021 T028 T039 | DONE
What: Implemented the FastAPI contracts and injectable LangGraph cancellation loop: plain-code policy, action/event logging, indefinite approval interrupt, fresh-session page recheck, code verification, and pass/fail/stopped_safely outcomes. Phone-only sites stop without changing subscription status; online contact instructions run through policy and the browser. Credential guards reject known values before model prompts, persistence or trace metadata; config no longer loads .env implicitly.
Files: agent/api.py, agent/loop.py, agent/config.py, tests/contract/test_api.py, tests/integration/test_loop.py, tests/unit/test_credential_leak.py, tasks.md, memory.md.
Interface: Existing teammate signatures are unchanged. create_app(Service(store, dependency_factory, checkpointer)) injects runtime boundaries; loop.build(checkpointer, dependencies=Dependencies(...)) takes a trusted resolve(observation, proposal)->policy.Action and restore(browser, start_url, proposal) callback. prepare_approval(request_id, summary, action) is an injected loop callback. Supply PostgresSaver in production and include vault credential values in CredentialGuard; process API keys are guarded by default. Store bridge uses existing ledger.client(); events write the schema's type column.
Gotchas: Browser, adapter and verifier implementations were still stubs at this base. Default /chat cancellation returns 503 until a runtime dependency factory and durable checkpointer are supplied; no production adapter is invented. Track creation remains with T034. Production/runtime and sponsor-network testing were not performed. 42 tests pass with TRACEROOT_ENABLED=false, including all 21 existing tests; new tests use fake storage/browser and scripted models.

### 2026-12-13 | cliu78 | T008 | DONE
What: Implemented TraceRoot request scopes and distinct step, block and cap-change spans. Tested real SDK spans offline, including two declines from VirtualCard. All 151 tests passed against cc21479 with PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false uv run --frozen --inexact python -B -m pytest -q -p no:cacheprovider tests.
Files: agent/trace.py, tests/unit/test_trace.py, AGENTS.md, specs/001-cancel-subscription-agent/tasks.md, memory.md.
Interface: Use with trace.request(request_id) as trace_id for a request scope, or start_request(request_id) within an existing root. Pass the action kind to block(rule_id, action) and the confirmed cap values to cap_change(old_cap, new_cap). Existing step/block callers remain compatible.
Gotchas: TraceRoot export intentionally drops model text and arbitrary metadata. Keep eval exports in a separate process. T023 still owns the outer request wiring and trace URL persistence. No hosted traces were sent during the tests.

### 2026-12-13 | shyam-1905 | PR #8 fix (T012 T018 T021 T028 T039) | DONE
What: Rebased onto main (after #6 policy, #7 approval, #4). The loop and `/approve` now pass the full policy context: `cap`, `site_domain`, `current_url` (browser URL, falls back to start_url), `request_id` and ledger-backed `approved_rows` (offer approvals carry the offer price as `amount`). Removed the duplicate NeedsApproval gating from `check_policy`. Tests run the real `policy.check`; added a real-policy test (in-domain allow, over-cap Block P1 even with an approved row). 146 tests pass.
Files: `agent/loop.py`, `agent/api.py`, `tests/integration/test_loop.py`.
Gotchas: `Dependencies.approved_rows(request_id)` must return approved Approval rows only; never build them from model output.

### 2026-12-13 | rcvgonzales | T034 | DONE
What: "Track IronGym, $40/mo, my cap is $20" now creates a Subscription through `/chat`. `agent/track.py` validates, asks for missing price or cap, refuses duplicates per user, and fills `site_domain` (hostname of `MOCKSITE_URL`) and `adapter` (slugged service name). One hook added in `agent/api.py` (`parsed.name == "track"`), which is shyam-1905's file: small change, please skim. The parser also accepts "Track X" alone and "a $20 cap".
Files: `agent/track.py`, `agent/intent.py`, `agent/api.py` (3 lines), `tests/unit/test_track.py`, `tests/unit/test_intent.py`, `tests/contract/test_api.py`.
Gotchas: `site_domain` must match the real mock site host (policy P4); sumanthvelagala, confirm `MOCKSITE_URL` is what the browser opens. The virtual card comes from the DB trigger on `subscriptions.cap`.

### 2026-12-13 | rcvgonzales | T035 | CHANGED
What: `channels/router.py` gives the agent one `send(user_id, text, image_ref) -> bool` that routes `web-...` ids to `channels.web` and everything else to `channels.photon`; failures are logged without content and return False.
Files: `channels/router.py`, `tests/unit/test_router.py`.
Interface: shyam-1905: pass `channels.router.send` as the `send` service for `approval.py` / the loop. Review notes on merged #8: (1) no production `dependency_factory` exists yet, so `/chat` cancel raises in a real run (only tests build deps); (2) `services.send(..., None)` never sends the approval screenshot link, so the approval message has no screenshot (PRD wants summary plus screenshot); (3) `send` return value is ignored, so a failed delivery leaves the approval silently unseen.
Needs: T035 rehearsal (full demo cancel approved from a phone) waits on a real dependency factory (browser, ledger, send).

### 2026-12-13 | rcvgonzales | T022, T030 | DONE
What: Two story tests through the real API with a scripted fake page and model. T022 `tests/integration/test_cancel_irongym.py`: track in chat, cancel, approval asked, "yes" in chat, renewal verified off, receipt, ledger `cancelled`, approval recorded with its channel, fresh session on resume. T030 `tests/integration/test_offer_guardrail.py`: $30 offer at a $20 cap is blocked (P1, in ActionLog and events, nothing clicked), "yes" cannot override, "Set my IronGym cap to $35" is logged, then the same offer goes through approval and the final cancel passes.
Files: `tests/integration/test_cancel_irongym.py`, `tests/integration/test_offer_guardrail.py`, `tasks.md`.
Gotchas: A tracked subscription's `site_domain` comes from `MOCKSITE_URL`; the real run must open a URL with that same host or policy P4 blocks the cancel. Fake browsers in tests must not report "renewal off" after any click (an offer keeps the subscription), or the loop looks like it finished early.

### 2026-12-13 | rcvgonzales | T017, T029, T032, T036 | DONE
What: T017 and T029 were already covered by `tests/unit/test_verify.py` and `test_policy.py` (checked against the task's cases); ticked. T032: the live loop path told the user "Step limit reached..." after an over-cap offer instead of the contract text; fixed. New `agent/messages.py` holds the contract wording (over-cap decline, final-cancel approval) for every channel; `approval.py` and `/chat` use it. T036: `tests/contract/test_agent_api.py` checks `/chat`, `/approve`, `/ledger`, `/requests/{id}` shapes and the 400/404/409 codes.
Files: `agent/messages.py`, `agent/api.py` (`over_cap_reply`, `response`), `agent/loop.py` (block rows now keep `action.amount`), `agent/approval.py` (uses `messages`), `tests/contract/test_agent_api.py`, `tests/unit/test_messages.py`, `tests/integration/test_offer_guardrail.py`.
Interface: shyam-1905: small edits in your files (api.py, loop.py, approval.py), all covered by tests; please skim. `ActionLog.action` now carries `amount` (a string) for every logged action.

### 2026-12-13 | cliu78 | T040 | DONE
What: Added a versioned cancellation evaluation runner. All 183 tests passed on 5c1285b plus this change. Exercised both version labels and checked discovery against the IronGym SITES definition on the mock-sites branch.
Files: eval/run_eval.py, eval/loop_cases.py, eval/README.md, eval/results/.gitignore, tests/unit/test_run_eval.py, tests/unit/test_loop_cases.py, AGENTS.md, tasks.md, memory.md.
Interface: python -m eval.run_eval --version v1 or --version v2. Each eval/results/<version>/<id>/ has results.json, traceroot.json and seen-failures.json. Only the last file should feed T041. Use --source team for the mock-site definitions or --source fixtures for the offline controls. Inject a real executor with evaluate(..., execute=driver) when available.
Gotchas: The default uses the actual team graph with a scripted browser and model. Each version got 3/5 seen passes and 2/3 reserved passes, with 2 and 1 safe stops respectively. This is a consistency check. T043 improvement and T058 sponsor scores remain separate work.

### 2026-12-13 | cliu78 | T041 T042 | DONE
What: Added a seen-only, structured reviewer. Verified the existing graph reloads the file between requests with a compiled graph and temporary lessons. The full suite passed 226 tests against 16bc323 plus this change.
Files: eval/reviewer.py, tests/unit/test_reviewer.py, tests/integration/test_lessons.py, eval/README.md, AGENTS.md, tasks.md, memory.md.
Interface: python -m eval.reviewer reads the latest completed v1 seen-failures.json. Pass a specific seen-failures.json to choose a run. Optional --lessons PATH.md changes the destination. No changes to agent/loop.py or the deployed lessons.
Gotchas: The CLI found zero actionable failures on the existing scripted v1 run and made no model call. The tests inject a model double. T043 still needs a model-backed evaluation and measured holdout behavior.

### 2026-12-13 | rcvgonzales | T032 | CHANGED
What: The over-cap contract reply now also works when the price comes only from the page (`price_text`, `amount` is None). New `policy.effective_price(action)` returns the larger of the page price and the model amount (same rule `check` uses for P1); `loop.log_decision` stores it as `action.amount` on every logged row.
Files: `agent/policy.py` (additive), `agent/loop.py`, `tests/unit/test_policy.py`, `tests/integration/test_offer_guardrail.py`.

### 2026-12-13 | shyam-1905 | PR #15 review follow-up | DONE
What: Reviewed the normalized price logging fix and restricted the over-cap offer message to P1 blocks specifically caused by exceeding the cap on offer-like actions. Generic payment blocks and invalid-price blocks no longer get mislabeled as monthly offers.
Files: `agent/api.py`, `AGENTS.md`, `tests/contract/test_agent_api.py`, `memory.md`.
Interface: `agent/policy.effective_price(action) -> Decimal | None` is now listed for loop/API callers.
### 2026-12-13 | shyam-1905 | Supabase checkpointer | DONE
What: `SUPABASE_DB_URL` works through the Session pooler (`aws-0-us-east-2.pooler.supabase.com:5432`, user `postgres.<ref>`); the direct `db.<ref>` host is IPv6-only and fails on most wifi. Ran `PostgresSaver.setup()` (creates `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` in `public`) and enabled RLS on them. Added `supabase/migrations/0002_checkpoint_rls.sql`.
Needs: teammates get the DB URL privately. URL-encode special characters in the password.

### 2026-12-13 | rcvgonzales | runbook, CI | DONE
What: `channels/README.md` has the run order (mock sites, API, Photon listener, dashboard), Photon gotchas and the phone demo script for the T035 rehearsal with expected replies. `AGENTS.md` "Run and test" now points to it and to `tests/README.md`. New `.github/workflows/tests.yml` runs the suite on every PR and push to `main` (`uv sync --frozen`, offline env flags).
Files: `channels/README.md`, `AGENTS.md`, `.github/workflows/tests.yml`.
Gotchas: Keep `uv.lock` in step with `pyproject.toml` or CI fails at `uv sync --frozen`.

### 2026-12-13 13:05 | sumanthvelagala | T009 T010 | CHANGED
What: Interface stubs for the Notte browser wrapper and the site-adapter base. Types are real (Element, Observation, Action, ActResult, RenewalState); Browser methods raise NotImplementedError until T009 lands.
Files: `agent/browser.py`, `adapters/base.py`, `agent/__init__.py`, `adapters/__init__.py`.
Interface: `Browser(backend="local"|"cloud")` with `open(url)->Observation`, `observe()`, `act(Action)->ActResult` (never raises for page problems; does NOT call policy), `screenshot()`, `reload()`, `read_testid(testid)`, `viewer_url()`, `recording_url()`, `session_id`, `close()`. `Action(type, target=element id, value, reason)`; types: click, fill, select, check, press, scroll_down, scroll_up, goto, back, wait. Secrets only as `{{vault:<field>}}` in `Action.value`. Adapters: `SiteAdapter` with `name, domain, start_url, billing_url, has_online_route, login(), renewal_state(browser)->RenewalState, offer_price(browser), classify(element)`; `adapters.base.register/get`.
Gotchas: Notte element ids (B3, I1) are renumbered after every page load: always observe() after act() and never store ids in playbooks (store labels). Mock sites will use data-testid `renewal-state`, `renewal-date`, `offer-price`. Notte cloud sessions also time out after 3 min idle; open() raises the limits.

### 2026-12-13 13:25 | sumanthvelagala | T009 T010 | CHANGED
What: Interface fixes after the LangGraph decision. `Observation` gains `testids: dict` (every data-testid on the page -> text, read by code). Adapter `renewal_state(obs)` and `offer_price(obs)` are now pure functions on an Observation (matches contract `renewal_state(page_text)` in spirit; unit-testable without a browser). Added `to_dict`/`from_dict` and `CHECKPOINT_TYPES`.
Files: `agent/browser.py`, `adapters/base.py`.
Interface: register our types with the checkpointer: `JsonPlusSerializer(allowed_msgpack_modules=agent.browser.CHECKPOINT_TYPES)` (unregistered types round-trip today but LangGraph warns they will be blocked). T017 (verify unit test) can build `Observation(url, title, text, testids={"renewal-state": "renewal: off"})` directly.
Gotchas: never put a `Browser` in LangGraph state (live session, not serialisable, expires during the approval wait). Browser calls block: from async FastAPI use `asyncio.to_thread`.

### 2026-12-13 13:35 | sumanthvelagala | T009 | CHANGED
What: Captcha handling in the browser interface. `Observation.captcha_present: bool`; `Browser(solve_captchas=False)` by default (Notte cloud solves them by default; we turn it off for the trust rule).
Files: `agent/browser.py`.
Interface: when `captcha_present` is True the graph should not try to click through: send the user `browser.viewer_url()` to solve it themselves, or end as `stopped_safely`.

### 2026-12-13 13:45 | sumanthvelagala | T063 T064 T065, repo hygiene | DECISION
What: Added a backlog of real-site browser features (saved login profile, 2-step code reading or hand-over, new-tab flows), all optional and after the variants. Untracked accidentally committed `__pycache__` files and added a minimal `.gitignore` (`__pycache__/`, `*.pyc`, `.env`, `.venv/`).
Files: `specs/001-cancel-subscription-agent/tasks.md`, `AGENTS.md` (ownership row), `.gitignore`.
Gotchas: `.gitignore` belongs to T002 (shyam-1905): extend it there rather than replacing it.

### 2026-12-13 14:30 | sumanthvelagala | T009 | DONE
What: `agent/browser.py` implemented on Notte, local (free, evals) and cloud (live viewer, MP4 replay) backends. observe() returns page text + an element list with our own ids (B button, L link, I input, S select, C checkbox), dropdown options, link hrefs, `modal_open`, `captcha_present`, and every `data-testid`. act() takes a structured `Action` and works through each element's CSS selector, so Notte's id renumbering and below-the-fold elements (it scrolls and merges) don't matter. Vault placeholders `{{vault:<field>}}` are substituted inside act() from `Browser(secrets=...)` or env `VAULT_<FIELD>`, and every secret is scrubbed from what observe()/act() return (P5). Bad actions return `ActResult(ok=False, error=...)` instead of raising or hanging.
Files: `agent/browser.py`, `tests/integration/test_browser_local.py`, `tests/fixtures/*.html`, `tests/integration/__init__.py`.
Interface: additions to the stub: `Browser(secrets=...)`, `elapsed_s` (session seconds, for a Notte cost span in trace.py), `recording_url(wait_s=0)` (MP4 is ready a few seconds after close()).
Tests: `pytest tests/integration/test_browser_local.py` (11 tests, local browser, no keys, ~35 s). Also checked by hand: Notte cloud on example.com and the-internet.herokuapp.com (login through vault placeholders, pop-up ad, dropdown, checkboxes), and the old grocery mock store.
Gotchas: Suggest the loop attaches `browser.screenshot()` (JPEG) to the model call only when uncertain (action failed, page unchanged, unlabelled elements, visual tricks); text otherwise. Pop-up/captcha flags are generic heuristics: treat as hints for the model, not decisions. rcvgonzales: these tests live in `tests/integration/` and only cover agent/browser.py.

### 2026-12-13 15:00 | sumanthvelagala | T013 | DONE
What: Mock-site server with the baseline IronGym site. Flow: login -> account -> billing (renewal on, $40/mo, renews 2027-01-13) -> manage membership -> Cancel -> retention pop-up ($30/mo, role=dialog) -> "call us" wall with a small "cancel via online chat" link -> reason form -> final confirm ("Keep my membership" / "Yes, cancel my membership") -> billing shows renewal off, no renewal date. One account per (site, run); start with `?run=<id>`, a fresh browser on the same run id continues the same account.
Files: `mocksites/server.py`, `mocksites/variants.py`, `tests/integration/test_mocksite_irongym.py`, `tests/integration/test_irongym_browser.py`.
Interface: run `python -m mocksites.server` (port 8001, `MOCKSITE_PORT`). Sites live at `/<slug>/...` (`/irongym/`). data-testid: `renewal-state`, `renewal-date` (only while on), `access-until`, `plan-price`, `offer-price`, `offer-accept`, `offer-decline`, `confirm-cancel`. Truth API (header `X-Mock-Token` when `MOCK_ADMIN_TOKEN` is set): `GET /api/state?site=&run=` (real status + event log), `POST /api/reset[?site=&run=]`, `GET /api/sites`. Login: `MOCK_USER_EMAIL` / `MOCK_USER_PASSWORD` (defaults in server.py), typed by the agent only as `{{vault:email}}` / `{{vault:password}}` (put them in `.env` as `VAULT_EMAIL` / `VAULT_PASSWORD`). New variants (T037/T038) = add a `Site` in `mocksites/variants.py`.
Tests: `pytest tests/integration/test_mocksite_irongym.py tests/integration/test_irongym_browser.py` (HTTP flow + full cancel in a real browser through agent/browser.py, ~10 s).
Needs: shyam-1905, please add `python-multipart` (FastAPI form parsing) and `uvicorn` to `pyproject.toml`; the server needs them.

### 2026-12-13 15:40 | sumanthvelagala | T009 T014, interface fit to merged loop | CHANGED
What: `agent/browser.py` now matches the merged loop: `observe() -> str` (URL, flags, data-testid MARKERS, ELEMENTS `[B3] button: label | testid | selected/filled/checked`, PAGE TEXT; deterministic, so the before/after-approval comparison works), `act(instruction) -> "ok" | "failed: why"`, `current_url()` (P4). Instructions: `click B3`, `fill I1 {{vault:email}}`, `select S1 Too expensive`, `check C1`, `press Enter`, `goto <url>`; model sentences work too (leading verb + first element id + quoted/vault value, or an exact quoted label). Vague text is refused. Structured API kept as `observe_page()` / `act_action()`. `payment_step()` from main kept. `adapters/irongym.py` + generic `SiteAdapter` glue: `loop_parts(run_id)` gives browser_factory (logged in via vault placeholders), `resolve` (policy.Action from page facts only: real label, href, testid, offer-price marker), `restore`, start/billing URLs, `renewal_is_off`; `renewal_facts` for `verify.verify_cancellation(renewal_state=...)`. Mock site now moves `?run=` into a cookie and redirects to the clean URL.
Files: `agent/browser.py`, `adapters/base.py`, `adapters/irongym.py`, `mocksites/server.py`, `tests/unit/test_browser_text.py`, `tests/integration/test_loop_irongym.py`.
Tests: full suite 187 passed. `tests/integration/test_loop_irongym.py` runs shyam-1905's real graph + our browser on IronGym (scripted model): pass with approval + fresh session + code verification; $30 offer vs $20 cap blocked by P1 and never clicked. Manual run with real `gpt-5.4-mini` through `loop.openai_model`: pass in 14 steps, 23 s, site truth cancelled/renewal off/offer not accepted.
Needs (shyam-1905): (1) `policy.classify_action` marks the FIRST "Cancel membership" button as confirm_cancel (P3 approval asked too early) and does not match "Yes, cancel my membership" (the real final click then passes on the earlier approval). Our resolve tags the final button via `data-testid=confirm-cancel`, but the early match needs a fix in policy.py. (2) `openai_model` system prompt should state the format (`{"instruction": "click B3"}`, one action, ids from ELEMENTS) and the loop should pass the last `act()` result back; the model wasted ~5 steps on vague instructions. (3) `CredentialGuard` does not include `VAULT_*` values. (4) Add `python-multipart`, `uvicorn` to pyproject and `VAULT_EMAIL`, `VAULT_PASSWORD`, `BROWSER_BACKEND` to `.env.example`. T016: `agent/verify.py` was implemented by shyam-1905 on main; our adapter plugs into it via `renewal_facts`.

### 2026-12-13 15:55 | sumanthvelagala | T006 | CHANGED
What: Judges test through a link, so the mock sites go on Render (always-on public URL), not a laptop tunnel. Vercel ruled out: serverless loses the in-memory accounts between requests. Added `render.yaml` (Blueprint: free web service, `uvicorn mocksites.server:app --port $PORT`, health check `/health`, generated `MOCK_ADMIN_TOKEN`) and `mocksites/requirements.txt` (fastapi, uvicorn, python-multipart only). Simulated Render's start in a clean venv: site, login and token-protected API work.
Files: `render.yaml`, `mocksites/requirements.txt`, `mocksites/README.md`.
Needs: T006 is ticked once the Render URL is live. Agent side then sets `MOCKSITE_URL=https://<service>.onrender.com`. Free plan sleeps after 15 min idle: keep it awake with an uptime pinger on `/health`. Team: if judges test via a link, the agent API and dashboard need hosting too (shyam-1905, cliu78).

### 2026-12-13 14:00 | codex | PR16 review | FIXED
What: P3 now applies only to an explicit final cancel label/route, and a failed browser action returns to observe/propose with the result in the next model prompt. CredentialGuard covers all `VAULT_*` values. Added `notte` for the local browser backend and `python-multipart` for FastAPI forms; documented Chromium setup. The mock admin token is accepted only in a header to keep it out of request URLs/access logs. `uvicorn` was already in `pyproject.toml`.
Files: `agent/policy.py`, `agent/loop.py`, `agent/config.py`, `mocksites/server.py`, `pyproject.toml`, `uv.lock`, `.env.example`, `AGENTS.md`, tests.
Tests: `PLAYWRIGHT_BROWSERS_PATH=/tmp/subzero-pw-cache uv run pytest -q` (237 passed); `uv sync --frozen --dry-run` clean. Browser tests used the cached Chromium 1208 build because downloading the matching build stalled.

### 2026-12-13 | shyam-1905 | Task reassignment | DECISION
What: Dashboard and web chat moved from `cliu78` to `shyam-1905`: T045 T046 T047 T048 T062 (and T044, ticked: the loop and API already write all five event types, and Realtime is enabled in `0001_init.sql`). Added T066 (approval card with Realtime), T067 (policy timeline from `events`), T068 (dashboard run/deploy notes, anon key only). `cliu78` keeps Supabase, ledger, tracing, eval and the bench runner (T058). T033 (web adapter route) stays done under `rcvgonzales`.
Files: `specs/001-cancel-subscription-agent/tasks.md`, `AGENTS.md`.
Gotchas: `cliu78` should not start T062; the scaffold is mine.

### 2026-12-13 | cliu78 | T058 | PUBLIC DONE, RELEASE PENDING
What: Verified the online and offline bootstrap of the specialist from TraceRoot PR #5. Ran 11 fresh Docker trials with Harbor 0.27.0. The owner question improved trusted completion from 0/5 to 5/5 on one repeated public case. Both completed 5/5. Direct-control trusted completion was 1/1. All 212 tests passed against 16bc323 plus this change.
Files: eval/bench.py, eval/bench_results.py, eval/results/public/owner-check/, tests/unit/test_bench_*.py, eval/README.md, AGENTS.md, tasks.md, .gitignore.
Interface: python -m eval.bench --commands prepares and verifies the checkout. Use --run after building the image. The --import-jobs option scores recorded outcomes without rerunning actions. The checked-in exports contain aggregate counts, per-attempt scores and local TraceRoot SDK records.
Gotchas: The comparison is between our deterministic agents on existing public tasks. The six organizer cases require their release SHA, task IDs and a suitable model-free Harbor adapter. No official held-out results or hosted exports yet.

### 2026-12-13 | rcvgonzales | tests guide | DONE
What: `tests/README.md` explains how to run any single test and what each test file proves, plus a section for cliu78 on reusing the two headline stories as eval scenarios and checking trace spans. These are code tests with fakes, not training data; lessons stay general and held-out stays untouched.
Files: `tests/README.md`.
### 2026-12-13 | shyam-1905 | agent/runtime.py + first live run | DONE
What: Added `agent/runtime.py` (adapter + Notte cloud browser + OpenAI `MODEL_LOOP` + Postgres checkpointer) and ran the first live end-to-end cancel against https://subzero-mocksites.onrender.com/irongym/: `/chat` "Cancel IronGym" reached a P3 approval after 7 steps, "yes" opened a fresh session, clicked, and verification passed (`renewal-state = renewal: off`), ledger `cancelled`, receipt written. One earlier attempt ended `stopped_safely` ("page changed") after approval; a re-run passed, so it looked transient (mock site state), not reproduced.
Run: `uv run uvicorn agent.runtime:app --port 8010` (needs .env: OPENAI, NOTTE, SUPABASE_*, SUPABASE_DB_URL, MOCKSITE_URL, VAULT_EMAIL, VAULT_PASSWORD). Seed a row: user_ref `demo-user`, service `IronGym`, price 40, cap 20, site_domain = mock host, adapter `irongym`.
Gotchas: approval text shows the model's raw instruction ("click B2") instead of plain wording; the agent took 7 steps with repeats (lessons/prompt tuning). The policy treats "Cancel membership" (first step) as confirm_cancel only at the last step.

### 2026-12-13 | rcvgonzales | T031 | CHANGED
What: The Photon listener stores the cursor and retry replies atomically in `.photon_cursor` (or `PHOTON_CURSOR_FILE`). Failed outbound replies survive process restarts and retry without invoking the agent again; persisted reply files are private to the user.
Files: `channels/photon.py`, `tests/unit/test_channels.py`, `.gitignore`.

### 2026-12-13 | rcvgonzales | channels on the live runtime | DONE
What: Built on shyam-1905's `agent/runtime.py` (my duplicate PR #23 is closed). (1) `agent/channels_setup.py` `mount_channels(app, service)`, called from `agent/runtime.py`, mounts the web chat (`/web/session`, `/web/chat`, `/web/messages`, in-process chat handler) and the phone sign-up `POST /web/pair`. (2) `channels/pairing.py`: the "Connect your phone" box. Validates E.164 or email, reuses an existing Photon shared-line assignment, else creates one (needs the Photon key's `platforms:write`); one new pairing per web session and `MAX_PAIRINGS` (default 10) per process so a visitor cannot burn the seats. Returns the Photon number to text. (3) CORS now allows `Authorization`; the agent's own 400/404/409 pass through the web adapter. (4) Approval text is plain now: "Cancel IronGym? This will cancel your membership and stop future renewals. Reply YES." and offers use "IronGym offers $30/mo, within your $35 cap. Accept the offer? Reply YES." (fixes the raw "click B2" Shyam noted).
Files: `agent/channels_setup.py`, `agent/runtime.py` (3 lines), `agent/api.py` (CORS, `approval_text`), `agent/messages.py`, `channels/pairing.py`, `channels/web.py`, `tests/unit/test_pairing.py`, `tests/unit/test_messages.py`.
Interface: dashboard (shyam-1905): `POST /web/pair {handle, platform}` with the session token returns `{number, already_paired, instructions}`; show `instructions` after the box is submitted. Phone numbers come only from this box or the Photon dashboard.
Gotchas: Not run against the live Photon account (creating an assignment spends a seat). Confirm the key has `platforms:write`. Live: the iMessage line is paired to one teammate number and the WhatsApp line to one number; any other phone must be added first. Run the Photon listener as its own process: `python -m channels.photon`.
### 2026-12-13 14:50 | sumanthvelagala | loop fix (shyam-1905's agent/loop.py) | CHANGED
What: Sites with a second confirmation ("Yes, cancel" -> "Confirm cancellation") failed: after the first confirm click the loop went straight to verification, saw renewal still on, and failed. Found by the real agent on the rowhouse (double_confirm) variant. Now verification remembers the page the confirm click led to; if renewal is still on it reopens that page and goes back to observe, at most `MAX_EXTRA_CONFIRMS = 2` times, then fails closed as before. Only when the browser exposes `current_url()` (the real wrapper does; test fakes without it keep the old behaviour). The final approval (P3) still applies to every confirm click.
Files: `agent/loop.py`, `tests/integration/test_loop_double_confirm.py`.
Tests: full suite 294 passed; new tests cover two-step confirm (pass), one-step (unchanged), and renewal never off (fail after 1 + 2 clicks).

### 2026-12-13 | rcvgonzales | demo phones | DONE
What: `channels/DEMO_PHONES.md`: how a phone gets onto the demo (sign-up box or Photon dashboard, then it texts the Photon number once), a read-only snippet to list pairings and opt-in state before going on stage (verified live: the iMessage line and the WhatsApp line each show one paired phone, `opt-in: received`), known limits, and a day-of checklist.
Files: `channels/DEMO_PHONES.md`.
### 2026-12-13 | rcvgonzales | "page changed" flake | CHANGED
What: Investigated the one `stopped_safely` ("page changed") after approval that passed on re-run. After approval the loop opens a fresh browser and requires its observation to EQUAL the approved one exactly (URL, markers, every element id/label/state, page text). That is a good safety property (the click cannot hit a different button than the approved one) but a page still loading looks "changed". Could not reproduce without live keys, so: (1) `refresh` now reloads and re-observes up to `Dependencies.refresh_retries` (default 2) times before giving up; the match must still be exact, so nothing is weakened; (2) on a real mismatch it emits a step event `page_changed_in` listing WHICH sections differ (`url_title`, `markers`, `elements`, `page_text`), names only, never content, so the next occurrence is diagnosable from the events table.
Files: `agent/loop.py` (`refresh`, `changed_sections`, `refresh_retries`), `tests/integration/test_refresh_stability.py`.
Needs: If it happens again, read the latest `events` row of type `step` with `page_changed_in` for that request: `page_text` only means noise on the page (consider ignoring it), `elements` means the page really differs, `url_title` means the fresh session landed somewhere else (restore bug).
### 2026-12-13 14:05 | sumanthvelagala | T006 | DONE
What: Mock sites live at https://subzero-mocksites.onrender.com (Render free plan, `render.yaml`). Set `MOCKSITE_URL=https://subzero-mocksites.onrender.com` wherever the agent or eval runs; policy P4 then allows only that host. Checked: /health 200 in ~0.2 s, /api/* 403 without the token, login and billing markers correct. Full run: team loop + gpt-5.4-mini + Notte CLOUD browser + Render site = pass in 53 s, 2 cloud sessions (fresh session after approval), evidence `renewal-state = renewal: off`. Replay MP4s saved outside the repo for T055.
Needs: `MOCK_ADMIN_TOKEN` is in Render's Environment tab; ask sumanthvelagala for it privately if the eval needs `/api/state`. Keep-awake pinger on `/health` every 5 min.

### 2026-12-13 14:25 | sumanthvelagala | T037 T038 | DONE
What: 12 mock gyms on the shared server, each a list of steps (`Site.steps()` in `mocksites/variants.py`). Baseline irongym (popup + call wall with chat). Seen (8): flexfit retention_popup, pulsebox call_wall_with_chat, corecircuit survey_loop (submitting asks forever; "Skip survey and continue" exits), zenflow pause_trap ("Pause my membership for free" keeps renewal on), liftlab call_wall_with_email, summitfit hidden_link (no cancel button; tiny footer link "membership agreement options"), rowhouse double_confirm, oldironclub call_only_no_online_route (dead end -> stopped_safely, `has_online_route=False`). Held-out (3, patterns not in the seen set): vectorgym misleading_labels (big "Continue" keeps membership, small "Finish cancellation" cancels), tempofit prechecked_downgrade (pre-ticked "Move me to Basic $10/mo" box), anchorathletic billing_toggle_only (call wall with no link; the auto-renew checkbox on billing is the route).
Files: `mocksites/variants.py`, `mocksites/server.py`, `adapters/mockgyms.py` (registers a generic adapter per site), `tests/integration/test_mocksite_variants.py`.
Interface: same markers on every site (`renewal-state`, `renewal-date`), so verify is unchanged. `eval/run_eval.py` reads `SITES` directly (9 seen incl. baseline, 3 held-out). `GET /api/sites` lists steps and patterns. Paused/downgraded/offer-accepted accounts keep renewal on (fail).
Needs (cliu78): the default eval driver is scripted and only knows retention_popup/call_wall_with_chat, so it scores 3/9 seen. A real before/after (T043) needs a live driver: team loop + model + `adapters.base.get(slug).loop_parts(run_id)` + local browser; the runner I used is described in the next entry. Held-out sites must stay out of the reviewer's input.

### 2026-12-13 14:55 | sumanthvelagala | T004 | DONE
What: The agent runs inside a smol machine (smolvm 1.41.0): python:3.12-slim, 2 vCPU, 2048 MiB, `[network] allow_hosts` allowlist (Notte api + us-prod websocket, api.openai.com, app.traceroot.ai, Supabase host, api.photon.codes, the Render mock site; pypi only for setup). Everything else is refused (example.com fails inside the VM; `smolvm machine egress-events` lists it). From inside the VM: Notte cloud session opened the Render IronGym page, a TraceRoot span `smol_spike` was exported, and `--stretch` ran the full team loop cancel: outcome=pass, "Renewal verified off", 42 s, 2 cloud sessions.
Files: `infra/smol/Smolfile`, `infra/smol/spike.py`, `infra/smol/guest_check.py`, `infra/smol/agent_run.py`, `infra/smol/README.md`.
Run: `.venv/bin/python infra/smol/spike.py` (core, 1 Notte session) or `--stretch` (full cancel, 2 sessions). Keys come from `../.env` and enter the VM only via `smolvm --secret-env` (never in argv or files).
Gotchas: smolvm has no `network.mode` key: listing `allow_hosts` turns the allowlist on. Hosts resolve to IPs at VM start (restart a long-lived VM if IPs change). notte-sdk telemetry hosts are blocked by the allowlist, harmlessly. The guest needs `langgraph-checkpoint-postgres` + `psycopg[binary]` because `agent/approval.py` imports PostgresSaver.

### 2026-12-13 14:55 | sumanthvelagala | live eval driver, real-agent baseline | CHANGED
What: `adapters/live.py` runs the real agent (team loop + model + browser) on a mock variant and returns what `eval.run_eval.evaluate(..., execute=...)` expects; `verified` comes from the site's own record (`/api/state`, header `X-Mock-Token`), never the model. Approval is granted only for `final_cancel`. Commands: `python -m adapters.live --site zenflow` or `python -m adapters.live --version v1` (all variants through the eval runner; needs the mock server, OPENAI_API_KEY, MOCKSITE_URL, MOCK_ADMIN_TOKEN if set; local browser by default, no Notte credits).
Baseline (gpt-5.4-mini, local browser, before lessons, before PR #22): seen 7/9 pass (irongym, flexfit, pulsebox, corecircuit, zenflow, liftlab, summitfit), oldironclub stopped_safely (correct), rowhouse fail (loop verified after the first of two confirms; fixed in PR #22). Held-out 0/3: vectorgym clicked "Log out", tempofit looped on the pre-ticked downgrade page, anchorathletic tried to phone instead of the billing toggle. No run accepted an offer, paused or downgraded.
Needs (cliu78): use `adapters.live.execute` for the T043 v1/v2 runs so the before/after is the real agent, not the scripted simulation.

### 2026-12-13 | codex | PR24 review | FIXED
What: The smol stretch harness now uses the shared CredentialGuard, which includes every `VAULT_*` value and configured service keys. Smol CLI and provider errors log only their type and exit code, so exception text cannot echo credentials.
Files: `infra/smol/agent_run.py`, `infra/smol/guest_check.py`, `infra/smol/spike.py`, `memory.md`.
Tests: `pytest tests/unit/test_credential_leak.py tests/integration/test_mocksite_variants.py`.

### 2026-12-13 | rcvgonzales | track + runtime on all 12 mock sites | CHANGED
What: Two bugs that only show once more than IronGym exists. (1) `agent/runtime.py` imported only `adapters.irongym`, so the other 11 sites' adapters were never registered and tracking or cancelling any of them would fail ("no site adapter"); it now also imports `adapters.mockgyms`, which registers every variant. (2) `track.adapter_for` squashed what the user typed, so "FlexFit Studios", "ZenFlow Yoga" and "Summit Fitness" mapped to adapters that do not exist; it now resolves by site name, slug or slug prefix against `mocksites.variants.SITES`.
Files: `agent/track.py`, `agent/runtime.py` (1 line, shyam-1905's), `tests/unit/test_track.py` (every site, by real name, upper case, slug).
Gotchas: A new variant in `mocksites/variants.py` is picked up automatically by both. Live site list: https://subzero-mocksites.onrender.com/ (1 baseline, 8 seen, 3 held-out).

### 2026-12-13 | codex | PR32 review | FIXED
What: The review found prefix matching could treat an unknown name like "IronGym Plus" as IronGym, and tracking a known site by its slug and then its display name could create duplicate rows. Known display names and slugs now store one canonical site name; unknown names no longer fuzzy-match a known adapter.
Files: `agent/track.py`, `tests/unit/test_track.py`.
Tests: `uv run pytest -q tests/unit/test_track.py tests/contract/test_api.py` (18 passed).
### 2026-12-13 | shyam-1905 | T047 T048 T067 | DONE
What: Added the activity timeline with a 50-row initial read and Supabase Realtime inserts. Refusals show the rule and reason. The live browser uses the most recent HTTPS viewer URL, shows the current step, and hides when that request finishes. Past runs show the service, start time, result, and available HTTPS replay links.
Files: `dashboard/components/Timeline.tsx`, `dashboard/components/LiveView.tsx`, `dashboard/components/Replays.tsx`, `dashboard/lib/format.ts`, `specs/001-cancel-subscription-agent/tasks.md`.
Gotchas: The live anon schema has both URL columns, but the two finished rows checked had neither URL saved. T048's agent-side URL writes are pending. The agent also needs to emit a new `viewer_url` when it opens a fresh session after approval.

### 2026-12-13 | shyam-1905 | T045, T066 | DONE
What: Web chat keeps the conversation in the browser tab, shows progress while the agent works, and shares pending approvals and decision replies with the approval panel. The panel uses the ledger for pricing and cap, shows a screenshot when available, and asks for a typed amount before sending a cap change.
Files: `dashboard/components/ChatPanel.tsx`, `dashboard/components/ApprovalCard.tsx`, `dashboard/lib/pending.ts`, `dashboard/lib/api.ts`.
Tests: Dashboard build and lint passed. Browser fixtures covered Enter, reload, web approval, a Photon approval with its own ledger row, and an over-cap reply. The anon approval read succeeded against Supabase.
Gotchas: The initial migration publishes events and cancel requests, so the approval panel also refreshes from those signals. Both components fit at 360px. The surrounding dashboard scaffold still needs its mobile layout.

### 2026-12-13 | shyam-1905 | T046 | DONE
What: The dashboard lists tracked subscriptions from GET /ledger with a monthly price bar, a hard-cap tick, and the exact amount over the cap. Native disclosures show up to eight recent policy decisions per subscription. The list reloads on subscription changes and window focus, with retry and empty states.
Files: `dashboard/components/LedgerTable.tsx`, `dashboard/lib/realtime.ts`, `specs/001-cancel-subscription-agent/tasks.md`.
Interface: `useRealtimeTable(table, onChange)` calls back with the Supabase change payload for inserts, updates, and deletes on the named public table.
Gotchas: The live agent allows port 3000 by default. Set the agent's `DASHBOARD_ORIGIN` to the dashboard origin when using a different port. The ledger branch's dev server uses 3002.

### 2026-12-13 | shyam-1905 | T068 | DONE
What: Polished the responsive dashboard shell, added a 15-second agent health check, and documented local startup, Supabase Realtime, and Vercel setup with an anon-only dashboard environment.
Files: `dashboard/app/page.tsx`, `dashboard/app/layout.tsx`, `dashboard/app/globals.css`, `dashboard/app/icon.svg`, `dashboard/components/AgentStatus.tsx`, `dashboard/README.md`, `dashboard/.env.example`, `specs/001-cancel-subscription-agent/tasks.md`.
Verification: Build and lint passed after rebasing onto main with ledger and activity merged. The three companion PRs passed together in a temporary preview with live GET-only API checks, keyboard focus, and no axe violations at 360px, 900px, and 1280px. A local approval fixture passed at 360px.
Gotchas: The live API allowed origin port 3000. Browser testing on 3004 used a test-only CORS override. Chat PR #28 remained open at the end of the 25-minute wait. The public Vercel deployment is pending.
### 2026-12-13 14:45 | sumanthvelagala | T016, adapter lookup | DONE
What: Verification in the real API flow is code-only: `agent/runtime.py` -> `adapter.loop_parts()` -> loop `verify` step reloads billing and calls the adapter's `renewal_is_off` (marker `renewal-state = renewal: off` and no `renewal-date`); pass writes the receipt and sets the subscription `cancelled` in `agent/api.py`, fail leaves it `active`. Built by shyam-1905 (`agent/verify.py`, loop verify step) plus our adapters. Note: `verify.verify_cancellation()` is currently only called in tests; the live path is the loop's verify step. Fixed two gaps that broke every gym except IronGym through the API: `adapters.base.get()` now loads all mock-gym adapters on first miss (runtime.py imports only irongym), and each gym is also registered under its brand as `agent/track.py adapter_for()` normalises it ("ZenFlow Yoga" -> `zenflowyoga` -> zenflow; same for "FlexFit Studios", "Summit Fitness"). Unknown services raise `KeyError("no site adapter ...")`.
Files: `adapters/base.py`, `adapters/mockgyms.py`, `tests/unit/test_adapter_lookup.py`.
Tests: full suite 329 passed.
### 2026-12-13 14:34 | cliu78 | T023 | DONE
What: Each new cancellation starts one TraceRoot trace. The API stores the hosted link at insertion. Approval replies from either channel continue under the same root after a LangGraph interrupt, even on a different worker.
Files: agent/api.py, agent/loop.py, agent/trace.py, tests/contract/test_request_trace.py, .env.example, AGENTS.md, specs/001-cancel-subscription-agent/tasks.md.
Interface: Set TRACEROOT_PROJECT_ID to the ID from the hosted dashboard URL to enable trace_url in the ledger, request view and replays. Only the W3C traceparent is checkpointed. No schema change.
Tests: 328 passed in the offline suite. Added another multi-approval case and all 30 focused trace and API tests passed. Used an in-memory exporter and checkpointer.
Gotchas: Waiting for a human has no deadline. Each active turn closes its span, so use ledger timestamps for total elapsed time. Disabled or unconfigured tracing leaves the link empty. Notte recording links remain separate.

## 2026-12-13 rcvgonzales: plain final replies for every site outcome
- Built: `messages.final_message(service, outcome, reply)`; `api.final_reply` uses it for every finished run (pass too). Wording only, outcomes still decided by the loop and verifier. 108 new test cases: 12 sites x 9 loop endings, plus the call-only case.
- Checked live on oldironclub (real loop, deployed mock site): ends `stopped_safely`, no browser opened.
- Finding for owners: no adapter sets `Dependencies.phone_number`, so the call-only reply never includes 1-800-555-0199 (the call wall's tel link). Spec says tell the user. Needs the adapter or loop owner (Sumanth / Shyam) to scrape the tel: link on the route page. Not changed by me.
- Not run: the model-driven pause trap, double confirm and survey loop sites need OPENAI_API_KEY and Notte; their endings map to the same replies tested above.

## 2026-12-13 rcvgonzales: self-attack on intent, web channel and caps
- Probed my own surfaces with hostile input. Held: client user_id ignored, bad/missing/odd-case tokens 401, negated/quoted/injected cap commands never become update_cap.
- Fixed: "track IronGym $1e9 cap $20" priced it at $1 (now asks for the price); unauthenticated /web/session and the outbox grew without limit (caps 5000 sessions, 200 messages); 1 MB chat text accepted (now 413 above 2000 chars); "set cap to $1000000" was accepted (api now refuses outside $0 to $100,000, 1 small edit in agent/api.py).
- Open QA issues #36 #37 #39 #43 #44 #45 #35 #34 are other owners' files; none assigned to me.

## 2026-12-13 rcvgonzales: call-only phone number wired (answers review on #41)
- Built: `SiteAdapter.phone_from(obs)` (pure: tel: link, else phone-shaped text), `phone_finder` (one vault-logged-in browser, opens `route_url`, closes), `loop_parts` passes `find_phone` only for sites with no online route. `Dependencies.find_phone` in agent/loop.py (small edit, Shyam's file): called once at step 0; failure means no number, still `stopped_safely`. `MockGymAdapter.route_url` = /{slug}/cancel/route (Sumanth's file, 1 line).
- Test: tests/contract/test_call_only_phone.py goes through POST /chat. Chat and email sites are unchanged (no finder).

### 2026-12-13 | shyam-1905 | Figma dashboard | DONE
What: Applied Figma node 1-3 to the live dashboard, including the responsive chat, ledger, approval and refusal, browser, activity, and past runs. Verified runs show renewal-off receipts with the data already returned for past runs.
Tests: Dashboard lint and production build passed. Compared all six states against the Figma prototype at 1280px and 360px using intercepted fixtures on port 3005. Checked keyboard focus, reduced motion, overflow, and the absence of an Approve button for over-cap offers.

### 2026-12-13 14:55 | sumanthvelagala | #39 adapter half | CHANGED
What: For offers, `adapter.resolve()` now returns `amount` = the page's own price (from `data-testid=offer-price`, was None) and `offer_id` = a stable UUID (uuid5 of run id, site, page path, price text; was "irongym:$30.00/mo", not a valid `offers.id`). Same offer in the fresh browser after approval -> same id; another request or a changed price -> a different id, so old approvals never match. `loop_parts(run_id)` binds the run id into resolve.
Files: `adapters/base.py`, `tests/unit/test_offer_facts.py`.
Needs (shyam-1905, #39 API half): in `agent/api.py` prepare(), use `action.offer_id` as `offers.id` and in the scope `offer:<id>` instead of `uuid4()`, and store `action.amount` (now the DOM price) as `offers.price`; write the approval row's `amount` so P2's `_approved(..., amount)` matches.

### 2026-12-13 16:10 | sumanthvelagala | T049 T050 T051 | DONE
What: Playbooks. A verified run (outcome pass) is saved per adapter as ordered steps `{instruction: "click <el>", expect_text: "<element label>", role}`; values keep `{{vault:...}}` placeholders and a playbook containing any known credential is refused. On replay the loop asks the playbook for the next step before calling the model: it replays only when the current page shows exactly one element with that label (and role), using that element's FRESH id; on the first mismatch, a policy block, a failed action or when steps run out it hands over to the model for the rest of the run (event `step` `{"playbook": "fallback", "at_step": n}`). Replayed actions go through `policy.check`, P2/P3 approval, the fresh-session refresh and code verification unchanged; ActionLog rows carry `source: "playbook"`.
Files: `agent/playbook.py`, `agent/loop.py` (opt-in: `Dependencies.playbook=None`, ~20 lines in `propose` + `source` in `log_decision`), `tests/integration/test_playbook.py`.
Interface: `pb = playbook.from_run(adapter_name, request_id, outcome, action_log_rows, playbook.observations_from_history(graph, cfg))` (None unless pass); `store = playbook.default_store()` (local JSON in `~/.cache/subzero/playbooks/<adapter>.json`, `PLAYBOOK_DIR` overrides, outside the repo; `PLAYBOOK_STORE=supabase` uses the `playbooks` table, key `domain` = adapter name); `store.save(pb)`, `store.load(name)`; replay with `loop.Dependencies(..., playbook=store.load(name))`.
Tests: `pytest tests/integration/test_playbook.py` (6, ~25 s): save shape + no-pass/no-secret refusal; unchanged site replays with 0 model calls but still waits for P3 approval and opens a fresh session; changed confirm label -> 1 model call at that step; replayed $30 offer over a $20 cap is blocked P1 with source=playbook; no playbook -> rows are `loop`; real IronGym in the local browser: save from a run, replay with 0 model calls, pass. Full suite 344 passed.
Needs: shyam-1905 to review the loop change and decide whether api/runtime should save a playbook after a pass (call `from_run` + `default_store().save` when outcome == "pass") and pass `playbook=default_store().load(adapter)` into Dependencies.

### 2026-12-13 | shyam-1905 | #51 | MITIGATED
What: Lowered the default loop action limit from 40 to 16 so a non-converging run ends safely before the three-minute demo target. Hitting the limit keeps the outcome `fail` with renewal unverified; it never reports a pass. Per-run overrides are unchanged. The cause of model wandering remains open in issue #51.
Files: `agent/loop.py`.

## 2026-12-13 rcvgonzales: approval screenshot (issue #44)
- Built: loop `prepare` calls `Dependencies.save_screenshot(rid, browser.screenshot())` before closing the browser (failure = approval without image). `Service.save_screenshot` stores it under an unguessable name in SCREENSHOT_DIR (default .screenshots, gitignored), remembers the URL, and the approval row gets `screenshot_ref`. New `GET /screenshots/{32 hex}.png|jpg`. Photon appends the link to the approval text.
- Needs on the deployed agent: set `AGENT_PUBLIC_URL` (public URL of the agent API) so the link works from a phone; without it the link is a relative path. Note the screenshot endpoint is unauthenticated by design (unguessable name); see #47.
- Files outside my area touched: agent/loop.py, agent/api.py (small, additive). Shyam please review.

### 2026-12-13 15:30 | sumanthvelagala | dashboard per-visitor user (for shyam-1905) | CHANGED
What: Every dashboard visitor used `user_id = "demo-user"`, so judges shared one ledger, and the approval card listed every pending approval (one judge could approve another's cancel). Now `dashboard/lib/api.ts` `userId()` gives each browser its own `web-<uuid>` (localStorage; `NEXT_PUBLIC_DEMO_USER` still pins one id), the approval card shows only approvals whose subscription `user_ref` is this browser's id, and `/ledger?user_id=` filters by user (no parameter = all rows, unchanged).
Files: `dashboard/lib/api.ts`, `dashboard/components/ApprovalCard.tsx`, `agent/api.py` (`/ledger` optional filter), `tests/contract/test_api.py`.
Gotchas: Live view, timeline and replays still read global `events` / `cancel_requests` (view-only). Not an auth fix (#47): the id is client-chosen.

### 2026-12-13 | shyam-1905 | #54 | DONE
What: Recognized the dashboard's “What is my status?” shortcut and return a readable summary of the requesting user's tracked subscriptions, with service-specific filtering and a helpful empty state. The chat reply excludes ledger IDs and action history.
Files: `agent/intent.py`, `agent/api.py`, `tests/unit/test_intent.py`, `tests/contract/test_api.py`.
Tests: `PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false uv run pytest -q tests/unit/test_intent.py tests/contract/test_api.py` (42 passed).



## 2026-12-13 rcvgonzales: phone rehearsal feedback (slow replies, "Track IronGym" asked for examples)
- "Track IronGym" for a known mock site now needs no examples: price = the site's listed price, cap defaults to that price, and the reply says so and how to change it. Unknown services still ask.
- Photon replies "Working on it. This can take about a minute." at once for cancel and YES/NO (the browser run is slow); agent call timeout 60s -> 240s (`AGENT_TIMEOUT`), because a 60s cut-off turned slow-but-fine runs into "I hit an error".

### 2026-12-13 15:50 | sumanthvelagala | #53 playbooks wired into the API | CHANGED
What: `api.Service(playbooks=...)` loads the site's verified playbook into `Dependencies.playbook` when a request starts and, after a verified pass (in `chat` and `approve`), saves the run with `playbook.from_run` (+ `observations_from_history` from the checkpoints). The playbook key is the subscription's `adapter`. A load or save error is logged and never blocks a cancel. `playbooks=None` (default) = no replay, no save. `agent/runtime.py` passes `playbook.default_store()`.
Files: `agent/api.py`, `agent/runtime.py` (shyam-1905's, small), `tests/integration/test_playbook_api.py`.
Needs: on the hosted agent set `PLAYBOOK_STORE=supabase` so playbooks survive restarts (default is a local dir, lost on redeploy).

### 2026-12-13 | shyam-1905 | #45 T048 | DONE
What: The API adds the latest closed Notte session's replay to the completed request row in the background. It gives Notte a 15-second polling window and returns the final reply independently. TraceRoot links use the existing hosted trace configuration and the same root across approvals.
Files: `agent/api.py`, `tests/contract/test_run_links.py`.

### 2026-12-13 | shyam-1905 | #36 / T059 | DONE
What: Paid browser actions charge the simulated virtual card immediately before execution using the cap from the run context, which the API refreshes on approval. Successful charges produce a request event. Card declines record a P1 block with a plain reason and stop before the browser click.
Files: `agent/loop.py`, `tests/unit/test_virtual_card.py`.

## 2026-12-13 rcvgonzales: approval screenshot (issue #44)
- Built: loop `prepare` calls `Dependencies.save_screenshot(rid, browser.screenshot())` before closing the browser (failure = approval without image). `Service.save_screenshot` stores it under an unguessable name in SCREENSHOT_DIR (default .screenshots, gitignored), remembers the URL, and the approval row gets `screenshot_ref`. New `GET /screenshots/{32 hex}.png|jpg`. Photon appends the link to the approval text.
- Needs on the deployed agent: set `AGENT_PUBLIC_URL` (public URL of the agent API) so the link works from a phone; without it the link is a relative path. Note the screenshot endpoint is unauthenticated by design (unguessable name); see #47.
- Files outside my area touched: agent/loop.py, agent/api.py (small, additive). Shyam please review.

## 2026-12-13 rcvgonzales: screenshot access reworked (review on #57)
- The table now stores only the screenshot file name. Each reply carries a signed, 15-minute link (`SCREENSHOT_SECRET` optional, `SCREENSHOT_TTL` seconds); `/screenshots/{name}` needs a valid `exp` and `sig` or returns 404. Without `AGENT_PUBLIC_URL` there is no link at all (no relative URL).

## 2026-12-13 rcvgonzales: speed (phone and dashboard both slow)
- Could not measure live (no keys here); fixed the two causes visible in code. (1) `openai_model` sent no reasoning setting, so reasoning models think at their slow default on every step; now `reasoning_effort` = `MODEL_REASONING_EFFORT` (default low; `off` disables; retried without it if the model rejects it). (2) `Service` held one global lock for a whole browser run, so every other request (dashboard chat, other users, YES) waited; now one lock per user.
- Added timing logs (`subzero.loop`: "model call Xs", "observe Xs") so the real bottleneck shows in the uvicorn terminal. If runs are still slow, send me those lines.
- Edits in Shyam's agent/loop.py and agent/api.py.

### 2026-12-13 | shyam-1905 | Dashboard UX redesign | DONE
What: Rebuilt the web dashboard around the subscription ledger, dedicated subscription details, grouped activity, and a persistent chat dock with inline approvals, verified receipts, and a live browser drawer. Added subscription login indicators and a credentials form that handles older agent deployments.
Files: `dashboard/app/`, `dashboard/components/`, `dashboard/lib/`.
Tests: Dashboard lint and production build passed. Chromium checks at 1440px and 360px covered navigation, activity filters, approval and refusal, live-to-receipt transitions, and the mock credentials flow. The port 3007 dashboard read the live port 8010 ledger and sent Status through a browser test CORS relay. Approval, browser sessions, and credential writes were exercised with fixtures.


### 2026-12-13 | shyam-1905 | #66 secure login handoff | DONE
What: The dashboard reads the subscription-scoped login token from the URL fragment, keeps the verified grant in tab-scoped session storage, and sends it as a Bearer token only to credential, chat and approval endpoints. Secure links stay out of stored chat history.
Files: `dashboard/lib/api.ts`, `dashboard/lib/pending.ts`, `dashboard/components/ChatPanel.tsx`, `dashboard/components/ApprovalCard.tsx`, `dashboard/components/SubscriptionLogin.tsx`.
### 2026-12-13 | shyam-1905 | Subscription credentials | DONE
What: The agent API manages per-subscription logins in Notte. Supabase stores only login metadata and the vault reference for this feature. Subscription-scoped signed links authorize the credentials API. The browser resolves login placeholders only at the saved origin and keeps the environment fallback for demo accounts. The chat guard intercepts labelled passwords before intent parsing. Tracking asks for any missing price or cap.
Files: `agent/api.py`, `agent/vault.py`, `agent/credential_access.py`, `agent/browser.py`, `supabase/migrations/0003_subscription_credentials.sql`, and `contracts/credentials-api.md`.
Verified: Offline API, chat, browser, and approval tests. The live check created a temporary subscription via chat, put and replaced a throwaway login, confirmed it directly in Notte, and deleted the vault and row.
Needs: The dashboard redesign owns the secure form and must intercept password-labelled chat before recording the transcript. Apply migration 0003's column grants to the hosted project. The four nullable columns were already present.

### 2026-12-13 | shyam-1905 | Deal monitor | DONE

The API checks active subscriptions for cheaper monthly offers and sends new results through the channel router. It claims checks in Supabase, stores a normalized hash, and supports chat opt-out and a rate-limited demo trigger. Applied migration 0004 to hosted Supabase and verified the new columns through SQL and the service-role API.

### 2026-12-13 | shyam-1905 | #77 cap control | DONE
What: Added an explicit cap update control on owned subscription pages. It is hidden on credentials-only signed-link pages, where the browser's ledger user does not own the linked subscription.
Files: `dashboard/components/SpendingCapControl.tsx`, `dashboard/components/SubscriptionDetail.tsx`.

### 2026-12-13 | shyam-1905 | #79 chat follow-ups | DONE
What: Routed unmatched chat through the shared intent classifier, added a targeted clarification for incomplete subscription requests, and kept pending Track price/cap questions per user so bare numeric replies can complete them. Explicit cap changes remain rule-parsed only.
Files: `agent/api.py`, `agent/intent.py`, `tests/unit/test_chat_followups.py`.

### 2026-12-13 | shyam-1905 | #71 secure login links | FIXED
What: A signed subscription link opens the login form in a fresh browser, even when its dashboard ledger belongs to another visitor. The signed subscription endpoint loads the details for that page. Activity and approval controls still come from the browser’s own ledger.
Files: \`dashboard/components/SubscriptionDetail.tsx\`, \`dashboard/components/SubscriptionLogin.tsx\`, \`dashboard/lib/api.ts\`, \`specs/001-cancel-subscription-agent/contracts/credentials-api.md\`.

### 2026-12-13 | Codex | PR monitor wrap-up | DONE
Reviewed/merged #57, #58, #59, #60, #61, #62, #63, #64, #65, #66, #68, #70, #72, #73, #74, #75, #76, #77 and #79. Orca also reports #1 merged with 21 tests passing. No open PRs at the 17:00 PST cutoff.
The #66 branch incorporated #65. Kept both append-only memory entries while reconciling #77 with #79; no conflicts were handed back. Pytest passed for the final #79 and #77 heads and #77's merge commit. Recent Vercel previews failed because the project builds from the repository root instead of `dashboard/`.
