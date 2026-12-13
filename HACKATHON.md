# Personal Agents Hackathon: everything we know

Sources: the kickoff deck PDF (37 pages, "Personal Agents Hackathon, kickoff"), the pasted event text, the pasted challenge/rubric slide, and the Tavily research report. Where sources disagree, the kickoff deck wins because it is the most recent and official.

## 1. Event basics
- **Name:** Personal Agents Hackathon (tagline: "build your own personal agent that pays your bills")
- **Date:** Sunday, Dec 13, 2026, 9:00 to 19:30 PST
- **Venue:** Frontier Tower, 995 Market St, San Francisco
- **Hosts and partners:** Hosted by Notte, smol machines and traceroot. Supported, sponsored and powered by (logos in the deck): Photon, Primitive, OpenAI, BuilderBase, YC event page. Cash prize comes from Photon.
- **Wifi:** network `FrontierTower`, password: ask a host (not stored in the public repo)
- **Help:** open a ticket on BuilderBase, or ask in Discord channel `#personal-agents-hackathon` (questions and help all day)
- **Platform:** teams, codes and submissions all happen on BuilderBase. Log in with the email you applied with. Dashboard: `builderbase.com/track-dashboard/personal-agents-hackathon`
- Also register on the YC event page if you haven't: `events.ycombinator.com/PersonalAgentsHackathon`

## 2. Agenda (PST)
| Time | What |
|---|---|
| 9:00 | Doors, coffee, team finding |
| 10:00 | Kickoff and stack walkthrough |
| 10:07 | Notte talk, Andrea Pinto (6 min) |
| 10:13 | smol machines talk, BinBin He (5 min, presented by Nicky) |
| 10:18 | traceroot talk, Xinwei He (7 min) |
| 10:30 | Hacking starts |
| 13:00 | Lunch |
| **15:45** | **6 held-out benchmark tasks go live** |
| **17:00** | **Code freeze and submissions** |
| 17:00 to 18:30 | Round 1: pitch in your room, top 3 per room advance |
| 18:30 | Live demos: six finalists on stage |
| 19:15 | Judges deliberate, awards and drinks |
| 19:30 | Event ends |

Note: earlier listings said 17:30 code freeze and 17:45 demos. The kickoff deck says 17:00 and 18:30, so use those.

## 3. The challenge
Build a personal agent that does a real chore, live, then reads its own traces and does better next time.
- **Pay a bill:** verify the payee, amount and spending limit. Show the receipt.
- **Cancel a membership:** confirm the subscription and verify that renewal is off.
- **Dispute a charge:** identify the charge and show proof the dispute was filed.
- Set up your own demo environment. **Test accounts and simulated payments only.** Show the agent doing the work live, not a recording.

## 4. The required stack
| Tool | What it is | Docs |
|---|---|---|
| **Notte** | A real browser your agent can drive | `docs.notte.cc` |
| **smol machines** | An isolated microVM to run your agent in | `smolmachines.com/docs` |
| **traceroot** | Traces and evals: record the run, replay it, find what went wrong | `traceroot.ai/docs` |
| **Photon** | Messaging API for agents (iMessage, WhatsApp, Telegram, SMS) | sign up at `app.beta.photon.codes` |
| **Primitive** | Email infrastructure for agents: send mail, receive at managed addresses, run functions on inbound | via BuilderBase Resources |
| **OpenAI** | Models | via BuilderBase dashboard credits |

### traceroot details
- Open source: `github.com/traceroot-ai/traceroot`
- Loop: **Trace** (every LLM call, tool call, cost) then **Detect** (detectors flag bad runs) then **Signals** (recurring problems grouped) then **Verify** (evals on datasets show whether the fix worked).
- Integrations: with Notte `traceroot.ai/docs/integrations/notte`, with smol machines `traceroot.ai/docs/integrations/smol-machines`, MCP server `mcp.traceroot.ai/mcp`, all docs `traceroot.ai/docs`.
- Code examples: "Test all three tools" and "Pay rent in a sandbox".
- **Perk:** 1 month of Pro free. Enter `PERSONALAGENT100` at checkout by Dec 16.

## 5. Judging (each criterion scored 1 to 5, weighted)
| # | Criterion | Weight | What they look for |
|---|---|---|---|
| 01 | Real chore | 30% | The agent finishes a real chore end to end, unaided |
| 02 | Improvement and evaluation | 25% | Measurable gains through agent eval and benchmarking. Score well on personal-agent-bench, spot flaws, or propose new high-quality tasks |
| 03 | Trust and spending limits | 20% | Test accounts or virtual cards, with hard spend limits |
| 04 | Stack and house rules | 15% | Runs inside a smol machine, through a Notte browser, traced with traceroot |
| 05 | Taste and fun | 10% | An agent people would actually want to use: polished, delightful, fun to watch |

The slide also says: "Self-improvement is 25% of your score. Show a fix with your own evals or run personal-agent-bench."

## 6. Benchmark: personal-agent-bench (counts toward criterion 02)
- Repo: `github.com/traceroot-ai/personal-agent-bench`. Optional, but it counts toward self-improvement.
- **14 public tasks plus 6 held-out tasks.** Held-out tasks go live at **15:45 PT**. Report public and held-out scores **separately** for criterion 02.
- New tasks and verified bug reports also count.
- Reference results shown at kickoff: top trusted score 74% (Codex on GPT-6.2 Astra). Same model across six agents: 50 to 68% trusted completion on Claude Sonnet 5.5. "Every agent we tested finished more chores than it finished within the user's rules."
- Setup: Docker, uv, Harbor 0.27, Anthropic API key. Install Harbor with `traceroot-harbor`, set `TRACEROOT_API_KEY`.
```
git clone https://github.com/traceroot-ai/personal-agent-bench
cd personal-agent-bench
make image
harbor run -p tasks -i pay-rent -a claude-code -m anthropic/claude-sonnet-5-5 -k 1 --plugin traceroot
```
Then open Evaluations in traceroot to see the score and trace. You can also connect your own agent.

## 7. Prizes
| Place | Prize |
|---|---|
| 1st | $5,000 OpenAI API credits + $300 cash (from Photon) + office hours with Jon Xu (YC) |
| 2nd | $2,500 OpenAI API credits + $200 cash (from Photon) |
| 3rd | $1,000 OpenAI API credits |

## 8. Builder credits (claim after check-in)
| Credit | Amount | How |
|---|---|---|
| OpenAI API | $100, 100 single-use links, one per person. Choose your API org and redeem by Dec 13. Expires 30 days after redemption | BuilderBase dashboard |
| Primitive | $500 | BuilderBase Resources |
| Photon API | $100 | Sign up at `app.beta.photon.codes` |
| traceroot Pro | 1 month free | Code `PERSONALAGENT100` by Dec 16, or BuilderBase Resources |

## 9. How to submit (by 17:00 on BuilderBase)
1. Your GitHub repo
2. Demo video or live URL (no video required)
3. One line on what your agent does
4. Tools used: Notte, smol machines, traceroot, Photon
5. Your bench score, bug report or new task, if any

Process: Round 1 is a pitch in your room, and the top 3 per room go through. At 18:30 the 6 finalists demo live to everyone. Submit at `builderbase.com/track-dashboard/personal-agents-hackathon`.

There is also a README badge for traceroot (BuilderBase Resources). Add it to the repo README.

## 10. Mentors
- Xinwei He, CEO, traceroot
- BinBin He, CEO, smol machines
- Lucas Giordano, CTO, Notte

## 11. Links
- BuilderBase dashboard: `builderbase.com/track-dashboard/personal-agents-hackathon` (Resources tab has setup guides, credits and codes)
- Docs: `docs.notte.cc`, `smolmachines.com/docs`, `traceroot.ai/docs`
- Benchmark and examples: `github.com/traceroot-ai/personal-agent-bench`, "Test all three tools", "Pay rent in a sandbox"
- Discord: `#personal-agents-hackathon`
- YC event page: `events.ycombinator.com/PersonalAgentsHackathon`

## 12. What this means for Subzero (differences from the PRD to resolve)
1. **Criterion 04 does not list Photon.** It says smol machine, Notte, traceroot. Photon only appears in "Tools used" on the submission form. We still keep Photon in the build (the PRD makes it required), but the 15% is secured by the three core tools.
2. **The held-out tasks are personal-agent-bench tasks, not our mock cancel sites.** The deck shows "pay rent" as the example task, run through Harbor in Docker. Our own mock-site evals are allowed ("show a fix with your own evals"), but running at least one bench task, and reporting public and held-out scores separately, is what scores best on criterion 02. Decide who runs the bench and when.
3. **Prize detail is richer than the first listing,** but it doesn't change the plan.
4. **Code freeze is 17:00, and pitch Round 1 is in your room.** Plan the 90-second pitch for a room, with the live demo for finals.
5. **Spend limits (criterion 03) mention test accounts or virtual cards.** Our mock sites cover test accounts. If cheap, add a simulated virtual card with a hard limit in the policy layer.
