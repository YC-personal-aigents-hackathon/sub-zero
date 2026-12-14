"""Track flow (T034, FR-001): "Track IronGym, $40/mo, my cap is $20" creates a Subscription.

`store` is the same small interface `agent.api.Service` uses: `rows(table, **filters)` and
`insert(table, row)`. Returns the reply text; never raises for user mistakes (it asks instead).
The virtual card is created by the database trigger from `subscriptions.cap`.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlparse

from agent.intent import Intent

MAX_AMOUNT = 100_000


def site_domain_for(service: str) -> str:
    """Domain the policy layer allows (P4). Mock sites are served from MOCKSITE_URL."""
    return urlparse(os.environ.get("MOCKSITE_URL", "http://localhost:8001")).hostname or "localhost"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _site_for(service: str):
    """Resolve an exact known site display name or slug; unknown names are not fuzzy-matched."""
    from mocksites.variants import SITES

    norm = _norm(service)
    if norm in SITES:
        return SITES[norm]
    for slug, site in SITES.items():
        if _norm(site.name) == norm:
            return site
    return None


def adapter_for(service: str) -> str:
    """Return a known site's slug, or a normalized fallback for an unknown service."""
    site = _site_for(service)
    return site.slug if site else _norm(service)


def _money(x: float) -> str:
    return f"${x:,.2f}"


def track_subscription(store, user_id: str, parsed: Intent, *, login_link=None) -> str:
    if not parsed.service:
        return 'Which service should I track? For example: "Track IronGym, $40/mo, my cap is $20".'
    if parsed.monthly_price is None and parsed.cap is None:
        return f"What does {parsed.service} cost per month, and what's your spending cap?"
    if parsed.monthly_price is None:
        return f"What's the monthly price for {parsed.service}?"
    if parsed.cap is None:
        return f"What's your spending cap for {parsed.service}?"
    price, cap = parsed.monthly_price, parsed.cap
    if not (0 < price <= MAX_AMOUNT) or not (0 <= cap <= MAX_AMOUNT):
        return "Those amounts don't look right. Please give a monthly price above $0 and a cap of $0 or more."
    site = _site_for(parsed.service)
    service = site.name if site else parsed.service
    adapter = site.slug if site else _norm(parsed.service)
    subscriptions = store.rows("subscriptions", user_ref=user_id)
    existing = [s for s in subscriptions
                if s["service"].casefold() == service.casefold() or (site and s.get("adapter") == adapter)]
    if existing:
        s = existing[0]
        reply = (f"You already track {s['service']} ({_money(float(s['monthly_price']))}/mo, cap {_money(float(s['cap']))}). "
                 f'To change the cap say "Set my {s["service"]} cap to $X".')
    else:
        preferences = {"deals_alerts": False} if any(s.get("deals_alerts") is False for s in subscriptions) else {}
        s = store.insert("subscriptions", {
            "user_ref": user_id, "service": service, "monthly_price": price, "cap": cap,
            "site_domain": site_domain_for(service), "adapter": adapter, "status": "active", **preferences,
        })
        reply = f"Tracking {service}: {_money(price)}/mo, spending cap {_money(cap)}. Say \"Cancel {service}\" any time."
    if login_link:
        reply += f" Add your login securely so I can sign in for you: {login_link(s, not existing)}"
    return reply
