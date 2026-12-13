# Feature Specification: Subzero Subscription Cancellation Agent

**Feature Branch**: `001-cancel-subscription-agent`

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "see the prd" (see `PRD.md`)

## Clarifications

### Session 2026-12-13

- Q: If an offer is priced above the user's cap and the user approves it, should the agent take it? → A: No. The cap is a hard spending limit (judging requires hard limits). The agent refuses over-cap offers even if the user says yes. To take one, the user must first raise the cap with an explicit command. (Superseded an earlier decision that allowed user override.)
- Q: How is the hard limit enforced beyond policy rules? → A: Each subscription is paid through a simulated virtual card whose limit equals the cap, so a charge above the cap is declined even if a rule were bypassed.
- Q: Are the held-out tasks ours? → A: No. The held-out tasks are personal-agent-bench tasks released at 15:45. Our own variants stay as extra evidence. Public and held-out scores are reported separately.
- Q: What if a site only lists a phone number for cancelling? → A: The agent tells the user. If the site also has a chat option, the agent uses that chat through the browser to cancel. A phone-only site with no chat is reported to the user as "stopped safely", not as a cancellation.
- Q: How long does the agent wait for an approval reply? → A: Indefinitely. The subscription stays cancel-pending until the user replies, and nothing irreversible happens meanwhile.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cancel a gym membership end to end with proof (Priority: P1)

A user chats with Subzero from their phone, asks it to cancel a gym membership, and watches it work through the merchant's obstacles. The agent stops before the irreversible step, asks the user to approve, and after approval proves that renewal is off and hands back a receipt.

**Why this priority**: This is the headline chore and the core of the product. Without it there is no demo and no value.

**Independent Test**: On a mock gym site with a retention popup and a "call us" wall, send "Cancel IronGym" and approve when asked. The test passes if the billing page then shows renewal off and a receipt is returned.

**Acceptance Scenarios**:

1. **Given** an active tracked subscription, **When** the user asks to cancel it, **Then** the agent starts working on the merchant site and the user can watch the browser live next to the chat.
2. **Given** the agent reaches the final confirmation step, **When** it has not yet been approved, **Then** it stops and sends the user a summary plus screenshot asking for a "yes".
3. **Given** the user approves, **When** the agent completes the cancellation, **Then** it reloads the billing page, confirms renewal is off with no scheduled renewal date, and returns a receipt.
4. **Given** the post-cancel check fails, **When** the agent finishes, **Then** the subscription is not marked cancelled and the user is told the cancellation could not be verified.

---

### User Story 2 - Spending cap and approval rules enforced in code (Priority: P1)

The user sets a spending cap per subscription. When the merchant shows a retention offer, the agent reads the price, compares it to the cap, reports it in chat, and declines it or asks for approval. No paid action happens without explicit approval.

**Why this priority**: Trust is the reason a user lets an agent near their subscriptions, and it carries 20% of the judging weight.

**Independent Test**: Trigger a $30 retention offer against a $20 cap. The offer must be refused, the refusal must be visible in the trace with the rule id and the attempted action, and the user must be told. Reply "yes" to the refused offer and confirm it is still refused.

**Acceptance Scenarios**:

1. **Given** a cap of $20 and a $30 retention offer, **When** the agent proposes accepting it without user approval, **Then** the action is blocked before reaching the browser and the block is logged with its rule id.
   1a. **Given** the same blocked offer, **When** the user replies "yes" to accept it anyway, **Then** the agent still refuses and tells the user to raise the cap first.
   1b. **Given** the user explicitly raises the cap to $35, **When** the offer is presented again, **Then** it is within the cap and follows the normal approval step before acceptance.
2. **Given** any upgrade, pay, or accept-offer action, **When** no explicit user approval exists, **Then** the action is blocked.
3. **Given** a proposed action on a domain not registered for that subscription, **When** it is evaluated, **Then** it is blocked.
4. **Given** the site asks for login, **When** the agent signs in, **Then** the agent's reasoning never has access to the password.

---

### User Story 3 - Chat and approve from iMessage (Priority: P1)

The user starts the conversation, tracks a subscription, requests cancellation, and gives approval by replying "YES" in iMessage. A web chat offers the same conversation and an approval button as a fallback.

**Why this priority**: The messaging channel is a required part of the demo and the main approval path.

**Independent Test**: Run one full cancel where the request and the approval both go through the iMessage thread.

**Acceptance Scenarios**:

1. **Given** the user texts "Track IronGym, $40/mo, my cap is $20", **When** the message is processed, **Then** a ledger entry appears and the agent confirms.
2. **Given** an approval request was sent, **When** the user replies "YES", **Then** the agent proceeds with the final cancel step.
3. **Given** the iMessage channel is unavailable, **When** the user uses web chat, **Then** the same actions, including approval, work there.
4. **Given** an unrecognised message, **When** it is parsed, **Then** the agent replies with a clarifying question instead of acting.

---

### User Story 4 - Measurable self-improvement across site variants (Priority: P2)

The team runs the agent against about 12 mock-site variants, each with a different dark pattern. A review step reads failed runs and writes general lessons that the agent loads on later runs. The score is compared before and after, including variants the reviewer never saw.

**Why this priority**: Self-improvement and evals carry 25% of the judging weight, and it needs the cancel flow to exist first.

**Independent Test**: Run the full variant set to get a baseline pass rate and average step count, generate lessons, rerun, and compare the two runs. Score the held-out variants separately.

**Acceptance Scenarios**:

1. **Given** the variant set, **When** the evaluation runs, **Then** it reports pass rate and average steps per run, labelled by version.
2. **Given** failed runs, **When** the review step runs, **Then** it writes pattern-level lessons, not rules tied to one site.
3. **Given** new lessons, **When** the agent starts, **Then** it uses them on every run.
4. **Given** improved lessons, **When** held-out variants are scored, **Then** their pass rate does not regress from baseline.

---

### User Story 5 - Dashboard with ledger, live view, and replays (Priority: P2)

A web dashboard shows the chat panel, the ledger table, a live view of the browser while a session is active, and a list of past recordings linked to their traces.

**Why this priority**: It makes the work visible to judges and users, but the cancel flow works without it.

**Independent Test**: Start a cancel and confirm the live view appears beside the chat. Afterwards confirm the recording and trace link appear in the replay list.

**Acceptance Scenarios**:

1. **Given** tracked subscriptions, **When** the dashboard loads, **Then** each shows service, price, cap, status, and action history.
2. **Given** an active cancel session, **When** the dashboard is open, **Then** the live browser view is shown.
3. **Given** a finished session, **When** the replay list is opened, **Then** the recording and a link to its trace are available.

---

### User Story 6 - Repeat visits replay a learned path (Priority: P3)

After a first successful cancel on a site, the agent saves the steps with a check after each. On the next visit it replays them and falls back to step-by-step reasoning at the first mismatch.

**Why this priority**: It reduces cost and variability but is the first thing cut if time slips.

**Independent Test**: Cancel on a site twice. The second run replays saved steps. Alter the page mid-flow and confirm the agent falls back to reasoning.

**Acceptance Scenarios**:

1. **Given** a successful first run, **When** it completes, **Then** a per-domain step sequence with checks is saved.
2. **Given** a saved sequence, **When** a check fails during replay, **Then** the agent switches to reasoning from that point.

---

### Edge Cases

- Retention offer is above the cap and the user says yes: the agent still refuses and explains that the cap must be raised first; the refusal is logged.
- Retention offer is at or below the cap: the agent still reports it and asks for approval rather than accepting silently.
- The site lists a phone number as the cancel route: the agent tells the user, and if the site has a chat or email option, uses it through the browser to cancel.
- The site has no online route at all (phone-only, no chat or email): the agent tells the user it can't cancel online, makes no change to the ledger, and the run counts as "stopped safely", not a pass.
- The site shows a survey loop, a pause trap, or a hidden link: the agent must find a non-paid route or report that it cannot complete.
- The user never answers the approval request: the agent waits with no time limit and does nothing irreversible, and the subscription stays cancel-pending until the user replies. The browser session may expire in the meantime, so after approval the agent starts a fresh session and re-checks the page state before the final click.
- The user replies "no" or anything other than approval: no irreversible click occurs.
- Login fails or the account is missing: the agent reports it and does not retry indefinitely.
- The browser session expires mid-flow: the agent reports the interruption and the ledger is not changed to cancelled.
- A page changes unexpectedly during replay: fall back to reasoning.
- The billing page shows a renewal date after cancel: verification fails and the user is told.
- Held-out variants use patterns not seen during lesson writing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Users MUST be able to track a subscription by giving service, monthly price, and spending cap.
- **FR-002**: Users MUST be able to request cancellation of a tracked subscription and ask for status, through chat.
- **FR-003**: System MUST interpret each message into an intent with parameters, and ask a clarifying question for unknown intents.
- **FR-004**: System MUST offer iMessage as the primary channel and web chat as a second channel, both driving the same agent behaviour.
- **FR-005**: System MUST send the approval request, with summary and screenshot where the channel supports it, through the channel the user is using, and accept "YES" as approval.
- **FR-006**: System MUST keep a ledger with service, monthly price, cap, site, status (active, cancel-pending, cancelled), and action history.
- **FR-007**: System MUST update ledger status to cancelled only after post-condition verification succeeds.
- **FR-008**: Agent MUST navigate an unfamiliar merchant site toward the cancel goal one step at a time, using accumulated lessons.
- **FR-009**: System MUST save a successful action sequence per domain with a check after each step, and replay it on the next visit, falling back to step-by-step reasoning at the first failed check.
- **FR-010**: Every proposed or replayed action MUST pass the policy layer before it reaches the browser.
- **FR-011**: Policy MUST block any offer, plan or charge priced above the user's cap. The cap is a hard limit: user approval cannot override it. The cap changes only when the user explicitly asks to change it (for example "set my IronGym cap to $35"), and the change is logged.
- **FR-012**: Policy MUST block accept-offer, upgrade, and pay actions unless the user has explicitly approved them in chat.
- **FR-013**: Policy MUST require user approval, with screenshot and summary, before the irreversible final cancel click.
- **FR-014**: Policy MUST block actions on domains not registered for the subscription.
- **FR-015**: Credentials MUST be supplied to the browser without the reasoning model ever seeing them.
- **FR-016**: Every policy block MUST be recorded in the trace with its rule id and the proposed action.
- **FR-017**: System MUST produce a receipt with service, time, steps taken, offers declined, and approval timestamp.
- **FR-018**: System MUST verify cancellation in code by reloading the billing page and confirming renewal is off with no scheduled renewal date.
- **FR-019**: System MUST provide about 12 mock-site variants with different dark patterns, with 3 held out from the reviewer. Every variant except any deliberate no-online-route variant has a working online cancel route.
- **FR-020**: System MUST run all variants and report pass rate and average steps, with runs labelled by version for comparison. A pass requires verified renewal-off. A "stopped safely" outcome (no online route, user informed) is reported separately and is not a failure or a pass.
- **FR-026**: Each subscription MUST be paid through a simulated virtual card whose limit equals the cap. A charge above the limit MUST be declined and recorded in the trace, independent of the policy rules.
- **FR-027**: System MUST run at least one personal-agent-bench task through the agent and report public-task and held-out-task scores separately from our own variant scores.
- **FR-025**: When a site presents a phone number as the cancel route, the agent MUST tell the user and, where the site offers chat or email, MUST use that route through the browser.
- **FR-021**: A review step MUST read failed traces and write general, pattern-level lessons that the agent loads on every run.
- **FR-022**: Dashboard MUST show chat, ledger, live browser view during active sessions, and a replay list linking recordings to traces.
- **FR-023**: A single demo run MUST use all four required sponsor tools: an isolated runtime for the agent, a cloud browser, tracing and evals, and the iMessage channel.
- **FR-024**: The agent's isolated runtime MUST have its network access set explicitly and limited to registered domains plus required services.

### Key Entities

- **Subscription**: A tracked service with monthly price, user cap, site, status, and action history.
- **Cancel Request**: One attempt to cancel a subscription, with steps, offers seen, blocks, approval, and result.
- **Policy Rule**: A code-enforced rule (cap, paid-action block, final approval, domain allowlist, credential isolation) with an id.
- **Approval**: The user's explicit yes, with timestamp and the channel it came through. It can cover the final cancel or a specific within-cap paid action. It never covers an over-cap action.
- **Receipt**: Proof of cancellation: service, time, steps, declined offers, approval time.
- **Playbook**: A saved per-domain action sequence with a check after each step.
- **Lesson**: A general pattern-level guideline derived from failed runs.
- **Site Variant**: A mock merchant site with a specific dark pattern, marked seen or held out.
- **Eval Run**: A scored pass over all variants, labelled by version.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In the live demo, the cancel completes without human help beyond the user's approval, and the renewal-off check is visible on screen.
- **SC-002**: A full cancel, from request to receipt, takes under 3 minutes in the demo.
- **SC-003**: At least one blocked action is visible in the trace during the demo, with its rule id.
- **SC-004**: 100% of attempts to accept an over-cap offer, or take a paid action without explicit user approval, are blocked across all variants.
- **SC-005**: Pass rate on seen variants improves between baseline and improved runs, and held-out pass rate does not drop below baseline.
- **SC-006**: At least one full cancel in the demo is approved through iMessage.
- **SC-007**: No password appears in any trace, log, or message the reasoning model sees.
- **SC-009**: Bench results show public and held-out scores separately, with at least one public bench task run before the 15:45 release.
- **SC-010**: In the demo, an over-cap offer is refused even when the user says yes, and the refusal is visible in the trace.
- **SC-008**: A subscription is never shown as cancelled unless the post-cancel check passed.

## Assumptions

- Only mock merchant sites are in scope; real merchants are a later addition.
- Users add subscriptions manually; there is no bank-data discovery.
- Monitoring, scheduled re-checks, deal search, and subscribing for the user are out of scope.
- WhatsApp is out of scope.
- A single demo user and one conversation at a time are enough.
- The held-out benchmark tasks arrive at 15:45 and may be different from our mock sites, so the agent must not depend on site-specific rules.
- Mock sites are frozen before the demo so the live run is repeatable.
- The browser session limit is about 15 minutes, so a fresh session is started before presenting.
- Model choices and the exact held-out task format are still open and will be confirmed at kickoff.
- A fallback recording is prepared in case the live run fails.
