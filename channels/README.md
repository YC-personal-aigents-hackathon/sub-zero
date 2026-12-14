# Channels: run order and demo script

Two ways to talk to the agent, both calling the same `POST /chat`:

| Channel | Code | In | Out |
|---|---|---|---|
| Photon (iMessage line; WhatsApp works too) | `channels/photon.py` | Socket.IO from Photon, no public URL needed | `channels.photon.send` |
| Web chat | `channels/web.py` | `POST /web/chat` with a session token | polled from `GET /web/messages` |

`channels/router.py` is the single `send(user_id, text, image_ref)` the agent uses; `web-...` ids go to web, everything else to Photon.

## Run order (rehearsal and demo)

Each in its own terminal, from the repo root, with `.env` filled in (`uv run python -m agent.config` lists missing keys).

1. Mock sites: `python -m mocksites.server` (sumanthvelagala). The host in `MOCKSITE_URL` must be the host the browser opens, because tracking stores it as the allowed domain (policy P4).
2. Agent API: `uvicorn agent.api:app` (needs the real dependency setup from shyam-1905, otherwise a cancel returns 503).
3. Photon listener: `python -m channels.photon` (needs `PHOTON_API_KEY`, `PHOTON_PROJECT_ID`, `AGENT_API_URL`). Wait for "Photon channel listening."
4. Dashboard (cliu78).

Photon notes:
- The agent can only message someone who has messaged it first. Text the Photon line once before any approval request is expected.
- The listener stores its event cursor and any replies waiting for delivery in `.photon_cursor` (override with `PHOTON_CURSOR_FILE`). Persist that file across restarts; it contains reply text and is created with owner-only permissions.
- The iMessage line needs your sender number or Apple ID email added under the project's iMessage page in the Photon dashboard (`app.beta.photon.codes`). Personal WhatsApp is unreleased at Photon: text works, attachments do not.
- Screenshots go out as a link in the text. Pass a public URL as `image_ref`.
- Replies are never threaded (threaded iMessage replies failed in testing).

## Demo script (phone rehearsal, T035)

Send these from the paired phone, in order. Expected replies are what the contract says.

| # | You send | The agent should reply |
|---|---|---|
| 1 | `Track IronGym, $40/mo, my cap is $20` | `Tracking IronGym: $40.00/mo, spending cap $20.00. Say "Cancel IronGym" any time.` |
| 2 | `Status` | the ledger with IronGym `active` |
| 3 | `Cancel IronGym` | `Cancel IronGym? <summary>. Reply YES.` plus a screenshot link |
| 4 | `YES` | confirmation with the receipt; renewal verified off; ledger `cancelled` |

Hard-cap variant (site with a $30 retention offer):

| # | You send | The agent should reply |
|---|---|---|
| 1 | `Track IronGym, $40/mo, my cap is $20` then `Cancel IronGym` | `IronGym offers $30/mo, above your $20 cap, so I declined it. Say 'set cap to $35' if you want me to consider it.` |
| 2 | `YES` | nothing changes; the refusal stands |
| 3 | `Set my IronGym cap to $35` then `Cancel IronGym` | the offer now asks for approval: `... Reply YES.` |

Failure checks: reply nothing (ledger stays `cancel-pending`); send `hello` (a clarifying question, no action); send a message from a number you never paired (no reply, nothing happens).

Record the result of the real run (date, channel, what worked) at the end of `specs/001-cancel-subscription-agent/quickstart.md` under scenario 1.

## Deal alerts

The API checks for cheaper monthly offers on active subscriptions every 24 hours by default.
It polls every 10 minutes and checks up to five subscriptions per pass, oldest checks first.
Change those defaults with `DEALS_INTERVAL_HOURS` and `DEALS_MAX_PER_RUN`. Set
`DEALS_MONITOR=off` to disable scheduled and manual checks. Apply Supabase migration
`0004_deal_monitor.sql` before running the feature.

Chat `stop deal alerts` or `start deal alerts` to change the preference for your tracked
subscriptions. Alerts go through Photon or the session-based web outbox at `GET /web/messages`.
A deal alert is informational. Switching plans requires the user to arrange the new subscription.
The monitor records each result before it sends, so a delivery failure can drop that alert.

For the demo, call `POST /monitor/deals/run` with no body or with
`{"subscription_id":"<uuid>"}`. The response contains `checked`, `notified`, and `skipped`.
Manual checks still require an hour between searches on any subscription. The endpoint accepts
one call every 30 seconds across callers and API workers and returns 429 during that window.
