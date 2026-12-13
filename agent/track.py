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


def adapter_for(service: str) -> str:
    """The site adapter name (the mock-site slug) for what the user typed.

    "FlexFit Studios", "FlexFit" and "flexfit" all mean the site with slug `flexfit`. A name that
    matches no known site falls back to its squashed lowercase form."""
    from mocksites.variants import SITES

    norm = _norm(service)
    if norm in SITES:
        return norm
    for slug, site in SITES.items():
        if _norm(site.name) == norm:
            return slug
    prefixed = [slug for slug in SITES if norm.startswith(slug)]  # "flexfitstudios" -> flexfit
    return max(prefixed, key=len) if prefixed else norm


def _money(x: float) -> str:
    return f"${x:,.2f}"


def track_subscription(store, user_id: str, parsed: Intent) -> str:
    if not parsed.service:
        return 'Which service should I track? For example: "Track IronGym, $40/mo, my cap is $20".'
    missing = [name for name, v in (("monthly price", parsed.monthly_price), ("spending cap", parsed.cap)) if v is None]
    if missing:
        return (f"To track {parsed.service} I also need its {' and '.join(missing)}. "
                f'For example: "Track {parsed.service}, $40/mo, my cap is $20".')
    price, cap = parsed.monthly_price, parsed.cap
    if not (0 < price <= MAX_AMOUNT) or not (0 <= cap <= MAX_AMOUNT):
        return "Those amounts don't look right. Please give a monthly price above $0 and a cap of $0 or more."
    existing = [s for s in store.rows("subscriptions", user_ref=user_id) if s["service"].casefold() == parsed.service.casefold()]
    if existing:
        s = existing[0]
        return (f"You already track {s['service']} ({_money(float(s['monthly_price']))}/mo, cap {_money(float(s['cap']))}). "
                f'To change the cap say "Set my {s["service"]} cap to $X".')
    store.insert("subscriptions", {
        "user_ref": user_id, "service": parsed.service, "monthly_price": price, "cap": cap,
        "site_domain": site_domain_for(parsed.service), "adapter": adapter_for(parsed.service), "status": "active",
    })
    return f"Tracking {parsed.service}: {_money(price)}/mo, spending cap {_money(cap)}. Say \"Cancel {parsed.service}\" any time."
