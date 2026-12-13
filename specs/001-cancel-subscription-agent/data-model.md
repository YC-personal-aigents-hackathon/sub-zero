# Data Model

Storage is Supabase Postgres (playbooks as `jsonb`). Status fields are Postgres enums. Add an `events` table (`request_id`, `type`, `payload`, `created_at`) that the agent writes and the dashboard subscribes to through Realtime. Fields below are logical; types are indicative.

## Subscription
| Field | Notes |
|---|---|
| id | primary key |
| service | e.g. "IronGym" |
| monthly_price | decimal; updated if a user-approved offer is accepted |
| cap | decimal, hard spending limit; changed only by an explicit user command |
| site_domain | registered domain, used by policy P4 |
| adapter | site adapter name |
| status | `active` / `cancel-pending` / `cancelled` |
| created_at | |

Transitions: `active -> cancel-pending` when a cancel request starts approval wait; `cancel-pending -> cancelled` only after verification passes (FR-007); `cancel-pending -> active` if the user declines or the run ends with stopped_safely/fail.

## VirtualCard
id, subscription_id, limit (always equal to `Subscription.cap`), spent. A charge above the limit is declined.

## CancelRequest
id, subscription_id, channel (`imessage`/`web`), state (`running`/`awaiting_approval`/`verifying`/`done`), outcome (`pass`/`fail`/`stopped_safely`), session_id, trace_url, recording_url, started_at, ended_at.

## ActionLog (history)
id, request_id, step_no, action (type + target), source (`loop`/`playbook`), policy_result (`allow`/`block`/`needs_approval`), rule_id, reason, created_at. Feeds ledger history and traces.

## Approval
id, request_id, scope (`final_cancel` or `offer:<offer_id>`), summary, screenshot_ref, status (`pending`/`approved`/`declined`), channel, requested_at, decided_at.

## Offer
id, request_id, label, price, over_cap (bool), decision (`declined`/`accepted_within_cap`), approval_id nullable.

## Receipt
request_id, service, completed_at, steps_taken (count + list), offers_declined, approval_timestamps, verification_evidence (text found, no renewal date).

## Playbook
domain, version, steps[{action, expect_text}], saved_from_request_id, verified (bool).

## Lesson (`lessons.md`)
Plain bullet list, each lesson: pattern name, what to do. No domains or element ids.

## SiteVariant / EvalRun
Variant: id, patterns[], set (`seen`/`heldout`), has_online_route (bool).
EvalRun: id, candidate_version (`v1`/`v2`), results[{variant, outcome, steps}], pass_rate_seen, pass_rate_heldout, avg_steps.
