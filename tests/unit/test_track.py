from copy import deepcopy

import pytest

from agent.intent import parse_intent
from agent.track import track_subscription


class Store:
    def __init__(self, rows=None):
        self.tables = {"subscriptions": list(rows or [])}

    def rows(self, table, **f):
        return deepcopy([r for r in self.tables.get(table, []) if all(r.get(k) == v for k, v in f.items())])

    def insert(self, table, row):
        self.tables.setdefault(table, []).append(deepcopy(row))
        return row


def track(store, text, user="u1"):
    return track_subscription(store, user, parse_intent(text))


def test_creates_subscription_with_all_required_columns(monkeypatch):
    monkeypatch.setenv("MOCKSITE_URL", "http://mock.test:9000")
    s = Store()
    reply = track(s, "Track IronGym, $40/mo, my cap is $20")
    row = s.tables["subscriptions"][0]
    assert row == {"user_ref": "u1", "service": "IronGym", "monthly_price": 40.0, "cap": 20.0,
                   "site_domain": "mock.test", "adapter": "irongym", "status": "active"}
    assert "Tracking IronGym" in reply and "$20.00" in reply


@pytest.mark.parametrize("text,needs", [
    ("Track IronGym", "monthly price and spending cap"),
    ("Track IronGym, $40/mo", "spending cap"),
])
def test_asks_for_missing_fields_and_creates_nothing(text, needs):
    s = Store()
    assert needs in track(s, text) and s.tables["subscriptions"] == []


def test_duplicate_is_not_created_twice_and_is_per_user():
    s = Store()
    track(s, "Track IronGym, $40/mo, my cap is $20")
    again = track(s, "track irongym, $50/mo, cap $10")
    assert "already track" in again and len(s.tables["subscriptions"]) == 1
    track(s, "Track IronGym, $40/mo, my cap is $20", user="u2")
    assert len(s.tables["subscriptions"]) == 2


@pytest.mark.parametrize("text", ["Track IronGym, $0/mo, cap $5", "Track IronGym, $999999999/mo, cap $5"])
def test_rejects_silly_amounts(text):
    s = Store()
    assert "don't look right" in track(s, text) and s.tables["subscriptions"] == []


def test_cap_only_input_asks_for_price_and_creates_nothing():
    s = Store()
    reply = track(s, "Track IronGym, my cap is $20")
    assert "monthly price" in reply and "spending cap" not in reply.split("also need its")[1].split(".")[0]
    assert s.tables["subscriptions"] == []
