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

### 2026-12-13 | shyam-1905 | T061, T007 (schema half) | DONE
What: Applied `supabase/migrations/0001_init.sql` to the Subzero Supabase project via the Supabase MCP. 9 tables (subscriptions, virtual_cards, cancel_requests, action_log, approvals, offers, receipts, playbooks, events), enums, RLS on all, anon read-only on all but `playbooks`, Realtime on `events`, `subscriptions`, `cancel_requests`. A trigger keeps `virtual_cards.limit` equal to `subscriptions.cap`.
Files: `supabase/migrations/0001_init.sql`.
Interface: `subscriptions.user_ref` is the channel user id. `events.type` is one of step, block, approval_requested, viewer_url, done. Agent writes with the service-role key; dashboard reads with the anon key.
Gotchas: Anon read is public, so demo data only. `playbooks` has no anon policy on purpose. The `rls_auto_enable()` advisory is a Supabase-provided function, not ours. The access layer `agent/ledger.py` (rest of T007) is still to write. Project URL: https://opjmwnbdhsukjzrwgxnk.supabase.co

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
