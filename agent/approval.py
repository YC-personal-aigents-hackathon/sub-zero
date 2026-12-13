"""Durable approval nodes; inject storage and deterministic browser operations.

Bind ``await_approval`` with functools.partial(..., services=...) when adding it
as a graph node. State supplies request_id, subscription_id, summary,
screenshot_ref, channel, and optionally offer={id, price}. Production graphs
must use ``postgres_graph``; API handlers resume the same thread with
``resume_command``. Never put credentials or services objects in graph state.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Protocol
from uuid import NAMESPACE_URL, uuid5

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command, interrupt

from agent.browser import Browser


class Ledger(Protocol):
    """Storage port. upsert is atomic by id (receipts use request_id).

    get raises KeyError for a missing row. ensure_approval atomically inserts
    once by id, returning the existing row
    on replay without overwriting its decision or original summary/timestamps.
    """

    def get(self, table: str, row_id: str) -> dict: ...
    def update(self, table: str, row_id: str, values: dict) -> None: ...
    def upsert(self, table: str, values: dict) -> None: ...
    def list_for_request(self, table: str, request_id: str) -> list[dict]: ...
    def ensure_approval(self, values: dict) -> dict: ...


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def decision_is_yes(value: object) -> bool:
    if value is True or (isinstance(value, str) and value.strip().lower() in {"yes", "approved"}):
        return True
    if value is False or (isinstance(value, str) and value.strip().lower() in {"no", "declined"}):
        return False
    raise ValueError("Approval decision must be yes/no or approved/declined")


def request_approval(request_id: str, summary: str) -> bool:
    """Backward-compatible interrupt helper; 'no' must never be truthy approval."""
    return decision_is_yes(interrupt({"request_id": request_id, "summary": summary}))


def resume_command(approval_id: str, decision: object) -> Command:
    return Command(resume={"approval_id": approval_id, "approved": decision_is_yes(decision)})


@contextmanager
def postgres_graph(builder, connection_string: str):
    """Keep the saver connection alive for invoke/resume; no approval timeout.

    Caller supplies the private connection string directly, and uses the same
    configurable.thread_id (request_id) on every invocation. setup is idempotent.
    """
    with PostgresSaver.from_conn_string(connection_string) as saver:
        saver.setup()
        yield builder.compile(checkpointer=saver)


@dataclass
class ApprovalRuntime:
    ledger: Ledger
    browser_factory: Callable[[], Browser]
    # Navigate/login with vault placeholders, stopping BEFORE the final action.
    navigate: Callable[[Browser, dict], None]
    # Code-only parser returns {confirm: bool, offer_id?: str, price?: decimal}.
    inspect: Callable[[str], dict]
    # Must be idempotent by approval_id; True means acceptance/click succeeded.
    execute: Callable[[Browser, dict, str], bool]
    send: Callable[[str, str, str | None], None]


def money(value: object) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError("Price and cap must be finite and nonnegative")
    return amount


def _decline_offer(services, state, subscription, offer, *, over_cap):
    price, cap = money(offer["price"]), money(subscription["cap"])
    services.ledger.upsert("offers", {
        "id": offer["id"], "request_id": state["request_id"],
        "label": offer.get("label", "Retention offer"), "price": str(price),
        "over_cap": over_cap, "decision": "declined", "approval_id": None,
    })
    if over_cap:
        message = (f"{subscription['service']} offers ${price:g}/mo, above your ${cap:g} cap, "
                   f"so I declined it. Say 'set cap to ${price + Decimal(5):g}' "
                   "if you want me to consider it.")
        services.send(subscription["user_ref"], message, None)
    return {"approved": False, "executed": False, "decision": "block" if over_cap else "declined"}


def await_approval(state: dict, *, services: ApprovalRuntime) -> dict:
    """Graph node for final cancellation or a single, price-bound offer.

    Replays before interrupt are safe: approval insertion is insert-once. Only
    explicit, id-bound decisions resume. Fresh page facts and current cap are
    checked again immediately before the injected action.
    """
    ledger = services.ledger
    subscription = ledger.get("subscriptions", state["subscription_id"])
    offer = state.get("offer")
    scope = f"offer:{offer['id']}" if offer else "final_cancel"
    approval_id = str(uuid5(NAMESPACE_URL, f"subzero:{state['request_id']}:{scope}"))
    try:
        existing = ledger.get("approvals", approval_id)
    except KeyError:
        existing = None
    if existing is None and offer and money(offer["price"]) > money(subscription["cap"]):
        return _decline_offer(services, state, subscription, offer, over_cap=True)
    summary = (f"{subscription['service']} offers ${money(offer['price']):g}/mo; "
               f"your cap is ${money(subscription['cap']):g}. Accept? Reply YES."
               if offer else f"Cancel {subscription['service']}? {state['summary']}. Reply YES.")
    approval = ledger.ensure_approval({
        "id": approval_id, "request_id": state["request_id"], "scope": scope,
        "summary": summary, "screenshot_ref": state.get("screenshot_ref"),
        "status": "pending", "channel": state.get("channel", "web"),
        "requested_at": now(), "decided_at": None,
    })
    ledger.update("subscriptions", subscription["id"], {"status": "cancel-pending"})
    ledger.update("cancel_requests", state["request_id"], {"state": "awaiting_approval"})
    # Deliver from the interrupt payload in the channel/API, avoiding duplicate
    # messages when LangGraph replays this node on resume.
    response = interrupt(approval)
    if not isinstance(response, dict) or response.get("approval_id") != approval_id:
        raise ValueError("Decision is not bound to this approval")
    approved = decision_is_yes(response.get("approved"))
    if approval["status"] != "pending" and (approval["status"] == "approved") != approved:
        raise ValueError("Approval already decided")
    ledger.update("approvals", approval_id, {
        "status": "approved" if approved else "declined",
        "decided_at": approval.get("decided_at") or now(),
    })
    if not approved:
        ledger.update("subscriptions", subscription["id"], {"status": "active"})
        ledger.update("cancel_requests", state["request_id"], {"state": "running"})
        if offer:
            _decline_offer(services, state, subscription, offer, over_cap=False)
        return {"approved": False, "executed": False, "approval_id": approval_id}

    browser = None
    try:
        browser = services.browser_factory()  # never reuse the expired session
        services.navigate(browser, state)
        facts = services.inspect(browser.observe())
        if facts.get("confirm") is not True:
            raise ValueError("Confirmation page changed")
        if offer:
            subscription = ledger.get("subscriptions", state["subscription_id"])
            if money(offer["price"]) > money(subscription["cap"]):
                _decline_offer(services, state, subscription, offer, over_cap=True)
                raise ValueError("Offer now exceeds cap")
            if (facts.get("offer_id") != offer["id"]
                    or money(facts.get("price")) != money(offer["price"])):
                raise ValueError("Offer changed since approval")
        if services.execute(browser, state, approval_id) is not True:
            raise ValueError("Action was not confirmed")
        if offer:
            ledger.upsert("offers", {
                "id": offer["id"], "request_id": state["request_id"],
                "label": offer.get("label", "Retention offer"),
                "price": str(money(offer["price"])), "over_cap": False,
                "decision": "accepted_within_cap", "approval_id": approval_id,
            })
            ledger.update("subscriptions", subscription["id"], {
                "monthly_price": str(money(offer["price"])), "status": "active",
            })
        ledger.update("cancel_requests", state["request_id"], {
            "state": "running" if offer else "verifying",
        })
        return {"approved": True, "executed": True, "approval_id": approval_id}
    except Exception:
        ledger.update("subscriptions", subscription["id"], {"status": "active"})
        ledger.update("cancel_requests", state["request_id"], {
            "state": "done", "outcome": "fail", "ended_at": now(),
        })
        services.send(subscription["user_ref"],
                     "I could not safely confirm the approved action. Your subscription remains active in the ledger.", None)
        return {"approved": True, "executed": False, "approval_id": approval_id, "outcome": "fail"}
    finally:
        if browser is not None:
            browser.close()
