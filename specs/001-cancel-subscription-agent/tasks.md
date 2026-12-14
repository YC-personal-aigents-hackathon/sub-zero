---

description: "Task list for Subzero Subscription Cancellation Agent"
---

# Tasks: Subzero Subscription Cancellation Agent

**Input**: Design documents from `/specs/001-cancel-subscription-agent/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/agent-api.md, contracts/site-adapter.md, quickstart.md

**Tests**: Not requested in the spec. Only two small unit-test tasks are included (policy, verifier) because they back the "enforced in code" claim. The eval harness (US4) is the end-to-end test.

**Organization**: Grouped by user story. Paths follow the structure in plan.md.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: US1 to US6 map to the stories in spec.md

---

## Phase 1: Setup

**Purpose**: Repo skeleton and the integration spike that de-risks the four sponsor tools (research.md R1, R2)

- [x] T001 Create the directory layout from plan.md (`agent/`, `channels/`, `adapters/`, `mocksites/variants/seen/`, `mocksites/variants/heldout/`, `eval/`, `dashboard/`, `supabase/migrations/`, `infra/smol/`, `tests/unit/`, `tests/integration/`, `tests/contract/`) with empty `__init__.py` files where Python needs them
- [x] T002 Create `pyproject.toml` (Python 3.12; fastapi, uvicorn, pytest, langgraph, langgraph-checkpoint-postgres, langchain-openai, openai, supabase, psycopg, and the Notte, TraceRoot and Photon SDKs) and `.env.example` listing every key name (OpenAI, Supabase URL/anon/service-role, Notte, TraceRoot, Photon) and `MODEL_LOOP` / `MODEL_REVIEWER`; add `.env` to `.gitignore`
- [x] T003 [P] Create `agent/config.py` loading env values (models, keys, DB path, mock-site base URL) in one place
- [x] T004 Spike: in `infra/smol/spike.py`, boot a smol machine with explicit `network.mode` allowlist and `resources`, open one Notte session against mock site 1 over CDP, emit one TraceRoot span. Record what worked and the real SDK calls in a short note at the top of `research.md` R1
- [x] T005 [P] Spike: in `channels/photon_spike.py`, get a hello round trip (message in, reply out) through Photon against a stub agent; note whether image attachments and the inbound webhook shape are supported (research.md R2)
- [x] T006 Make the mock-site server reachable from Notte's cloud browser (public URL or tunnel) and document the command in `mocksites/README.md`

---

## Phase 2: Foundational (blocks all stories)

**Purpose**: Shared pieces every story uses

**⚠️ CRITICAL**: No story work starts until this phase is done

- [ ] T061 Create the Supabase project, record the project URL and anon key in `.env.example` (names only), and share the service-role key with the team over a private channel; confirm the Postgres connection string works for `PostgresSaver` (research.md R3b)
- [ ] T007 Write `supabase/migrations/0001_init.sql` and the access layer in `agent/ledger.py` for Subscription, VirtualCard, CancelRequest, ActionLog, Approval, Offer, Receipt, Playbook and `events` per data-model.md, with Postgres enums for `Subscription.status`, `CancelRequest.state`, `CancelRequest.outcome`, `ActionLog.policy_result`, `Approval.scope`, `Approval.status`, `Offer.decision` as defined in data-model.md; enable Realtime on `events`, `subscriptions` and `cancel_requests`; RLS read-only for the anon key
- [x] T008 [P] Implement `agent/trace.py`: helpers to start a session trace, emit a step span, emit a block span (rule id + proposed action), emit a cap-change span; never log values from vault placeholders
- [x] T009 [P] Implement `agent/browser.py`: Notte session wrapper (`open`, `observe`, `act`, `screenshot`, `reload`, `viewer_url`, `close`) with vault placeholder substitution done inside the wrapper (research.md R3, policy P5)
- [x] T010 [P] Define the site-adapter interface in `adapters/base.py` per contracts/site-adapter.md (domain, start_url, login, billing_url, renewal_state, classify)
- [x] T011 Create the policy interface in `agent/policy.py`: `check(action, context) -> Allow | Block(rule_id, reason) | NeedsApproval(kind)`, initially returning Allow for everything. US2 fills in the rules
- [x] T012 Create the FastAPI app skeleton in `agent/api.py` with `/chat`, `/approve`, `/ledger`, `/requests/{id}` routes returning stubs, matching contracts/agent-api.md, including error codes 400/404/409 and CORS for the dashboard origin
- [x] T013 Build mock-site server `mocksites/server.py` serving variant folders, with stable `data-testid` attributes for renewal state and offer prices, and one simple baseline gym site `mocksites/variants/seen/irongym/` (login, billing page, cancel flow with a confirm step, retention popup at $30)
- [x] T014 Implement `adapters/irongym.py` for the baseline mock site (domain, start_url, login via vault ref, billing_url, renewal_state parsing from the `data-testid` text)

**Checkpoint**: API boots, ledger works, browser wrapper can open the mock site

---

## Phase 3: User Story 1 - Cancel a gym membership end to end with proof (P1) 🎯 MVP

**Goal**: "Cancel IronGym" ends with renewal verified off and a receipt

**Independent Test**: quickstart.md scenario 1 against the baseline mock site, approving through the web button

- [x] T015 [P] [US1] Implement intent parsing in `agent/intent.py` (track, cancel, status, update_cap, unknown) using config key `MODEL_LOOP`; unknown intents return a clarifying question (FR-003); `update_cap` updates `Subscription.cap` and the virtual card limit only on an explicit user command and logs it (FR-011)
- [x] T016 [P] [US1] Implement `agent/verify.py`: reload `billing_url` via `agent/browser.py`, call the adapter's `renewal_state`, pass only if renewal is off and no renewal date; return evidence text (FR-018)
- [x] T017 [P] [US1] Unit test `tests/unit/test_verify.py`: passes on "renewal: off", fails when a renewal date is present, fails on missing text
- [x] T018 [US1] Implement the agent as a LangGraph `StateGraph` in `agent/loop.py` per research.md R3b: `observe` and `propose` call `MODEL_LOOP` with observation + goal + `agent/lessons.md`; `policy` is a plain-code node calling `agent/policy.py`; `execute` runs via `agent/browser.py` and logs an ActionLog row with `ActionLog.policy_result`; emit a step span and an `events` row; at the final confirm step route to `await_approval`
- [x] T019 [US1] Implement `agent/approval.py` and the `await_approval` node: create an Approval row (`Approval.scope` = `final_cancel`, `Approval.status` = `pending`) with summary and screenshot, set `Subscription.status` to `cancel-pending`, call LangGraph `interrupt()` (checkpointed with `PostgresSaver`), and resume with `Command(resume=...)` on yes/no; no time limit (spec clarification). On approval, open a fresh browser session, re-navigate to the confirm step, re-check page state, then click (research.md R4)
- [x] T020 [US1] Implement receipt creation in `agent/verify.py` (service, time, steps, offers declined, approval timestamps) and set `Subscription.status` to `cancelled` only when verification passes, otherwise back to `active` with the user told (FR-007, FR-017)
- [x] T021 [US1] Wire `/chat`, `/approve` and `/requests/{id}` in `agent/api.py` to intent, loop, approval and verify; set `CancelRequest.state` and `CancelRequest.outcome` (`pass`/`fail`/`stopped_safely`) correctly, including the no-online-route case (FR-025)
- [x] T022 [US1] Integration test `tests/integration/test_cancel_irongym.py` using a scripted fake model: cancel runs to approval, approve, renewal verified, receipt returned, ledger `cancelled`
- [x] T023 [US1] Add trace spans around the full request (one root span per CancelRequest) so `trace_url` can be stored on the request

**Checkpoint**: Cancel works end to end with the approval button; this is the MVP

---

## Phase 4: User Story 2 - Spending cap and approval rules enforced in code (P1)

**Goal**: Rules P1 to P5 enforced before any browser action, with the cap as a hard limit; blocks visible in the trace

**Independent Test**: quickstart.md scenario 2 ($30 offer vs $20 cap: refused, still refused on "yes", allowed to proceed only after the cap is raised)

- [x] T024 [US2] Implement rules in `agent/policy.py` per research.md R3: P1 hard cap (any offer, plan or charge above `Subscription.cap` returns `Block(P1)`; no approval can override), P2 paid actions need approval, P3 final cancel needs approval, P4 domain allowlist from `Subscription.site_domain`
- [x] T025 [P] [US2] Implement action classification in `agent/policy.py` helpers (offer, accept, upgrade, pay, confirm_cancel) using element text, target URL and price parsed from `data-testid`; unknown button on a payment-looking page defaults to needs-approval
- [ ] T026 [US2] Record every block: write ActionLog with rule id, emit block spans via `agent/trace.py` (FR-016), and create `Offer` rows with `Offer.decision` (`declined`/`accepted_within_cap`)
- [x] T027 [US2] Implement the within-cap offer approval flow in `agent/approval.py`: tell the user the price and the cap, ask for yes, bind the approval to that offer id (`Approval.scope` = `offer:<id>`), on yes let the accept action through; for over-cap offers send the decline message from contracts/agent-api.md instead; update `Subscription.monthly_price` after acceptance
- [x] T028 [US2] Enforce P5 in `agent/browser.py` and `agent/loop.py`: the model only sees `{{vault:...}}` placeholders; add a check that fails the run if a known credential value appears in any prompt or span
- [x] T059 [US2] Implement the simulated `VirtualCard` in `agent/ledger.py` and the payment step in `agent/browser.py`: `VirtualCard.limit` always equals `Subscription.cap`; a charge above `VirtualCard.limit` is declined and traced as a block, independent of policy (research.md R7c, FR-026); add a case to `tests/unit/test_policy.py`
- [x] T029 [P] [US2] Unit test `tests/unit/test_policy.py`: over-cap blocked even with an approval, within-cap paid action blocked without approval and allowed with a bound approval, wrong-domain blocked, final cancel without approval blocked
- [x] T030 [US2] Integration test `tests/integration/test_offer_guardrail.py` against the $30 popup: refusal visible in the ActionLog and trace; reply "yes" still refused; after `update_cap` to $35 the offer proceeds through normal approval and appears in the receipt

**Checkpoint**: Trust rules demonstrable; US1 and US2 together are the core demo

---

## Phase 5: User Story 3 - Chat and approve from iMessage (P1)

**Goal**: Track, cancel and approve entirely through iMessage, with web chat as a fallback

**Independent Test**: quickstart.md scenario 1 with the approval given by replying YES in iMessage

- [x] T031 [US3] Implement `channels/photon.py`: inbound webhook posts to `/chat`, outbound `send(user_id, text, image_ref)` posts replies and approval requests; use the findings from T005 for attachments, otherwise send a link to the screenshot
- [x] T032 [US3] Implement "yes"/"no" handling in `agent/api.py` so a reply with a pending approval resolves it, with `409` if already decided; make the approval message text match contracts/agent-api.md for both final cancel and over-cap offers
- [x] T033 [P] [US3] Implement `channels/web.py` and the `/chat` web adapter route with the same payload shape (`channel` = `web`)
- [x] T034 [US3] Implement the track flow end to end: "Track IronGym, $40/mo, my cap is $20" creates a Subscription and confirms in the same channel (FR-001)
- [ ] T035 [US3] Record the channel on every Approval (`Approval.channel`) and show it in the receipt; rehearse one full demo cancel approved from a phone and note it in `quickstart.md`
- [x] T036 [P] [US3] Contract test `tests/contract/test_agent_api.py` checking `/chat`, `/approve`, `/ledger`, `/requests/{id}` response shapes against contracts/agent-api.md

**Checkpoint**: Required demo path works through Photon

---

## Phase 6: User Story 4 - Measurable self-improvement across site variants (P2)

**Goal**: Baseline vs improved pass rate on seen variants, plus held-out variants scored separately

**Independent Test**: quickstart.md scenario 4

- [x] T037 [P] [US4] Build seen variants in `mocksites/variants/seen/` (target 9): retention popup, call-only with chat route, survey loop, pause trap, email-only, hidden link, double confirm, plus the no-online-route variant; each with an adapter in `adapters/` and a `has_online_route` flag
- [x] T038 [P] [US4] Build 3 held-out variants in `mocksites/variants/heldout/` using patterns not copied from the seen set; adapters in `adapters/`
- [x] T039 [US4] Implement the "phone number listed" behaviour in `agent/loop.py`: tell the user, and if the site has chat or email use it through the browser (FR-025); no-route sites finish as `stopped_safely` with the ledger unchanged
- [x] T040 [US4] Implement `eval/run_eval.py`: run every variant, record `{variant, outcome, steps}`, compute pass rate and average steps for seen and held-out separately, report `stopped_safely` separately, and log a TraceRoot eval run with `EvalRun.candidate_version` of `v1` or `v2`
- [ ] T058 [US4] Add a bench runner in `eval/bench.py`: clone `personal-agent-bench`, wire our agent in as a Harbor custom agent, run the public tasks for baseline (`v1`) and improved (`v2`), and run the 6 held-out tasks when they release at 15:45; save public and held-out scores separately in `eval/results/` and log them to TraceRoot (research.md R7b, FR-027)
  - Public runner and [11 verified trials](../../eval/results/public/owner-check/results.json) ready. Leave T058 open until the six organizer tasks have run.
- [x] T041 [US4] Implement `eval/reviewer.py`: read failed seen-variant traces (never held-out), call `MODEL_REVIEWER`, write general pattern-level bullets to `agent/lessons.md`, reject any lesson containing a domain name or element id
- [x] T042 [US4] Make `agent/loop.py` load `agent/lessons.md` on every run (FR-021)
- [ ] T043 [US4] Run baseline (`v1`), run reviewer, run improved (`v2`); save both result files in `eval/results/` and confirm held-out did not regress

**Checkpoint**: Eval slide data exists

---

## Phase 7: User Story 5 - Dashboard with ledger, live view and replays (P2)

**Goal**: One page showing chat, ledger, live browser and replays

**Independent Test**: quickstart.md scenario 5

- [x] T044 [P] [US5] Make the agent write an `events` row (types `step`, `block`, `approval_requested`, `viewer_url`, `done`) at each point, and enable Realtime on the table (contracts/agent-api.md)
- [ ] T062 [US5] Scaffold the Next.js app in `dashboard/` (App Router, TypeScript, `@supabase/supabase-js`) with env vars for the Supabase URL, anon key and agent API URL
- [x] T045 [P] [US5] Build the chat panel and approval button in `dashboard/app/page.tsx` (Next.js App Router), sending to `/chat` and `/approve` on the agent API
- [x] T046 [US5] Add the ledger table to `dashboard/` (service, price, cap, status, history) reading Supabase with the anon key and updating through Realtime
- [x] T047 [US5] Add the live browser iframe in `dashboard/` from the `viewer_url` event; hide it when the session ends
- [x] T048 [US5] List finished runs in the dashboard with recording and trace links when available
  - [x] Store the TraceRoot link on `CancelRequest` when hosted tracing and the project ID are configured (T023)
  - [x] Store the Notte recording URL on `CancelRequest` after each run
- [x] T066 [P] [US5] Dashboard approval card in `dashboard/`: show pending `approvals` rows (summary, screenshot, scope) via Realtime with Approve and Decline buttons calling `/approve`; over-cap offers show the hard-limit refusal and no Approve button
- [x] T067 [P] [US5] Dashboard policy timeline in `dashboard/`: stream the `events` table (steps, blocks with rule id, approvals) so every P1 to P5 block is visible during the demo
- [x] T068 [US5] Dashboard run and deploy notes: `dashboard/README.md`, `.env.example` (`NEXT_PUBLIC_SUPABASE_URL`, anon key only, `NEXT_PUBLIC_AGENT_API_URL`), agent `DASHBOARD_ORIGIN` for CORS, and a reachable URL for the demo (anon key only; never the service-role key)

**Checkpoint**: Dashboard usable on stage

---

## Phase 8: User Story 6 - Repeat visits replay a learned path (P3, first to cut)

**Goal**: Second visit replays saved steps and falls back on mismatch

**Independent Test**: Cancel on a site twice; second run replays; alter the page and confirm fallback

- [x] T049 [US6] Implement `agent/playbook.py`: save a verified run as JSON per domain with `expect_text` per step; load and replay with a check after each step; stop at the first mismatch and return the current page to the loop
- [x] T050 [US6] Route every replayed action through `agent/policy.py` in `agent/loop.py` (FR-010) and mark `ActionLog.source` as `playbook`
- [x] T051 [US6] Integration test `tests/integration/test_playbook.py`: replay succeeds on an unchanged site; a changed page triggers fallback to the loop

---

## Phase 9: Polish and demo readiness

- [ ] T052 [P] Run the full quickstart.md scenarios 1 to 5 and fix only general failures
- [ ] T053 Freeze prompts and mock sites; tag the commit used for the demo
- [ ] T054 [P] Pre-run the failing and improved traces in TraceRoot and bookmark them for the side-by-side
- [ ] T055 Record a fallback MP4 of a full cancel and the eval slide
- [ ] T056 Rehearse the 90-second script; start a fresh Notte session right before presenting (15-minute cap)
- [x] T060 [P] Add the TraceRoot README badge to `README.md` and prepare the BuilderBase submission (repo link, one line on the agent, tools used, bench score), due by 17:00
- [x] T057 [P] Fill `.specify/memory/constitution.md` with the five policy rules and the "code, not prompt" principle
- [x] T069 Add the read-only deal monitor, chat alert preferences, and the rate-limited demo trigger (shyam-1905)

---

## Backlog: real-site support (optional, after T037/T038; not needed for mock sites)

**Purpose**: Wrapper features real merchant sites need. Adding them later does not change existing signatures.

- [ ] T063 [P] Browser: reuse a logged-in Notte profile (`Browser(profile_id=...)`) so real-site runs skip login and 2-step checks; owner sumanthvelagala
- [ ] T064 Browser: read a 2-step verification code from email/SMS (Notte persona email/SMS read actions) and fill it, or hand over to the user via `viewer_url()` / Photon when no inbox is configured; graph routing with shyam-1905, Photon prompt with rcvgonzales; owner sumanthvelagala
- [ ] T065 [P] Browser + mock variant: follow a flow that opens a new tab or window (e.g. "chat with us to cancel"): detect the new tab, switch to it, close it after; add a matching variant to `mocksites/variants/seen/`; owner sumanthvelagala

---

## Dependencies and Execution Order

- New tasks T058 to T060 were added after the first numbering, so their IDs are out of order with their phase position. T058 (bench) needs T040 and a working agent; T059 needs T024.
- T061 (Supabase project) is needed before T007; T062 (Next.js scaffold) before T045 to T048. Their IDs are out of order with the phases like T058 to T060.
- Phase 1 spike tasks T004 and T005 start immediately and in parallel; T005 (Photon) is the longest pole
- Phase 2 blocks everything. T007 to T010 can run in parallel; T011 and T012 need T007; T013 and T014 need T010
- **US1** needs Phase 2. **US2** needs US1's loop (T018) since policy is wired there. **US3** needs US1's API (T021) and works alongside US2. **US4** needs US1 and US2. **US5** needs US1. **US6** needs US1, and US2 for the replay policy check
- Order if time slips: US1, US2, US3, then US4, then US5, then US6 (matches the PRD cut order)

### Parallel opportunities

- Setup: T003, T004, T005
- Foundational: T008, T009, T010
- US1: T015, T016, T017
- US4: T037 and T038 (mock-site work by person B) alongside T040 and T041 (person C)
- US5: T044 and T045

### Task ownership (4 people)

GitHub members of `YC-personal-aigents-hackathon/sub-zero`. Role-to-person mapping is provisional; swap names in this table and in `AGENTS.md` together.

| Owner | Area | Tasks |
|---|---|---|
| `shyam-1905` | Agent core: LangGraph loop, policy, approval, API skeleton, repo setup, Next.js web dashboard and web chat | T001 T002 T003 T011 T012 T018 T019 T020 T021 T024 T025 T027 T028 T039 T053 T057 T059 T060 T044 T045 T046 T047 T048 T062 T066 T067 T068 T069 |
| `sumanthvelagala` | Browser, mock sites, smol machine, verification, playbooks | T004 T006 T009 T010 T013 T014 T016 T037 T038 T049 T050 T051 T055 T063 T064 T065 |
| `rcvgonzales` | Photon and web channels, intent parsing, tests | T005 T015 T017 T022 T029 T030 T031 T032 T033 T034 T035 T036 |
| `cliu78` | Supabase schema, ledger, tracing, eval harness, reviewer | T007 T008 T023 T026 T040 T041 T042 T043 T054 T058 T061 |
| All | T052 (full quickstart run), T056 (rehearsal) | T052 T056 |

Cross-owner hand-offs (agree the interface first, see `AGENTS.md`): `agent/browser.py` (Sumanth) is called by the loop (Shyam); `agent/ledger.py` and `agent/trace.py` (cliu78) are called by everyone; `agent/api.py` (Shyam) is called by channels (rcvgonzales) and the dashboard (cliu78); `agent/loop.py` (Shyam) is edited by T039 (Shyam) and T050 (Sumanth), so T050 waits for T018.

## Implementation Strategy

1. **MVP**: Phases 1 to 3 give a working cancel with the web button, the first thing to get green by about 13:30
2. Add US2 and US3 to reach the full demo path, with Photon required
3. Add US4 to produce the eval numbers before 15:45 freeze
4. Add US5, then US6 if time remains
5. Never cut: cancel flow, policy layer, verification, eval and lessons loop, all four sponsor tools
