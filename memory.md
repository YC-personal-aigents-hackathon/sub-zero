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
