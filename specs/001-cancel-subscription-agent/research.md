# Research: Subzero Subscription Cancellation Agent

## R1. Sponsor tool integration (unverified, confirm first)

- **Decision**: Run the agent process in a smol machine with `network.mode` set to an allowlist (mock-site host, LLM endpoint, Notte, TraceRoot, Photon) and explicit `resources`. Agent connects to Notte's cloud browser over CDP using session + `act()`/`execute()`.
- **Rationale**: This is the composition in the PRD. Notte hosted agent APIs were removed in 1.10, so the loop is ours.
- **Caveat**: The PRD says this composition is inferred from docs, not an official reference. Task T0 is a 30-minute spike: boot machine, open Notte session, click through mock site 1, emit one TraceRoot span.
- **Alternatives**: Run the agent on the host and only use smol for the mock sites. Rejected: weakens FR-023/FR-024.
- **Risk**: The mock site must be reachable from the Notte cloud browser, so it needs a public or tunnelled URL. Resolve in T0.

## R2. Photon iMessage channel (unverified)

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

## R4. Approval and cancel-pending state

- **Decision**: Approval is a row in SQLite bound to a request id and a scope (`final_cancel` or `offer:<id>`). Agent waits with no time limit (clarified). Ledger shows `cancel-pending`.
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

- **Decision**: Static HTML/JS served by the agent API. Chat panel, ledger table, iframe for Notte `viewer_url`, replay list from stored MP4 URLs and trace links. Server-sent events for live status.
- **Alternative**: React app. Rejected: no build step needed in 5 hours.

## R9. Models

- **Decision**: Config values `MODEL_LOOP` and `MODEL_REVIEWER`. Defaults to a fast model for the loop and a stronger one for review, to be set after kickoff confirms available credits. The PRD's "GPT Luna" is unverified and not assumed.
