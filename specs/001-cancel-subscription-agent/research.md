# Research: Subzero Subscription Cancellation Agent

## R1. Sponsor tool integration (unverified, confirm first)

- **Decision**: Run the agent process in a smol machine with `network.mode` set to an allowlist (mock-site host, LLM endpoint, Notte, TraceRoot, Photon) and explicit `resources`. Agent connects to Notte's cloud browser over CDP using session + `act()`/`execute()`.
- **Rationale**: This is the composition in the PRD. Notte hosted agent APIs were removed in 1.10, so the loop is ours.
- **Caveat**: The PRD says this composition is inferred from docs, not an official reference. Task T0 is a 30-minute spike: boot machine, open Notte session, click through mock site 1, emit one TraceRoot span.
- **Alternatives**: Run the agent on the host and only use smol for the mock sites. Rejected: weakens FR-023/FR-024.
- **Risk**: The mock site must be reachable from the Notte cloud browser, so it needs a public or tunnelled URL. Resolve in T0.

## R2. Photon iMessage channel (unverified)

> **Spike notes (rcvgonzales, from the docs; not yet run live):** Our key format (`pho_sk_`) is Photon **Beta (2.0)**: REST at `https://api.photon.codes/v1`, Python client `photonhq-api==0.6.0`, headers `Authorization: Bearer <key>` and `Photon-Version: 2026-07-01`. Needs the project id (`pho_prj_...`). Inbound: Socket.IO (`/v1/projects/<id>/events/ws`, no public URL) or a webhook to a public HTTPS URL (Standard Webhooks signing). Outbound: `projects.send_message` with `spaceId`, `senderId` (= `receivedBy.id`), `parentMessageId`, idempotency key. iMessage on Beta supports text, attachments, voice, replies, read receipts, typing. Spike: `channels/photon_spike.py`.
>
> **Live result (2026-12-13):** WhatsApp round trip works (message in over Socket.IO, stub reply delivered). iMessage inbound works on the shared line (+1 628 263 4622); a threaded iMessage reply (`parentMessageId`) failed with `MESSAGE_FAILED` 502, an unthreaded one dispatched, so send without `parentMessageId`. WhatsApp number is +1 628 358 1794. Inbound text shape: `content = {type: "text", format: "plain", text}`; ids needed to reply: `space.id`, `receivedBy.id`. Images: upload (`POST /attachments`, multipart/related, JSON part + bytes) returns `pho_att_...` (201); sending `{type: "attachment", attachmentId}` to a WhatsApp personal space returns 422 UNSUPPORTED_CONTENT, so `channels/photon.py` falls back to a link. Captions are Telegram-only. iMessage attachment sends were accepted by Photon (`dispatched`, no failure) but NEVER appeared on the teammate's phone (tried PNG then JPEG, with and without preceding text). Personal WhatsApp is unreleased at Photon and refuses attachments. Decision: screenshots go out as a link in the text; real attachments are opt-in via `PHOTON_SEND_ATTACHMENTS=1`. SDK 0.6.0 `projects.get` fails response validation (use `list_messages`). Webhook needs a public HTTPS URL; Socket.IO needs none.

- **Decision**: Adapter receives inbound messages by webhook, calls the agent API, and posts replies. Approval requests carry a text summary; screenshot attached if Photon supports images, otherwise a link to the screenshot on the dashboard.
- **Rationale**: Photon is required for the demo and has the highest setup risk, so it starts first.
- **Open**: Image support and webhook shape are PRD open items. Ask at kickoff.
- **Alternative**: Web chat only. Kept as fallback, not as the demo path (FR-004, SC-006).

## R3. Policy layer design

- **Decision**: `policy.check(action, context) -> Allow | Block(rule_id, reason) | NeedsApproval(kind)`. Called by both the LLM loop and playbook replay immediately before the browser call. Rules: P1 cap, P2 paid actions, P3 final cancel, P4 domain allowlist, P5 credentials.
- **Cap is a hard limit** (clarified 2026-12-13, supersedes the earlier guardrail decision): over-cap offers return `Block(P1)` with no approval path. The cap changes only through an explicit user command (intent `update_cap`), logged in ActionLog.
- **Action classification**: Classify by structured fields (element text, target URL, price parsed from page) with a keyword list for "accept", "upgrade", "pay", "confirm cancel". The model labels intent, but the code decides from page facts. Unknown button on a payment-looking page defaults to needs-approval.
- **P5**: Vault placeholders are substituted by the browser wrapper. The model and traces only see the placeholder.
- **Alternatives**: Prompt-only rules. Rejected: spec requires code enforcement.

## R3b. Agent framework, database and secrets

- **LangGraph**: `agent/loop.py` defines a `StateGraph` with nodes `parse_intent`, `observe`, `propose` (OpenAI), `policy` (plain code, no model), `execute` (Notte), `await_approval` (`interrupt`), `verify` (plain code). A conditional edge sends any `Block` or `NeedsApproval` result away from `execute`. Playbook replay is a second path into the same `policy` node. State is checkpointed with `PostgresSaver` on Supabase.
- **Supabase**: schema in `supabase/migrations/`. Postgres enums for the status fields. RLS: anon key read-only on dashboard-visible tables; the agent uses the service-role key.
- **Secrets**: the service-role key and OpenAI key exist only in the agent's environment inside the smol machine and never reach the dashboard, traces or prompts. The smol network allowlist adds the Supabase host and `api.openai.com`.
- **Tracing**: TraceRoot documents LangChain/LangGraph auto-instrumentation and Notte and smol machines integrations (traceroot.ai/docs/integrations). Confirm in spike T004 that a LangGraph run shows up as one trace with the policy node visible. LangGraph adds a learning curve; keep the graph to the nodes above.

## R4. Approval and cancel-pending state

- **Decision**: Approval is a row in Supabase Postgres bound to a request id and a scope (`final_cancel` or `offer:<id>`). The LangGraph run pauses on `interrupt()` and is checkpointed to Postgres, so it can resume after the browser session expires. Agent waits with no time limit (clarified). Ledger shows `cancel-pending`. Resume with `Command(resume=...)` when a yes/no arrives.
- **Session expiry**: Waiting can outlast the 15-minute browser session, so on approval the agent opens a fresh session, replays or navigates to the confirm step, re-checks page state (and the offer price if relevant), then clicks.
- **Alternative**: Keep the browser open while waiting. Rejected: free tier cap.

## R5. Verification

- **Decision**: `verify.py` reloads the billing page via the browser wrapper, reads the DOM text, and asserts the "renewal: off" / "cancelled" text and no renewal date. Mock sites expose a stable `data-testid` for both. No model involved.
- **Alternative**: Ask the model to read the page. Rejected: spec requires code verification.

## R6. Hybrid playbooks

- **Decision**: After a verified success, save the action list as JSON keyed by domain, each step with an `expect_text` check. Replay checks after every step and falls back to the loop at the first mismatch, passing the current page. Playbooks are the first cut item.
- **Alternative**: Always LLM loop. This is the cut fallback.

## R7. Eval and self-improvement

- **Decision**: `run_eval.py` runs each variant N=1 per version, outputs `{variant, pass, steps, outcome}` and logs a TraceRoot eval run labelled `v1`/`v2` via `candidate_version`. Outcomes: `pass`, `fail`, `stopped_safely` (clarified: reported separately). Reviewer reads failed traces and writes pattern-level lessons. It only sees seen variants. Held-out scored separately.
- **Minimum variants**: 8 (5 seen, 3 held out), target 12. Patterns: retention popup, call-only with chat route, survey loop, pause trap, email-only, hidden link, double confirm, no-online-route (stopped_safely).
- **Overfit guard**: Lessons are reviewed for site-specific strings before saving (simple check for domain names or element ids).

## R7b. Benchmark (personal-agent-bench)

- **Decision**: Run the bench's public tasks with Harbor (Docker, `traceroot-harbor`, `TRACEROOT_API_KEY`) for the baseline, rerun after lessons, and run the 6 held-out tasks when they release at 15:45. Report public and held-out scores separately. Our mock variants are supplementary evidence.
- **Rationale**: HACKATHON.md says the held-out tasks are bench tasks and that running one scores best on criterion 02.
- **Open**: How our agent plugs into Harbor (custom agent adapter) is unverified; spike it early.

## R7c. Virtual card enforces the cap

- **Decision**: A simulated card object (`limit`, `spent`) with `limit` equal to `Subscription.cap`, checked in the payment step as a second line of defence. A charge above `limit` is declined and traced. There is no rule P6; P1 is the cap rule and the card backs it.
- **Rationale**: Judges want hard spend limits (criterion 03). The cap itself is now hard, and the card makes it independent of the model and the rules.

## R8. Dashboard

- **Decision**: Next.js (App Router, TypeScript) app in `dashboard/`. Ledger, requests and an `events` table are read through Supabase Realtime with the anon key and read-only RLS. Chat and approvals go to the FastAPI agent API. Iframe for Notte `viewer_url`, replay list from stored MP4 URLs and trace links. This replaces server-sent events.
- **Alternative**: React app. Rejected: no build step needed in 5 hours.

## R9. Models

- **Decision**: OpenAI models via config values `MODEL_LOOP` and `MODEL_REVIEWER`: a fast model for the loop and a stronger one for review. Exact model ids are unverified and come from the BuilderBase OpenAI credits ($100 per person); confirm before T002. The PRD's "GPT Luna" is not assumed.
