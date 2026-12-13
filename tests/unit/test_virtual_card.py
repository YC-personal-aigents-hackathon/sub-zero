from decimal import Decimal
from types import SimpleNamespace

import pytest
from langgraph.types import Command

from agent import policy, trace
from agent.browser import payment_step
from agent.ledger import VirtualCard
from tests.integration.test_loop import harness


@pytest.fixture
def blocks(monkeypatch):
    calls = []
    monkeypatch.setattr(trace, "block", lambda *args: calls.append(args))
    return calls


def test_limit_tracks_subscription_cap_and_cannot_be_assigned(blocks):
    subscription = {"cap": 20}
    card = VirtualCard(subscription)
    assert not card.charge(30)
    subscription["cap"] = 35
    assert card.limit == 35
    assert payment_step(card, 30)
    subscription["cap"] = 10
    assert not card.charge(11)
    assert card.spent == 30
    with pytest.raises(AttributeError):
        card.limit = 100
    assert len(blocks) == 2


def test_object_subscription_and_decimal_accounting(blocks):
    subscription = SimpleNamespace(cap=Decimal("0.30"))
    card = VirtualCard(subscription)
    assert card.charge("0.10")
    assert card.charge("0.20")
    assert card.spent == Decimal("0.30")
    assert card.charge("0.30")  # Limit is per charge, not lifetime spend.
    assert not blocks


@pytest.mark.parametrize("amount", ["NaN", "Infinity", -1, None, True, "invalid"])
def test_invalid_charge_is_declined_and_traced(amount, blocks):
    card = VirtualCard({"cap": 20})
    assert not payment_step(card, amount)
    assert card.spent == 0
    assert blocks == [("P1", "virtual_card: declined invalid charge or limit")]


def test_invalid_updated_cap_fails_closed(blocks):
    subscription = {"cap": 20}
    card = VirtualCard(subscription)
    subscription["cap"] = "NaN"
    assert not card.charge(1)
    assert card.spent == 0
    assert blocks


@pytest.mark.parametrize(("action", "cap", "declined"), [
    (policy.Action("accept_offer", None, price_text="$20/mo", offer_id="o1"), 20, False),
    (policy.Action("click", 20, offer_id="o1"), 20, False),
    (policy.Action("accept_offer", None, price_text="$20/mo", offer_id="o1"), 19, True),
])
def test_paid_browser_action_charges_card_after_approval(tmp_path, blocks, action, cap, declined):
    # Simulate policy still permitting the approved price after the cap changes.
    def check(action, context):
        return policy.check(action, {**context, "cap": 20})

    h = harness(tmp_path, resolve=lambda *_: action, check=check, max_steps=1,
                model=lambda *_: {"instruction": "click B1"})

    def record_event(*event):
        if event[2].get("action") == "virtual_card":
            assert not any(browser.actions for browser in h.browsers)
        h.events.append(event)

    h.deps.event = record_event
    assert h.graph.invoke(h.initial, h.cfg)["state"] == "awaiting_approval"
    assert not any(browser.actions for browser in h.browsers)
    assert not any(payload.get("action") == "virtual_card" for _, _, payload in h.events)
    h.approved_rows.append({"request_id": "request", "scope": "offer:o1", "status": "approved", "amount": 20})
    h.graph.update_state(h.cfg, {"context": {**h.initial["context"], "cap": cap}})
    result = h.graph.invoke(Command(resume=True), h.cfg)

    [(kind, payload)] = [(kind, payload) for _, kind, payload in h.events if payload.get("action") == "virtual_card"]
    if declined:
        assert result["outcome"] == "stopped_safely"
        assert not any(browser.actions for browser in h.browsers)
        assert kind == "block" and payload["rule_id"] == "P1"
        assert "exceeds the spending cap" in payload["reason"]
        assert blocks == [("P1", "virtual_card: declined charge 20 above limit 19")]
    else:
        assert kind == "step" and payload["amount"] == "20"
        assert h.browsers[-1].actions == ["click B1"]
        assert not blocks
