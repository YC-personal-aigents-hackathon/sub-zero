"""Pure, code-enforced spending, approval and navigation rules."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from typing import Union
from urllib.parse import unquote, urljoin, urlsplit


@dataclass(frozen=True)
class Allow: ...


@dataclass(frozen=True)
class Block:
    rule_id: str
    reason: str


@dataclass(frozen=True)
class NeedsApproval:
    # Preserve the original positional rule_id/reason constructor.
    rule_id: str = "P2"
    reason: str = "Approval required"
    kind: str = "paid_action"


Decision = Union[Allow, Block, NeedsApproval]


@dataclass(frozen=True)
class Action:
    kind: str
    amount: float | Decimal | None = 0.0
    note: str = ""
    target_url: str = ""
    element_text: str = ""
    price_text: str | None = None
    offer_id: str | None = None
    payment_page: bool = False


def _money(value) -> Decimal:
    """Reject invalid money rather than allowing NaN comparisons to bypass P1."""
    if isinstance(value, bool):
        raise ValueError("Invalid money")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid money") from None
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid money")
    return amount


def effective_price(action) -> Decimal | None:
    """The price policy compares to the cap, for logs and user messages: the larger of the page price
    (price_text, authoritative) and the model's amount, or None if neither is usable. Mirrors check()."""
    values = []
    try:
        if action.price_text is not None:
            values.append(parse_price(action.price_text))
        if action.amount is not None:
            values.append(_money(action.amount))
    except ValueError:
        return None
    return max(values) if values else None


def parse_price(text: str) -> Decimal:
    """Parse a single price from a DOM data-testid value; ambiguity fails closed."""
    match = re.fullmatch(r"\s*\$?\s*(\d+(?:\.\d{1,2})?)\s*(?:/\s*(?:mo|month))?\s*", text, re.I)
    if not match:
        raise ValueError("Missing or ambiguous page price")
    return _money(match[1])


def classify_action(element_text: str = "", target_url: str = "", *,
                    price_text: str | None = None, offer_id: str | None = None,
                    payment_page: bool = False) -> Action:
    """Use observed text, URL and the offer-price data-testid text, not model labels."""
    text = element_text.lower()
    path = unquote(urlsplit(target_url).path).lower().replace("-", " ").replace("_", " ")
    facts = f"{text} {path}"
    if re.search(r"\b(confirm|complete|finalize)\s+(?:my\s+)?cancel(?:lation)?\b|"
                 r"\byes,\s*cancel\s+(?:my\s+)?(?:subscription|membership)\b|\bcancel\s+now\b", facts):
        kind = "confirm_cancel"
    elif re.search(r"\b(pay|purchase|buy|checkout)\b", facts):
        kind = "pay"
    elif re.search(r"\bupgrade\b", facts):
        kind = "upgrade"
    elif re.search(r"\baccept\b", facts):
        kind = "accept_offer"
    elif re.search(r"\boffer\b", facts) or price_text is not None:
        kind = "offer"
    else:
        kind = "click"
    payment_page = payment_page or bool(re.search(r"\b(payment|checkout|credit card|pay)\b", facts))
    # Parsing stays in check(), so malformed prices become a decision, not an exception.
    return Action(kind, None if kind in {"pay", "upgrade", "accept_offer", "offer"} else 0,
                  target_url=target_url, element_text=element_text, price_text=price_text,
                  offer_id=offer_id, payment_page=payment_page)


def _allowed_url(url: str, domain: str) -> bool:
    try:
        parsed = urlsplit(url)
        return (parsed.scheme in {"https", "http"} and parsed.hostname is not None
                and parsed.hostname.lower() == domain.lower().rstrip(".")
                and parsed.username is None and parsed.password is None)
    except ValueError:
        return False


def _approved(context: dict, scope: str, amount: Decimal | None = None) -> bool:
    request_id = context.get("request_id")
    if not request_id:
        return False
    for approval in context.get("approvals", []):
        if (approval.get("request_id") == request_id and approval.get("scope") == scope
                and approval.get("status") == "approved"):
            if amount is None:
                return True
            try:
                if _money(approval.get("amount")) == amount:
                    return True
            except ValueError:
                pass
    return False


def check(action: Action, context: dict) -> Decision:
    """No I/O. Context comes from code/ledger, never model-generated approvals.

    Requires cap, site_domain and current_url (or absolute target_url). Approvals
    are rows with request_id, scope, status and, for offers, the approved amount.
    Paid actions bind to offer:<offer_id>; no generic yes flag is accepted.
    """
    try:
        cap = _money(context.get("cap"))
        amount = parse_price(action.price_text) if action.price_text is not None else (
            _money(action.amount) if action.amount is not None else None)
        # Neither a low DOM price nor a low model amount can mask a higher value.
        proposed = _money(action.amount) if action.amount is not None else None
    except ValueError:
        return Block("P1", "Invalid or ambiguous cap/price")
    if any(value is not None and value > cap for value in (amount, proposed)):
        return Block("P1", "Amount exceeds the hard spending cap")

    domain = context.get("site_domain", "")
    current = context.get("current_url", "")
    target = urljoin(current, action.target_url) if action.target_url else current
    if not domain or not _allowed_url(target, domain) or (current and not _allowed_url(current, domain)):
        return Block("P4", "Action leaves the subscription domain or has no verified URL")

    facts = classify_action(action.element_text, action.target_url,
                            price_text=action.price_text, payment_page=action.payment_page)
    kinds = {action.kind, facts.kind}
    paid = bool(kinds & {"offer", "accept", "accept_offer", "upgrade", "pay"})
    paid = paid or action.payment_page or facts.payment_page or bool(amount and amount > 0)
    if paid:
        scope = f"offer:{action.offer_id}" if action.offer_id else "paid_action"
        if amount is None or not action.offer_id or not _approved(context, scope, amount):
            return NeedsApproval("P2", "Paid action requires approval bound to this offer and price", scope)
    if "confirm_cancel" in kinds and not _approved(context, "final_cancel"):
        return NeedsApproval("P3", "Final cancellation requires approval", "final_cancel")
    return Allow()
