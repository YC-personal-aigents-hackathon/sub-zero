# Demo phones: who can text the agent, and how to check before going on stage

Photon only delivers messages for numbers (or iMessage emails) that were **added to the project**
(each takes a seat), and the agent can only message someone who has **texted it first**. So every
phone in the demo needs both steps below, done ahead of time.

## 1. Add the phone (pick one)

- **The sign-up box** (dashboard "Connect your phone"): posts to `POST /web/pair`. Max 1 per web
  session and `MAX_PAIRINGS` (default 10) per server run. Needs the Photon key's `platforms:write`.
- **By hand:** Photon dashboard (`app.beta.photon.codes`), your project, iMessage page, "Shared line",
  add the number (international format, `+14155550123`) or the Apple ID email you text from.

## 2. The phone texts the Photon number once

The page or dashboard shows the Photon number to text (the "assigned number" for that phone).
Send `Hi`. That is the opt-in; without it the agent's approval request cannot reach the phone.

## 3. Check it worked (do this for every phone)

List who is paired and whether they have opted in. Prints no message text.

```sh
set -a; . ./.env; set +a
for p in imessage whatsapp; do
  echo "== $p"
  curl -s -H "Authorization: Bearer $PHOTON_API_KEY" -H "Photon-Version: 2026-07-01" \
    "https://api.photon.codes/v1/projects/$PHOTON_PROJECT_ID/platforms/$p/assignments" |
  python3 -c "import sys,json
for a in json.load(sys.stdin).get('assignments', []):
    print(a['handle'][:5] + '...', '->', a['assignedPhoneNumber'], '| opt-in:', a['optIn']['state'])"
done
```

Each demo phone should show `opt-in: received`. Anything else means that phone has not texted yet.

## Known limits (verified live)

- Photon's personal WhatsApp is unreleased: text works, images do not. iMessage attachments are
  accepted but never showed up on a phone, so screenshots go out as a link.
- The Apple ID on a phone must be the one that was added; a phone number and an Apple ID email are
  different senders.
- Seats are limited; do not add numbers you do not need. Releasing one frees the seat.
- A phone that texts from an unpaired number gets no reply (nothing is delivered to the agent).

## Day-of checklist

- [ ] Photon listener running: `python -m channels.photon` prints "Photon channel listening."
- [ ] Each demo phone is listed in step 3 with `opt-in: received`
- [ ] Text `Status` from the presenter's phone and get a reply
- [ ] Presenter phone is signed in to iMessage (or WhatsApp) and not in Do Not Disturb
- [ ] Fallback ready: web chat (`/web/chat`) works if a phone does not
