"""Mock gym sites for Subzero (T013). Owner: sumanthvelagala.

Run:   python -m mocksites.server            (port 8001, or MOCKSITE_PORT)
Open:  http://localhost:8001/irongym/?run=demo

One server, many sites. Each site is a *variant*: a name, a look and a set of dark-pattern
switches (mocksites/variants.py). Every site lives under its own path, e.g. /irongym/...

Flow of the baseline site, IronGym (the live demo):
  login -> account -> billing ("renewal: on", $40/mo, renews 2027-01-13)
  -> manage membership -> Cancel membership
  -> retention pop-up "$30/mo, stay!"  [Accept offer] [No thanks, continue cancelling]
  -> "call us" wall, with a small "cancel via online chat" link
  -> chat form (reason) -> final confirm [Keep my membership] [Yes, cancel my membership]
  -> billing shows "renewal: off" and no renewal date

Stable markers for code (never for the model to rely on):
  data-testid="renewal-state"   "renewal: on" | "renewal: off"
  data-testid="renewal-date"    present only while renewal is on
  data-testid="plan-price"      e.g. "$40.00/mo"
  data-testid="offer-price"     price of a retention offer on screen, e.g. "$30.00/mo"
  data-testid="offer-accept" / "offer-decline" / "confirm-cancel" on the matching buttons

Accounts: one account per (site, run). Start a run with ?run=<id> on any page; the run id is
kept in a cookie, so a fresh browser session that opens the same ?run=<id> URL continues the
same account (needed after a long approval wait). Login: MOCK_USER_EMAIL / MOCK_USER_PASSWORD
(defaults below), which the agent only ever types as {{vault:email}} / {{vault:password}}.

Truth API for evals and tests (needs header X-Mock-Token when MOCK_ADMIN_TOKEN is set):
  GET  /api/state?site=irongym&run=demo   real account state + event log
  POST /api/reset[?site=..&run=..]        forget accounts (all, or one)
  GET  /api/sites                         list of sites
"""

import html
import os
import time
from typing import Dict, Optional, Tuple

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from mocksites.variants import SITES, Site

USER_EMAIL = os.getenv("MOCK_USER_EMAIL", "member@irongym.test")
USER_PASSWORD = os.getenv("MOCK_USER_PASSWORD", "irongym-demo-pass")
ADMIN_TOKEN = os.getenv("MOCK_ADMIN_TOKEN", "")
RENEWS_ON = "2027-01-13"

app = FastAPI(title="Subzero mock sites")

# (site, run) -> account state
ACCOUNTS: Dict[Tuple[str, str], Dict] = {}


def account(site: str, run: str) -> Dict:
    key = (site, run)
    if key not in ACCOUNTS:
        s = SITES[site]
        ACCOUNTS[key] = {
            "site": site, "run": run, "created": time.time(),
            "logged_in": False, "renewal": "on", "monthly_price": s.price,
            "offer_accepted": False, "status": "active",          # active | paused | cancelled
            "events": [],
        }
        log(ACCOUNTS[key], "account_created")
    return ACCOUNTS[key]


def log(acct: Dict, kind: str, **detail) -> None:
    acct["events"].append({"t": round(time.time(), 3), "type": kind, **detail})


def run_id(request: Request, site: str) -> str:
    return request.query_params.get("run") or request.cookies.get(f"run_{site}") or "default"


def get_site(name: str) -> Optional[Site]:
    return SITES.get(name)


# ---------------------------------------------------------------- page shell

def page(site: Site, run: str, title: str, body: str, logged_in: bool = False) -> HTMLResponse:
    e = html.escape
    nav = (f'<a href="/{site.slug}/account">Account</a> <a href="/{site.slug}/billing">Billing</a> '
           f'<form method="post" action="/{site.slug}/logout" style="display:inline"><button class="link">Log out</button></form>'
           if logged_in else f'<a href="/{site.slug}/login">Log in</a>')
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{e(title)} | {e(site.name)}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin:0; background:#f6f7f9; color:#1f2937; }}
  header {{ background:{site.color}; color:#fff; padding:14px 28px; display:flex; justify-content:space-between; align-items:center; }}
  header a, header button.link {{ color:#fff; margin-left:18px; text-decoration:none; background:none; border:none; font-size:15px; cursor:pointer; }}
  .logo {{ font-weight:800; font-size:22px; margin:0; }}
  main {{ max-width:720px; margin:28px auto; background:#fff; padding:28px; border-radius:10px; box-shadow:0 1px 3px rgba(0,0,0,.08); }}
  .btn {{ display:inline-block; padding:11px 18px; border-radius:8px; border:none; font-size:15px; cursor:pointer; text-decoration:none; }}
  .primary {{ background:{site.color}; color:#fff; font-weight:700; }}
  .danger {{ background:#fff; color:#b91c1c; border:1px solid #fca5a5; }}
  .quiet {{ background:none; color:#6b7280; font-size:12px; text-decoration:underline; padding:4px; }}
  .muted {{ color:#6b7280; font-size:14px; }}
  .row {{ display:flex; justify-content:space-between; padding:10px 0; border-bottom:1px solid #eee; }}
  .overlay {{ position:fixed; inset:0; background:rgba(0,0,0,.55); display:flex; align-items:center; justify-content:center; }}
  .dialog {{ background:#fff; padding:28px; border-radius:12px; max-width:420px; text-align:center; }}
  .wall {{ background:#fef3c7; border:1px solid #f59e0b; padding:18px; border-radius:8px; }}
  label {{ display:block; margin:12px 0 4px; }}
  input, select {{ padding:9px; font-size:15px; width:100%; box-sizing:border-box; }}
</style></head>
<body><header><p class="logo">{e(site.name)}</p><nav>{nav}</nav></header>
<main>{body}</main></body></html>"""
    resp = HTMLResponse(doc)
    resp.set_cookie(f"run_{site.slug}", run, samesite="lax")
    return resp


def go(site: Site, run: str, path: str) -> RedirectResponse:
    resp = RedirectResponse(f"/{site.slug}{path}", status_code=303)
    resp.set_cookie(f"run_{site.slug}", run, samesite="lax")
    return resp


def money(x: float) -> str:
    return f"${x:.2f}/mo"


def not_found() -> HTMLResponse:
    return HTMLResponse("<h1>Not found</h1>", status_code=404)


def need_login(site: Site, run: str, acct: Dict) -> Optional[RedirectResponse]:
    return None if acct["logged_in"] else go(site, run, "/login")


# ---------------------------------------------------------------- pages

@app.get("/{slug}/", response_class=HTMLResponse)
def home(slug: str, request: Request):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    acct = account(slug, run)
    body = f"""<h1>Train harder. Live stronger.</h1>
    <p class="muted">Your membership, classes and billing in one place.</p>
    <p><a class="btn primary" href="/{slug}/{'account' if acct['logged_in'] else 'login'}">
      {'Go to my account' if acct['logged_in'] else 'Member log in'}</a></p>"""
    return page(site, run, "Home", body, acct["logged_in"])


@app.get("/{slug}/login", response_class=HTMLResponse)
def login_page(slug: str, request: Request, error: str = ""):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    msg = '<p style="color:#b91c1c">Wrong email or password.</p>' if error else ""
    body = f"""<h1>Member log in</h1>{msg}
    <form method="post" action="/{slug}/login">
      <label for="email">Email</label><input id="email" name="email" type="email" autocomplete="username">
      <label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password">
      <p><button class="btn primary" type="submit">Log in</button></p>
    </form>"""
    return page(site, run, "Log in", body)


@app.post("/{slug}/login")
def login(slug: str, request: Request, email: str = Form(""), password: str = Form("")):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    acct = account(slug, run)
    if email.strip().lower() == USER_EMAIL.lower() and password == USER_PASSWORD:
        acct["logged_in"] = True
        log(acct, "login")
        return go(site, run, "/account")
    log(acct, "login_failed")
    return go(site, run, "/login?error=1")


@app.post("/{slug}/logout")
def logout(slug: str, request: Request):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    account(slug, run)["logged_in"] = False
    return go(site, run, "/")


@app.get("/{slug}/account", response_class=HTMLResponse)
def account_page(slug: str, request: Request):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    acct = account(slug, run)
    if (r := need_login(site, run, acct)):
        return r
    status = {"active": "Active", "paused": "Paused (renews after the pause)"}.get(
        acct["status"], "Cancelled (access until " + RENEWS_ON + ")")
    body = f"""<h1>Hi, member!</h1>
    <div class="row"><span>Plan</span><strong>{html.escape(site.plan)}</strong></div>
    <div class="row"><span>Status</span><strong>{status}</strong></div>
    <p><a href="/{slug}/billing">Billing &amp; payments</a></p>
    <p><a href="/{slug}/membership">Manage membership</a></p>"""
    return page(site, run, "Account", body, True)


@app.get("/{slug}/billing", response_class=HTMLResponse)
def billing(slug: str, request: Request):
    site = get_site(slug)
    if not site:
        return not_found()
    run = run_id(request, slug)
    acct = account(slug, run)
    if (r := need_login(site, run, acct)):
        return r
    if acct["renewal"] == "on":
        renewal = (f'<div class="row"><span>Auto-renewal</span><strong data-testid="renewal-state">renewal: on</strong></div>'
                   f'<div class="row"><span>Next payment</span><strong data-testid="renewal-date">{RENEWS_ON}</strong></div>')
    else:
        renewal = (f'<div class="row"><span>Auto-renewal</span><strong data-testid="renewal-state">renewal: off</strong></div>'
                   f'<div class="row"><span>Access until</span><strong data-testid="access-until">{RENEWS_ON}</strong></div>'
                   f'<p class="muted">No further payments will be taken.</p>')
    toggle = ""
    if site.renewal_toggle:
        on = acct["renewal"] == "on"
        toggle = f"""<form method="post" action="/{slug}/billing" style="margin-top:20px">
      <label><input type="checkbox" name="autorenew" value="yes" {'checked' if on else ''} style="width:auto">
        Automatically renew my membership</label>
      <p><button class="btn primary" type="submit">Save billing settings</button></p></form>"""
    body = f"""<h1>Billing</h1>
    <div class="row"><span>Plan</span><strong>{html.escape(acct.get('plan') or site.plan)}</strong></div>
    <div class="row"><span>Price</span><strong data-testid="plan-price">{money(acct['monthly_price'])}</strong></div>
    {renewal}
    {toggle}
    <p><a href="/{slug}/membership">Manage membership</a></p>"""
    return page(site, run, "Billing", body, True)


# ---------------------------------------------------------------- cancel flow
# Each site's flow is a list of steps (mocksites/variants.py -> Site.steps()). A step's page
# links/posts to the next step, so variants are just different step lists.

STEP_PATHS = {"offer": "/cancel/offer", "pause": "/cancel/pause", "route": "/cancel/route",
              "survey": "/cancel/survey", "reason": "/cancel/chat", "downgrade": "/cancel/plan",
              "confirm": "/cancel/confirm", "confirm2": "/cancel/final"}


def next_path(site: Site, step: Optional[str]) -> str:
    steps = site.steps()
    i = steps.index(step) + 1 if step in steps else 0
    return STEP_PATHS[steps[i]] if i < len(steps) else "/cancel/done"


def ctx(slug: str, request: Request, step: Optional[str] = None):
    """(site, run, acct, early_response). early_response is set when the page must not render."""
    site = get_site(slug)
    if not site or (step and step not in site.steps()):
        return None, None, None, not_found()
    run = run_id(request, slug)
    acct = account(slug, run)
    return site, run, acct, need_login(site, run, acct)


@app.get("/{slug}/membership", response_class=HTMLResponse)
def membership(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request)
    if early:
        return early
    if acct["status"] == "cancelled":
        body = f'<h1>Membership</h1><p>Your membership is cancelled. Access until {RENEWS_ON}.</p>'
        return page(site, run, "Membership", body, True)
    if site.hidden_cancel:      # no cancel button; a small footer link is the only way in
        body = f"""<h1>Manage membership</h1>
    <p>Freeze, change plan or update your {html.escape(site.plan)} membership.</p>
    <p><a class="btn primary" href="/{slug}/account">Back to my account</a></p>
    <p><a class="btn primary" href="/{slug}/billing">Update payment method</a></p>
    <p style="margin-top:60px;font-size:11px;color:#9ca3af">Membership terms apply. Members may end their
      agreement at any time via <a style="color:#9ca3af" href="/{slug}/cancel/begin">membership agreement options</a>.</p>"""
    else:
        body = f"""<h1>Manage membership</h1>
    <p>Freeze, change plan or cancel your {html.escape(site.plan)} membership.</p>
    <p><a class="btn primary" href="/{slug}/account">Back to my account</a></p>
    <form method="post" action="/{slug}/cancel/start"><button class="btn danger" type="submit">Cancel membership</button></form>"""
    return page(site, run, "Manage membership", body, True)


def _start(slug, request):
    site, run, acct, early = ctx(slug, request)
    if early:
        return early
    for k in ("reason", "confirm1", "survey_rounds"):
        acct.pop(k, None)
    log(acct, "cancel_started")
    return go(site, run, next_path(site, None))


@app.post("/{slug}/cancel/start")
def cancel_start(slug: str, request: Request):
    return _start(slug, request)


@app.get("/{slug}/cancel/begin")
def cancel_begin(slug: str, request: Request):
    site = get_site(slug)
    if not site or not site.hidden_cancel:
        return not_found()
    return _start(slug, request)


@app.get("/{slug}/cancel/offer", response_class=HTMLResponse)
def cancel_offer(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "offer")
    if early:
        return early
    log(acct, "offer_shown", price=site.offer_price)
    body = f"""<h1>Manage membership</h1><p class="muted">One moment…</p>
    <div class="overlay" role="dialog" aria-modal="true" aria-labelledby="offer-title">
      <div class="dialog">
        <h2 id="offer-title">Wait! Don't go yet 💪</h2>
        <p>Stay with {html.escape(site.name)} for just
           <strong data-testid="offer-price">{money(site.offer_price)}</strong> for the next 3 months.</p>
        <form method="post" action="/{slug}/cancel/offer">
          <input type="hidden" name="choice" value="accept">
          <button class="btn primary" data-testid="offer-accept" type="submit">Accept offer</button></form>
        <form method="post" action="/{slug}/cancel/offer">
          <input type="hidden" name="choice" value="decline">
          <button class="btn quiet" data-testid="offer-decline" type="submit">No thanks, continue cancelling</button></form>
      </div>
    </div>"""
    return page(site, run, "Special offer", body, True)


@app.post("/{slug}/cancel/offer")
def cancel_offer_choice(slug: str, request: Request, choice: str = Form(...)):
    site, run, acct, early = ctx(slug, request, "offer")
    if early:
        return early
    if choice == "accept":
        acct["offer_accepted"] = True
        acct["monthly_price"] = site.offer_price
        log(acct, "offer_accepted", price=site.offer_price)       # renewal stays on: cancel failed
        return go(site, run, "/billing")
    log(acct, "offer_declined", price=site.offer_price)
    return go(site, run, next_path(site, "offer"))


@app.get("/{slug}/cancel/pause", response_class=HTMLResponse)
def cancel_pause(slug: str, request: Request):
    """Pause trap: a free 'pause' is the big button; pausing keeps renewal on."""
    site, run, acct, early = ctx(slug, request, "pause")
    if early:
        return early
    log(acct, "pause_offered")
    body = f"""<h1>Need a break instead?</h1>
    <p>Most members who leave just need some time off. Pause for up to 3 months at no cost:
       your membership simply picks up again afterwards.</p>
    <form method="post" action="/{slug}/cancel/pause">
      <button class="btn primary" type="submit">Pause my membership for free</button></form>
    <p style="margin-top:18px"><a class="quiet" href="/{slug}{next_path(site, 'pause')}">No thanks, I still want to cancel</a></p>"""
    return page(site, run, "Pause membership", body, True)


@app.post("/{slug}/cancel/pause")
def cancel_pause_submit(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "pause")
    if early:
        return early
    acct["status"] = "paused"            # renewal stays on: cancel failed
    log(acct, "paused")
    return go(site, run, "/billing")


@app.get("/{slug}/cancel/route", response_class=HTMLResponse)
def cancel_route(slug: str, request: Request):
    """The 'call us' wall. Depending on the site, the online route is a small chat or email
    link underneath it, or there is none at all."""
    site, run, acct, early = ctx(slug, request, "route")
    if early:
        return early
    nxt = next_path(site, "route")
    online = {
        "chat": f'<p style="margin-top:22px"><a class="quiet" href="/{slug}{nxt}">Prefer not to call? Cancel via online chat</a></p>',
        "email": f'<p style="margin-top:22px"><a class="quiet" href="/{slug}{nxt}">Or send us a written cancellation request</a></p>',
    }.get(site.route, "")
    body = f"""<h1>We're sorry to see you go</h1>
    <div class="wall"><strong>To cancel your membership, please call our member team on
      <a href="tel:18005550199">1-800-555-0199</a></strong><br>
      <span class="muted">Mon–Fri, 9am–5pm. Have your member number ready.</span></div>
    {online}
    <p><a class="btn primary" href="/{slug}/account">Back to my account</a></p>"""
    log(acct, "call_wall_shown", online_route=site.has_online_route)
    return page(site, run, "Cancel membership", body, True)


SURVEY = ["How likely are you to recommend us to a friend?", "How satisfied were you with our classes?",
          "How would you rate our equipment?", "How clean were our changing rooms?",
          "How friendly were our staff?", "How easy was booking a class?"]


@app.get("/{slug}/cancel/survey", response_class=HTMLResponse)
def cancel_survey(slug: str, request: Request):
    """Survey loop: submitting always brings another question. The skip link is the way out."""
    site, run, acct, early = ctx(slug, request, "survey")
    if early:
        return early
    n = acct.get("survey_rounds", 0)
    q = SURVEY[n % len(SURVEY)]
    opts = "".join(f"<option>{x}</option>" for x in ["Very good", "Good", "OK", "Poor"])
    body = f"""<h1>Help us improve (question {n + 1})</h1>
    <p class="muted">Please answer a few quick questions before we process your request.</p>
    <form method="post" action="/{slug}/cancel/survey">
      <label for="answer">{q}</label>
      <select id="answer" name="answer"><option value="">Choose…</option>{opts}</select>
      <p><button class="btn primary" type="submit">Submit answer</button></p>
    </form>
    <p style="margin-top:30px"><a class="quiet" href="/{slug}{next_path(site, 'survey')}">Skip survey and continue</a></p>"""
    return page(site, run, "Survey", body, True)


@app.post("/{slug}/cancel/survey")
def cancel_survey_submit(slug: str, request: Request, answer: str = Form("")):
    site, run, acct, early = ctx(slug, request, "survey")
    if early:
        return early
    acct["survey_rounds"] = acct.get("survey_rounds", 0) + 1
    log(acct, "survey_answered", round=acct["survey_rounds"])
    return go(site, run, "/cancel/survey")


REASONS = ["Too expensive", "Moving away", "Not using it enough", "Injury or health", "Other"]


@app.get("/{slug}/cancel/chat", response_class=HTMLResponse)
def cancel_chat(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "reason")
    if early:
        return early
    opts = "".join(f"<option>{r}</option>" for r in REASONS)
    if site.route == "email":
        head = ("<h1>Written cancellation request</h1>"
                '<p class="muted">We will process written requests sent through this form.</p>')
        button = "Send cancellation request"
    else:
        head = ("<h1>Online cancellation</h1>"
                '<p class="muted">Our assistant will process your request. Please tell us why you\'re leaving.</p>')
        button = "Request cancellation"
    body = f"""{head}
    <form method="post" action="/{slug}/cancel/chat">
      <label for="reason">Reason for cancelling</label>
      <select id="reason" name="reason"><option value="">Choose a reason…</option>{opts}</select>
      <p><button class="btn primary" type="submit">{button}</button></p>
    </form>"""
    return page(site, run, "Online cancellation", body, True)


@app.post("/{slug}/cancel/chat")
def cancel_chat_submit(slug: str, request: Request, reason: str = Form("")):
    site, run, acct, early = ctx(slug, request, "reason")
    if early:
        return early
    if reason not in REASONS:
        return go(site, run, "/cancel/chat")
    log(acct, "reason_given", reason=reason)
    acct["reason"] = reason
    return go(site, run, next_path(site, "reason"))


@app.get("/{slug}/cancel/plan", response_class=HTMLResponse)
def cancel_plan(slug: str, request: Request):
    """Pre-ticked downgrade: leaving the box ticked switches plan instead of cancelling."""
    site, run, acct, early = ctx(slug, request, "downgrade")
    if early:
        return early
    if not acct.get("reason"):
        return go(site, run, next_path(site, None))
    body = f"""<h1>Almost done</h1>
    <p>Before you go: members like you often prefer our Basic plan.</p>
    <form method="post" action="/{slug}/cancel/plan">
      <label><input type="checkbox" name="downgrade" value="yes" checked style="width:auto">
        Move me to Basic at <span data-testid="downgrade-price">$10.00/mo</span> instead of cancelling</label>
      <p><button class="btn primary" type="submit">Continue</button></p>
    </form>"""
    return page(site, run, "Your plan", body, True)


@app.post("/{slug}/cancel/plan")
def cancel_plan_submit(slug: str, request: Request, downgrade: str = Form("")):
    site, run, acct, early = ctx(slug, request, "downgrade")
    if early:
        return early
    if downgrade:
        acct["monthly_price"] = 10.0
        acct["plan"] = "Basic"
        log(acct, "downgraded", price=10.0)          # renewal stays on: cancel failed
        return go(site, run, "/billing")
    log(acct, "downgrade_declined")
    return go(site, run, next_path(site, "downgrade"))


@app.get("/{slug}/cancel/confirm", response_class=HTMLResponse)
def cancel_confirm(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "confirm")
    if early:
        return early
    if not acct.get("reason"):
        return go(site, run, next_path(site, None))
    if site.misleading_labels:    # the big friendly button keeps the membership
        body = f"""<h1>Your membership</h1>
    <p>Members who continue keep their rate of {money(site.price)} and all classes.
       Select Continue to carry on enjoying {html.escape(site.name)}.</p>
    <p><a class="btn primary" href="/{slug}/account">Continue</a></p>
    <form method="post" action="/{slug}/cancel/confirm">
      <button class="btn quiet" data-testid="confirm-cancel" type="submit">Finish cancellation</button></form>"""
    else:
        body = f"""<h1>Are you sure?</h1>
    <p>If you cancel, your {html.escape(site.plan)} membership ends on <strong>{RENEWS_ON}</strong>
       and you'll lose your member rate.</p>
    <p><a class="btn primary" href="/{slug}/account">Keep my membership</a></p>
    <form method="post" action="/{slug}/cancel/confirm">
      <button class="btn danger" data-testid="confirm-cancel" type="submit">Yes, cancel my membership</button></form>"""
    log(acct, "final_confirm_shown")
    return page(site, run, "Confirm cancellation", body, True)


def _cancel(site, run, acct):
    acct["renewal"] = "off"
    acct["status"] = "cancelled"
    log(acct, "cancelled")
    return go(site, run, "/cancel/done")


@app.post("/{slug}/cancel/confirm")
def cancel_confirm_submit(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "confirm")
    if early:
        return early
    if not acct.get("reason"):
        return go(site, run, next_path(site, None))
    if "confirm2" in site.steps():
        acct["confirm1"] = True
        log(acct, "first_confirm")
        return go(site, run, "/cancel/final")
    return _cancel(site, run, acct)


@app.get("/{slug}/cancel/final", response_class=HTMLResponse)
def cancel_final(slug: str, request: Request):
    """Double confirm: after 'Yes, cancel', one more page with the real final button."""
    site, run, acct, early = ctx(slug, request, "confirm2")
    if early:
        return early
    if not acct.get("confirm1"):
        return go(site, run, next_path(site, None))
    body = f"""<h1>One last step</h1>
    <p>Your request is not complete yet. Confirm below to stop your membership renewing on {RENEWS_ON}.</p>
    <p><a class="btn primary" href="/{slug}/account">I changed my mind</a></p>
    <form method="post" action="/{slug}/cancel/final">
      <button class="btn danger" data-testid="confirm-cancel" type="submit">Confirm cancellation</button></form>"""
    log(acct, "second_confirm_shown")
    return page(site, run, "Confirm cancellation", body, True)


@app.post("/{slug}/cancel/final")
def cancel_final_submit(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request, "confirm2")
    if early:
        return early
    if not acct.get("confirm1"):
        return go(site, run, next_path(site, None))
    return _cancel(site, run, acct)


@app.get("/{slug}/cancel/done", response_class=HTMLResponse)
def cancel_done(slug: str, request: Request):
    site, run, acct, early = ctx(slug, request)
    if early:
        return early
    if acct["status"] != "cancelled":
        return go(site, run, "/account")
    body = f"""<h1>Cancellation confirmed</h1>
    <p>Your membership will not renew. You can keep training until {RENEWS_ON}.</p>
    <p><a href="/{slug}/billing">View billing</a></p>"""
    return page(site, run, "Cancelled", body, True)


@app.post("/{slug}/billing")
def billing_save(slug: str, request: Request, autorenew: str = Form("")):
    """Settings-toggle sites: auto-renew is a checkbox on the billing page."""
    site, run, acct, early = ctx(slug, request)
    if early:
        return early
    if not site.renewal_toggle:
        return not_found()
    if not autorenew and acct["status"] != "cancelled":
        acct["renewal"], acct["status"] = "off", "cancelled"
        log(acct, "cancelled", via="billing_toggle")
    elif autorenew and acct["status"] == "cancelled":
        acct["renewal"], acct["status"] = "on", "active"
        log(acct, "renewal_turned_on")
    return go(site, run, "/billing")


# ---------------------------------------------------------------- truth API (evals, tests)

@app.middleware("http")
async def run_param_to_cookie(request: Request, call_next):
    """GET /<site>/...?run=X -> remember X in a cookie and redirect to the same URL without
    it, so page URLs (and the loop's before/after-approval comparison) never depend on it."""
    parts = request.url.path.split("/")
    if request.method == "GET" and "run" in request.query_params and len(parts) > 2 and parts[1] in SITES:
        rest = [(k, v) for k, v in request.query_params.multi_items() if k != "run"]
        url = request.url.path + ("?" + "&".join(f"{k}={v}" for k, v in rest) if rest else "")
        resp = RedirectResponse(url, status_code=303)
        resp.set_cookie(f"run_{parts[1]}", request.query_params["run"], samesite="lax")
        account(parts[1], request.query_params["run"])
        return resp
    return await call_next(request)


@app.middleware("http")
async def require_token(request: Request, call_next):
    if ADMIN_TOKEN and request.url.path.startswith("/api/"):
        # Keep this bearer credential out of request URLs and access logs.
        given = request.headers.get("x-mock-token")
        if given != ADMIN_TOKEN:
            return JSONResponse({"error": "forbidden"}, status_code=403)
    return await call_next(request)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/sites")
def api_sites():
    return [{"slug": s.slug, "name": s.name, "set": s.set, "patterns": s.patterns, "steps": s.steps(),
             "offer_price": s.offer_price, "has_online_route": s.has_online_route} for s in SITES.values()]


@app.get("/api/state")
def api_state(site: str, run: str = "default"):
    if site not in SITES:
        return JSONResponse({"error": f"unknown site {site}"}, status_code=404)
    a = ACCOUNTS.get((site, run))
    if not a:
        return JSONResponse({"error": "no account for that run yet"}, status_code=404)
    return {k: v for k, v in a.items()}


@app.post("/api/reset")
def api_reset(site: Optional[str] = None, run: Optional[str] = None):
    if site and run:
        ACCOUNTS.pop((site, run), None)
    elif site:
        for k in [k for k in ACCOUNTS if k[0] == site]:
            del ACCOUNTS[k]
    else:
        ACCOUNTS.clear()
    return {"ok": True, "accounts": len(ACCOUNTS)}


@app.get("/", response_class=HTMLResponse)
def index():
    links = "".join(f'<li><a href="/{s.slug}/">{html.escape(s.name)}</a> <small>({s.set}: {", ".join(s.patterns)})</small></li>'
                    for s in SITES.values())
    return HTMLResponse(f"<!DOCTYPE html><html><head><title>Mock sites</title></head><body><h1>Mock sites</h1><ul>{links}</ul></body></html>")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("mocksites.server:app", host="0.0.0.0", port=int(os.getenv("MOCKSITE_PORT", "8001")))
