# Tests: how to run them and what each one proves

The default suite needs no API keys or remote services. Most tests use fakes and in-memory stores; the browser integration tests launch Notte's local browser against the local fixtures and mock site.

## Run

```sh
export PYTHON_DOTENV_DISABLED=1 TRACEROOT_ENABLED=false   # once per terminal

uv sync --frozen
uv run patchright install chromium                     # once, for local-browser integration tests
uv run pytest -q                                    # everything
uv run pytest -q tests/unit                         # one folder: unit | integration | contract
uv run pytest -q tests/unit/test_intent.py          # one file
uv run pytest -q tests/unit/test_intent.py::test_cancel   # one test
uv run pytest -q -k "cap"                           # every test whose name contains "cap"
uv run pytest -q -x                                 # stop at the first failure
uv run pytest -v tests/integration/test_offer_guardrail.py   # -v lists each test and PASSED/FAILED
uv run pytest -s tests/integration/test_cancel_irongym.py    # -s shows print() output
uv run pytest --collect-only -q                     # list every test without running it
```

A failing test prints the assertion and the values on both sides; read the lines starting with `E`.

## What each file proves

| File | Proves |
|---|---|
| `unit/test_intent.py` | Messages become track / cancel / status / update_cap / unknown. A cap change only happens on an explicit command; negations, quotes, "yes" and model guesses never change it. |
| `unit/test_track.py` | "Track IronGym, $40/mo, my cap is $20" creates one subscription; missing price or cap is asked for; duplicates and silly amounts are refused. |
| `unit/test_policy.py`, `unit/test_virtual_card.py` | The hard cap (P1) cannot be overridden, approvals are bound to one offer and cannot be reused, wrong domains are blocked (P4), final cancel needs approval (P3), and the virtual card refuses charges above its cap. |
| `unit/test_approval.py`, `unit/test_loop_cases.py`, `integration/test_loop.py` | Approval waits indefinitely, resumes in a fresh session, re-checks the page and cap before the click, and failed clicks cannot be reported as verified. |
| `unit/test_verify.py` | Renewal off counts as a pass only if there is no renewal date; parser or reload failure is not a pass. |
| `unit/test_credential_leak.py`, `test_trace.py` | Credentials and message text never reach logs or traces (P5). |
| `unit/test_channels.py`, `test_router.py` | Photon and web adapters: ignore non-text and duplicates, never rerun the agent on a failed send, one session per web visitor, route by user id. |
| `unit/test_browser_text.py`, `unit/test_config.py` | Browser instructions resolve to current page elements and vault credentials are included in leak detection. |
| `unit/test_run_eval.py`, `unit/test_loop_cases.py` | Eval harness keeps seen and held-out results separate and counts safe stops separately. |
| `unit/test_bench_setup.py`, `unit/test_bench_results.py` | Harbor setup stays pinned and existing work is preserved; grades are accepted only when the job, task, independent verifier and reward agree. |
| `unit/test_reviewer.py`, `integration/test_lessons.py` | The lessons reviewer reads failed seen cases only and rejects site-specific or element-specific lessons. |
| `integration/test_loop.py` | The real cancel loop with scripted dependencies: approval, decline, hard cap, no online route, failed click and verification failure. |
| `integration/test_browser_local.py` | Notte's local browser reads pages, finds below-fold elements, handles forms and popups, and refuses invalid actions. Requires Chromium. |
| `integration/test_irongym_browser.py`, `integration/test_loop_irongym.py` | Full IronGym cancellation through the local browser; the real graph asks for P3 approval and blocks the over-cap offer. Requires Chromium. |
| `integration/test_mocksite_irongym.py` | The FastAPI mock site login, offer, cancellation and truth API over HTTP; admin tokens work in headers only. |
| `integration/test_cancel_irongym.py` | Whole story through the real API: track, cancel, reply YES in chat, verified, receipt, ledger `cancelled`, channel recorded. |
| `integration/test_offer_guardrail.py` | $30 offer at a $20 cap is refused (shown in ActionLog and events); "yes" cannot override; "Set my IronGym cap to $35" is logged; then the offer goes through approval. |
| `contract/test_api.py`, `contract/test_agent_api.py` | `/chat`, `/approve`, `/ledger`, `/requests/{id}` and response shapes/error codes against `contracts/agent-api.md`. |

## For the eval and TraceRoot work (cliu78)

These are code tests with scripted fakes. They are not agent runs and are not training data, but they do give you ready-made scenarios:

- The scripted pages in `integration/test_cancel_irongym.py` and `test_offer_guardrail.py` are the shapes of the two headline stories (clean cancel, over-cap retention offer). Reuse them as seen-variant ideas.
- Every blocked or approved action writes an ActionLog row and an `events` row, so these runs are a quick way to check your trace spans appear (rule id on blocks, cap-change event).
- Lessons must stay general, with no site-specific rules, and the reviewer reads only failed seen-variant traces, never held-out (`AGENTS.md`). Do not feed these test scripts into held-out evaluation.
- A good first check once the real browser lands: run the same two stories live and compare the real trace with what these tests assert.

## Not covered yet (needs the real setup)

Real Notte browser, real Supabase and Postgres checkpointer, real model output, and the full phone-to-site-and-back run (T035, T052). The Photon channel was tested live by hand only.
