# Subzero Constitution

## Code owns safety and outcomes

Policy decisions, verification and ledger status changes are code, never model output or prompt instructions. Every browser action, including playbook replay, passes through the same policy check. Every block records its rule and proposed action in the action log and trace without exposing secrets.

## Policy rules

- **P1 — Hard spending cap.** Refuse any offer, plan or charge above `Subscription.cap`, even if the user approves it. Only an explicit `update_cap` command changes the cap, and that change is logged. The simulated virtual card limit equals the cap and independently declines over-limit charges.
- **P2 — Paid actions require approval.** Accepting an offer, upgrading or paying requires explicit approval bound to that action or offer. Approval never overrides P1. An unknown button on a payment-looking page defaults to needs-approval.
- **P3 — Final cancellation requires approval.** Pause before the final confirm action. Wait indefinitely with the subscription `cancel-pending` and a durable approval checkpoint. After approval, open a fresh browser session and re-check page state and any relevant price before acting.
- **P4 — Domain allowlist.** Browser actions stay within the subscription's allowed site domain. Code blocks navigation or actions outside it.
- **P5 — Credentials stay private.** Models and traces see vault placeholders only; the browser wrapper substitutes credentials. Never put secrets in prompts, traces, dashboard data or git. Fail the run if a known credential value enters a prompt or span. Service-role and OpenAI keys remain in the agent environment; the dashboard gets the anon key only.

## Verified completion

Mark a subscription `cancelled` only after code reloads the billing page and verifies renewal is off and no renewal date remains. Record evidence in the receipt. No online cancellation route means `stopped_safely`, reported separately from a pass. If a phone number is listed, tell the user and use an available on-site chat or email route.

## Governance

Review changes against these rules and the settled decisions in `AGENTS.md`. Keep interface and decision changes documented with the code, and record completed work in `memory.md`. Public and held-out benchmark results remain separate; lessons must never learn from held-out failures.

**Version**: 1.0.0 | **Ratified**: 2026-12-13 | **Last amended**: 2026-12-13
