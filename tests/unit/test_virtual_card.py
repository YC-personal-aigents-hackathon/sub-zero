from decimal import Decimal
from types import SimpleNamespace

import pytest

from agent import trace
from agent.browser import payment_step
from agent.ledger import VirtualCard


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
