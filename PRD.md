# Subzero: PRD

Personal Agents Hackathon, SF, Sun Dec 13 2026. Submit on BuilderBase by 17:00, held-out tasks arrive 15:45.
Team of 4. Build window is about 5 hours.

Event details (agenda, judging, benchmark, credits, submission): see [HACKATHON.md](HACKATHON.md).

## 1. One-liner
Subzero is a subscription agent you chat with. It cancels what you don't want, and it only acts within a spending cap and approval rules you set, enforced in code and visible in the trace.

## 2. Headline chore (what must work live)
**Cancel a gym membership end to end, on a mock site, and verify renewal is off.**
Deal-finding is a lightweight step inside the cancel flow: when the site shows a retention offer ("50% off, stay!"), the agent reads the price, compares it to the user's cap, reports it in chat, and declines or asks for approval.

## 3. Goals and non-goals
Goals:
- G1. Complete the cancel chore live, without help, with proof (billing page shows renewal off, receipt shown).
- G2. Enforce trust rules in code and show blocked actions in the TraceRoot trace.
- G3. Show measurable improvement: baseline vs. improved pass rate, including 3 variants the reviewer never saw.
- G4. Use all four sponsor tools in one replayable run: **smol machines** (isolated runtime), **Notte** (browser), **TraceRoot** (traces and evals), **Photon** (the user's chat channel and approval messages). Photon is required, not optional.

Non-goals (roadmap, not built):
- Real merchant sites (mock only; site adapters make real sites addable later).
- Monitoring and scheduled deal re-checks.
- A standalone deal-search step (coupon-hunting, competitor price comparison).
- Subscribing on the user's behalf.
- Auto-discovery of subscriptions from bank data. The user adds them manually.
- WhatsApp. Channels are Photon iMessage (primary) and web chat (fallback and dashboard).

## 4. Primary user and demo story
User: someone paying for a subscription they want to drop (gym) who doesn't trust an agent with their card.

Demo (about 3 minutes):
1. User in chat: "Track IronGym, $40/mo, my cap is $20." Ledger entry appears.
2. User: "Cancel IronGym." Live browser view opens next to the chat.
3. Agent hits the retention popup ($30 offer, above the cap). Policy layer blocks "accept offer" and logs it.
4. Agent finds the "call us" wall, takes the email/chat route, reaches the final confirm, and stops.
5. Agent sends the approval request through Photon to the user's phone (summary plus screenshot). The user replies "YES" in iMessage. The web button is the fallback.
6. User approves. Agent reloads billing, shows "renewal: off", and returns a receipt.
7. Show the TraceRoot trace (blocked action visible), then the eval slide: baseline vs. improved vs. held-out.

## 5. Functional requirements

### 5.1 Chat and intent
- FR1. Chat accepts: track a subscription (service, price, cap), cancel a subscription, show status.
- FR2. An LLM parses the message into an intent plus parameters. Unknown intents get a clarifying reply.
- FR3. Photon iMessage is the primary channel: the user starts the chat there, and the approval request ("Cancel IronGym? Reply YES") goes out and comes back through Photon. The web chat is a second adapter and the fallback. Both call one agent API.
- FR3a. The demo must show at least one full cancel where the approval is given through Photon.

### 5.2 Ledger
- FR4. Supabase (Postgres) ledger: service, monthly price, cap, site adapter, status (active / cancel-pending / cancelled), history of actions.
- FR5. Status updates only after post-condition verification (see FR12).

### 5.3 Agent (hybrid)
- FR6. First visit to a site: LLM-driven loop. At each step the model sees the page (Notte observe/act) plus the goal plus `lessons.md`, and proposes the next action.
- FR7. On success, save the action sequence as a per-domain playbook with a post-step check ("expect text 'Are you sure?'").
- FR8. Next visit: replay the playbook, run the check after each step, and fall back to the LLM loop on the first mismatch.
- FR9. Every proposed or replayed action goes through the policy layer before it reaches the browser.

### 5.4 Policy layer (code, not prompt)
- P1. Spending cap: never accept any offer or plan priced above the user's cap.
- P2. Paid actions blocked by default: no "accept offer", "upgrade" or "pay" click without explicit approval in chat.
- P3. Final cancel requires approval: agent shows screenshot plus summary and waits for "yes" before the irreversible click.
- P4. Domain allowlist: actions only on domains registered for that subscription.
- P5. Credentials via Notte vault placeholders: the model never sees passwords.
- FR10. Every block is recorded as a TraceRoot span with the rule id and the proposed action.

### 5.5 Verification
- FR11. Agent produces a receipt: service, time, steps taken, offers declined, approval timestamp.
- FR12. Post-condition checked in code, not by the model: reload billing page, assert "renewal: off" / "cancelled" text is present and no renewal date is scheduled.

### 5.6 Self-improvement and eval
- FR13. About 12 mock-site variants with different dark patterns (popup, call-only, survey loop, pause trap, email-only, hidden link, and others). 3 are held out from the reviewer.
- FR14. Eval script runs all variants and reports pass rate and average steps.
- FR15. Reviewer reads failed TraceRoot traces and writes general, pattern-level lessons to `lessons.md` (not per-site rules).
- FR16. The agent loads `lessons.md` on every run. Eval is rerun to get the improved score. The held-out set is scored separately.
- FR17. Compare runs using TraceRoot eval runs labelled `v1` and `v2` (`candidate_version`).

### 5.7 Web dashboard
- FR18. Chat panel.
- FR19. Ledger table.
- FR20. Live browser view (Notte `viewer_url` iframe, valid only while the session is active).
- FR21. Replay list (Notte MP4 recordings, link to the TraceRoot trace).

## 6. Architecture
```
Web chat ─┐
          ├─► Agent API (runs inside a smol machine)
Photon ───┘     ├─ intent parser (LLM, MODEL_REVIEWER)
                ├─ policy layer (code)
├─ ledger (Supabase Postgres)
                ├─ loop: LLM-driven, or playbook replay (MODEL_LOOP)
                ├─ Notte session (act/observe, CDP) ──► mock sites (adapters)
                └─ TraceRoot spans on every step and every block
Reviewer job: failed traces ─► lessons.md ─► loaded next run
```
Notes:
- Notte hosted agent APIs were removed in 1.10. Use session plus `act()`/`execute()`.
- The browser is Notte's cloud browser. The agent process runs in the smol machine and connects over CDP. This composition is inferred from the docs, not an official reference.
- smol cloud networking defaults to open. Set `network.mode` and `resources` explicitly.
- Site adapters share one interface so real sites can be added later.
- Stack: Python and LangGraph for the agent, OpenAI models, Supabase for the database, Next.js for the dashboard. Models are config values (`MODEL_LOOP`, `MODEL_REVIEWER`). The exact OpenAI model ids are an open item.

### Tool roles (all four required in the demo run)
| Tool | Role in Subzero | Visible in demo as |
|---|---|---|
| **smol machines** | Runs the agent process in an isolated microVM with an explicit network mode | Machine boot, egress limited to allowlisted domains |
| **Notte** | Drives the browser through the mock site, vault for credentials, live viewer, MP4 recordings | Live browser panel and replay |
| **TraceRoot** | Traces every step and every policy block, cost span per session, eval runs v1 and v2 | Trace with a blocked action, baseline vs. improved comparison |
| **Photon** | User's chat channel: request in, approval request out, "YES" back in | iMessage thread on a phone or Mac on stage |

## 7. Rubric mapping
| Criterion | Weight | How Subzero scores |
|---|---|---|
| Real chore end to end, live | 30% | Cancel on mock site with renewal-off verification |
| Self-improvement and evals | 25% | Baseline vs. improved pass rate plus 3 held-out variants |
| Trust and spending limits | 20% | 5 code-enforced rules, blocks visible in trace |
| Stack and house rules | 15% | smol machines plus Notte plus TraceRoot in one replayable run, with Photon as the chat and approval channel |
| Taste and fun | 10% | iMessage conversation, live view next to chat, approval from your phone |

## 8. Team split
| Person | Owns |
|---|---|
| A | Agent core: loop, playbook replay, policy layer, approval flow, verification |
| B | Mock sites and variants (12 plus 3 held-out), smol machine setup |
| C | Photon channel first (start now), then web chat, ledger, dashboard, TraceRoot wiring, eval harness, reviewer |

## 9. Timeline (today)
- 11:45 to 12:30: one Notte session clicks through mock site 1. Smol machine boots with network mode set.
- by 12:30: Photon round trip works (message in, reply out) against a stub agent.
- by 13:30: "cancel IronGym" works end to end through Photon, with the policy layer on. Web chat is the fallback.
- by 14:30: traced run inside smol machine, verification step, receipt, hybrid playbook.
- by 15:45: 12 variants, eval baseline, reviewer writes `lessons.md`, improved score. Freeze prompts.
- 15:45 to 16:30: run the held-out tasks. Fix only general failures.
- 16:30 to 17:00: record a fallback MP4, rehearse the 90-second script, submit.

## 10. Cut order if time slips
1. Replay polish on the dashboard
2. Hybrid playbook replay (fall back to LLM-only loop)
3. Extra mock-site variants beyond the minimum 8 (5 seen, 3 held out)
Never cut: the cancel flow, the policy layer, the verification step, the eval and lessons loop, and all four tools (smol machines, Notte, TraceRoot, Photon). Photon is required, so it gets a start-early slot instead of being a stretch goal.

## 11. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Agent fails on stage | Frozen mock sites, post-conditions checked in code, rehearsed fallback MP4 |
| Notte free tier caps sessions at 15 minutes | Fresh session right before presenting |
| TraceRoot detectors take about a minute | Pre-run the failing and improved traces, show side by side |
| Photon access or setup is slow | Required tool, so start it in the first hour: person C gets a "hello" message round trip working by 12:30, ask the Photon team for help at kickoff. Web chat stays as the fallback channel for the agent API, but the demo must still show Photon |
| Lessons overfit to seen sites | 3 hidden held-out variants, pattern-level lessons only |
| Overclaiming autonomy | Approval gate is a visible feature, not a disclaimer |

## 12. Open items
- Ask an organizer at kickoff: what format do the 14 public and 6 held-out tasks use? Build mock sites to match if given.
- Model names and credits (OpenAI "GPT Luna" was mentioned but is unverified): confirm in the tools guide.
- Photon (required): confirm at kickoff how to get iMessage access for the demo, whether it supports image attachments for the approval screenshot, and what the inbound reply webhook looks like.
- Judge listings conflict (code freeze 17:00 vs. 17:30, finalist round): plan for 17:00.

## 13. Success metrics
- Live cancel completes unaided with a visible renewal-off check.
- At least one policy block shown in the trace during the demo.
- Pass rate improves from baseline to improved on seen variants, and does not regress on the 3 held-out ones.
