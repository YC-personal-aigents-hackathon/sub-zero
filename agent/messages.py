"""User-facing message text from contracts/agent-api.md, in one place (T032).

Every channel shows the same wording, and approval.py and api.py cannot drift apart.
"""

from __future__ import annotations

from decimal import Decimal


def _g(x) -> str:
    return f"{Decimal(str(x)).normalize():f}"


def over_cap_message(service: str, price, cap) -> str:
    """Over-cap offer: no approval is requested; the user may raise the cap explicitly."""
    suggested = (Decimal(str(price)) + Decimal(5)).normalize()
    return (f"{service} offers ${_g(price)}/mo, above your ${_g(cap)} cap, so I declined it. "
            f"Say 'set cap to ${suggested:f}' if you want me to consider it.")


DEFAULT_CANCEL_SUMMARY = "This will cancel your membership and stop future renewals"


def final_cancel_message(service: str, summary: str | None = None) -> str:
    """Approval request for the final cancel. The summary is plain wording written by us; the
    model's raw browser instruction (e.g. "click B2") must never be shown to the user."""
    return f"Cancel {service}? {summary or DEFAULT_CANCEL_SUMMARY}. Reply YES."


def offer_approval_message(service: str, price, cap) -> str:
    """Approval request for a retention offer that is within the cap."""
    return f"{service} offers ${_g(price)}/mo, within your ${_g(cap)} cap. Accept the offer? Reply YES."
