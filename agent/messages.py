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


def final_message(service: str, outcome: str | None, reply: str | None) -> str:
    """What the user reads when a run ends. Turns the loop's terse status line into a sentence
    that says what happened to the subscription and what to do next. Wording only: the outcome
    itself (pass, stopped_safely, fail) is decided by code in the loop and verifier."""
    reply = (reply or "").strip()
    if outcome == "pass":
        return f"Done. {service} is cancelled and I checked the account: renewal is off."
    low = reply.lower()
    if "no online cancellation route" in low:
        phone = ""
        if low.startswith("the site lists"):
            phone = " " + reply.split(" No online")[0].strip()
        return (f"I couldn't cancel {service}: it can only be cancelled by phone and has no online route.{phone} "
                "I stopped without changing anything, so you are still subscribed. "
                "This is not a completed cancellation.")
    if "declined" in low:
        return f"Okay, I did not cancel {service}. Your subscription is unchanged."
    if "page changed" in low:
        return (f"The {service} page changed while I waited for your answer, so I stopped before "
                f"cancelling. Nothing was changed. Say 'cancel {service}' to start again.")
    if "blocked by policy" in low:
        return (f"I stopped because the next step broke one of your spending or approval rules. "
                f"Nothing was changed on {service}. Say 'cancel {service}' to try again.")
    if "credential" in low:
        return f"I stopped {service} for safety because a sign-in detail appeared where it should not. Nothing was changed."
    if "step limit" in low or "could not be verified" in low or "not been verified" in low:
        return (f"I couldn't confirm that {service} will stop renewing, so I am not calling it cancelled. "
                f"Check your account on the site, or say 'cancel {service}' to try again.")
    return reply or "Cancellation is running."
