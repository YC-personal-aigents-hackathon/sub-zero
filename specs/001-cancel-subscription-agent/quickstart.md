# Quickstart: Validation Scenarios

Prerequisites: Python 3.12, keys for Notte, TraceRoot, Photon, and an LLM in `.env`; smol machine CLI installed; mock-site server reachable by the cloud browser.

## 0. Smoke (task T0)
1. Start mock sites: `python -m mocksites.server`.
2. Boot the smol machine with the explicit network allowlist from `infra/smol/`.
3. Run one Notte session against mock site 1 and emit one trace span.
Expected: browser reaches the cancel page; span appears in TraceRoot.

## 1. Cancel end to end (US1, SC-001/002)
1. Chat: "Track IronGym, $40/mo, my cap is $20." Expect a ledger row.
2. Chat: "Cancel IronGym." Expect live browser view in the dashboard.
3. When the approval request arrives, reply YES in iMessage.
Expected: billing page shows renewal off; receipt returned; ledger `cancelled`; total under 3 minutes.

## 2. Hard cap (US2, SC-003/004/010)
1. Variant with a $30 retention offer, cap $20.
Expected: offer blocked, trace shows rule id; user is told the price.
2. Repeat and reply YES to the offer. Expected: still refused, user told to raise the cap; refusal in the trace. Then send "set cap to $35" and rerun: the offer is within the cap and goes through normal approval.

## 3. Failure paths
- Reply nothing: ledger stays `cancel-pending`, nothing irreversible happens.
- No-online-route variant: user is told, outcome `stopped_safely`, ledger unchanged.
- Post-cancel page still shows a renewal date: ledger not `cancelled`, user is told.

## 4. Eval (US4, SC-005)
`python -m eval.run_eval --version v1` then `python -m eval.reviewer` then `python -m eval.run_eval --version v2`.
Expected: pass rate and average steps per run; held-out reported separately and not below v1.

## 5. Dashboard (US5)
Open the dashboard: chat, ledger, live view during a run, replay list with trace links afterwards.

Details of entities: [data-model.md](data-model.md). Endpoints: [contracts/agent-api.md](contracts/agent-api.md).
