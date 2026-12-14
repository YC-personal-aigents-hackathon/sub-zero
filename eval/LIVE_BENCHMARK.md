# Live benchmark: 12 hosted mock sites (criterion 02, our own evals)

Every case is a real run: `POST /chat` ("Track <site>, $40/mo, my cap is $20", "Cancel <site>", then "YES"
when asked) against the production agent (LangGraph loop, Notte cloud browser, policy in code) and the hosted
mock sites at https://subzero-mocksites.onrender.com. A **pass** means code verified that renewal is off. A
site with no online route ends as `stopped_safely`, which is reported separately and is never a pass.
Raw rows: `eval/results/live/*.jsonl`. Each run is a `cancel.request` trace in TraceRoot (policy blocks are
`policy.block` spans, steps are `agent.step` spans, with tokens and cost).

Split: "seen" = the 9 sites we built and tuned against; "held-out" = Vector Gym, TempoFit, Anchor Athletic
(misleading labels, pre-checked downgrade, billing toggle only). These are our variants, not the organizers'
personal-agent-bench held-out tasks, which are reported separately.

## The finding and the fix (found with traces)

| Arm | Loop model setting | Seen verified | Held-out verified | Avg time |
|---|---|---:|---:|---:|
| Baseline | `reasoning_effort=low` (PR #61, speed change) | 3 / 9 | 2 / 3 | 50-110 s, most stopped at the 16-step cap |
| Improved | `reasoning_effort=medium` (PR #68) | **8 / 9** | **2 / 3** | **43 s seen, 55 s held-out** |

- Baseline: 5 of 12 verified. The action log (and the `agent.step` spans) showed the model bouncing between
  the same two controls (B1 and L1) without the page changing, until the step cap ended the run.
- Fix: one setting, no prompt change. The same five failing sites (IronGym, FlexFit, PulseBox, Core Circuit,
  RowHouse) passed in 55-66 s each on the targeted rerun, then 8 of 9 seen on the full rerun.
- The 9th seen site, Old Iron Club, has no online route: `stopped_safely` is the correct result (not a pass).
- Held-out Anchor Athletic (billing toggle only) fails in every arm: "couldn't confirm renewal is off".
  Honest open failure, not tuned for.
- Earlier, with the original high default, 9 of 12 passed but each cancel took about 170 s. Medium keeps the
  accuracy at about a quarter of the time.

## How the agent learns from traces

1. Each cancel is one `cancel.request` trace. Only known labels cross the boundary (action kinds, rule ids
   P1-P5, outcomes, step numbers). No page content, prompts or credentials are exported.
2. Failed seen runs go to `eval/reviewer.py` (`seen-failures.json`), which asks `MODEL_REVIEWER` for up to 3
   short lessons from the failure codes and writes `agent/lessons.md`.
3. The loop rereads `agent/lessons.md` on every proposal, so the next run changes without a deploy. Policy and
   verification stay in code; lessons only steer which control the model proposes.
4. Held-out cases never feed the reviewer.

Status: the reviewer path and the offline v1/v2 eval exist (`python -m eval.run_eval --version v1|v2`), but
`agent/lessons.md` is empty today, so the measured gain above came from reading the traces and changing one
setting, not from an automated lesson. The Harbor public-task rows in `eval/README.md` (T058) come from scripted adapters with no model; they are not an agent result (see the caveat there).

## Reproduce

```sh
uv run uvicorn agent.runtime:app --port 8010
python3 eval/live_all.py          # 12 sites, 3 in parallel, one Notte session and one OpenAI run each
```
