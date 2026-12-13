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


def track_subscription(store, user_id: str, parsed: Intent) -> str:
    if not parsed.service:
        return 'Which service should I track? For example: "Track IronGym, $40/mo, my cap is $20".'
    site = _site_for(parsed.service)
    price, cap = parsed.monthly_price, parsed.cap
    assumed = []
    if site and price is None:
        price = site.price             # the plan's listed price; the reply says so
        assumed.append(f"the listed {_money(price)}/mo price")
    if site and cap is None:
        cap = price if price is not None else None   # never pay more than today's price unless told
        if cap is not None:
            assumed.append(f"a cap of {_money(cap)}")
    missing = [name for name, v in (("monthly price", price), ("spending cap", cap)) if v is None]
    if missing:
        return (f"To track {parsed.service} I also need its {' and '.join(missing)}. "
                f'For example: "Track {parsed.service}, $40/mo, my cap is $20".')
    if not (0 < price <= MAX_AMOUNT) or not (0 <= cap <= MAX_AMOUNT):
        return "Those amounts don't look right. Please give a monthly price above $0 and a cap of $0 or more."
    service = site.name if site else parsed.service
    adapter = site.slug if site else _norm(parsed.service)
    existing = [s for s in store.rows("subscriptions", user_ref=user_id)
                if s["service"].casefold() == service.casefold() or (site and s.get("adapter") == adapter)]
    if existing:
        s = existing[0]
        return (f"You already track {s['service']} ({_money(float(s['monthly_price']))}/mo, cap {_money(float(s['cap']))}). "
                f'To change the cap say "Set my {s["service"]} cap to $X".')
    store.insert("subscriptions", {
        "user_ref": user_id, "service": service, "monthly_price": price, "cap": cap,
        "site_domain": site_domain_for(service), "adapter": adapter, "status": "active",
    })
    note = f" I used {' and '.join(assumed)}; say \"Set my {service} cap to $X\" to change the cap." if assumed else ""
    return f"Tracking {service}: {_money(price)}/mo, spending cap {_money(cap)}.{note} Say \"Cancel {service}\" any time."
