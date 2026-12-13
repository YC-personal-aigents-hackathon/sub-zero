"""Code-only verification and receipts; site-specific parsing stays injectable."""
import re
from typing import Callable

from agent.approval import Ledger, now
from agent.browser import Browser


def renewal_is_off(page_text: str) -> bool:
    """Conservative plain-text fallback; adapters should parse stable DOM fields.

    Require an explicit state line, and reject renewal dates or contradictory
    state. Promotional prose such as 'not cancelled' is never proof.
    """
    lines = [line.strip().lower() for line in page_text.splitlines() if line.strip()]
    off = any(re.fullmatch(r"(?:renewal\s*:\s*off|(?:status\s*:\s*)?cancelled)[.!]?", line)
              for line in lines)
    contradictory = any(re.search(r"\brenewal\s*:\s*on\b|\bnot cancelled\b", line) for line in lines)
    dated = any(re.search(r"\b(?:next renewal|renewal date|renews|next billing|next charge)\b", line)
                and not re.fullmatch(r"(?:next renewal|renewal date|renews|next billing|next charge)\s*:\s*(?:none|n/a|off|-)", line)
                for line in lines)
    return off and not contradictory and not dated


def verify_cancellation(
    request_id: str, subscription_id: str, *, ledger: Ledger, browser: Browser,
    billing_url: str, send: Callable[[str, str, str | None], None],
    renewal_state: Callable[[str], dict] | None = None,
) -> dict:
    """Reload billing, create an evidence receipt, then commit code-owned status.

    Inject adapter.renewal_state returning {off: bool, renewal_date: str | None}.
    Missing/malformed facts and browser/parser exceptions fail closed. Browser
    lifetime belongs to the caller. No model-reported success is accepted.
    """
    subscription = ledger.get("subscriptions", subscription_id)
    ledger.update("cancel_requests", request_id, {"state": "verifying"})
    page_text = ""
    try:
        browser.open(billing_url)
        browser.reload()
        page_text = browser.observe()
        if renewal_state is None:
            passed = renewal_is_off(page_text)
        else:
            facts = renewal_state(page_text)
            passed = facts.get("off") is True and "renewal_date" in facts and facts["renewal_date"] is None
    except Exception:
        passed = False
    completed_at = now()
    receipt = None
    if passed:
        steps = sorted(ledger.list_for_request("action_log", request_id), key=lambda row: row["step_no"])
        approvals = ledger.list_for_request("approvals", request_id)
        receipt = {
            "request_id": request_id, "service": subscription["service"],
            "completed_at": completed_at,
            "steps_taken": {"count": len(steps), "list": [row["action"] for row in steps]},
            "offers_declined": [row for row in ledger.list_for_request("offers", request_id)
                                if row["decision"] == "declined"],
            "approval_timestamps": [{key: row.get(key) for key in
                                     ("id", "scope", "channel", "requested_at", "decided_at", "status")}
                                    for row in approvals],
            "verification_evidence": "Renewal verified off; no renewal date.\n" + page_text,
        }
        ledger.upsert("receipts", receipt)
    ledger.update("subscriptions", subscription_id, {"status": "cancelled" if passed else "active"})
    ledger.update("cancel_requests", request_id, {
        "state": "done", "outcome": "pass" if passed else "fail", "ended_at": completed_at,
    })
    send(subscription["user_ref"],
         f"{subscription['service']} cancelled. Renewal is verified off." if passed else
         f"I could not verify {subscription['service']} renewal is off. Your subscription remains active in the ledger.", None)
    return {"outcome": "pass" if passed else "fail", "receipt": receipt}
