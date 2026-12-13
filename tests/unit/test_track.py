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
    ("Track Some Unknown Gym", "monthly price and spending cap"),
    ("Track Some Unknown Gym, $40/mo", "spending cap"),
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
    reply = track(s, "Track Some Unknown Gym, my cap is $20")
    assert "monthly price" in reply and "spending cap" not in reply.split("also need its")[1].split(".")[0]
    assert s.tables["subscriptions"] == []


def test_known_site_needs_no_examples_just_the_name():
    s = Store()
    reply = track(s, "Track IronGym")
    row = s.tables["subscriptions"][0]
    assert row["monthly_price"] == 40.0 and row["cap"] == 40.0
    assert "listed $40.00/mo" in reply and "cap of $40.00" in reply and "For example" not in reply


def test_known_site_with_only_a_cap_uses_the_listed_price():
    s = Store()
    reply = track(s, "Track IronGym, my cap is $20")
    row = s.tables["subscriptions"][0]
    assert row["monthly_price"] == 40.0 and row["cap"] == 20.0 and "cap of" not in reply


def test_every_mock_site_can_be_tracked_by_its_real_name_and_has_a_registered_adapter():
    """Regression: 'FlexFit Studios', 'ZenFlow Yoga' and 'Summit Fitness' used to map to adapters that do not exist."""
    import adapters.mockgyms  # noqa: F401  (registers every variant, as agent/runtime.py must)
    from adapters import base
    from mocksites.variants import SITES

    for slug, site in SITES.items():
        for typed in (site.name, site.name.upper(), slug, f"  {site.name}  "):
            s = Store()
            track(s, f"Track {typed.strip()}, $40/mo, my cap is $20")
            row = s.tables["subscriptions"][0]
            assert row["adapter"] == slug, (typed, row["adapter"])
            assert row["service"] == site.name
            assert base.get(row["adapter"]).name == slug


def test_unknown_service_falls_back_without_crashing():
    from agent.track import adapter_for
    assert adapter_for("Some Random Gym!") == "somerandomgym"
    assert adapter_for("IronGym Plus") == "irongymplus"


def test_site_aliases_use_one_canonical_subscription():
    s = Store()
    first = track(s, "Track flexfit, $35/mo, my cap is $20")
    again = track(s, "Track FlexFit Studios, $40/mo, my cap is $25")
    assert "Tracking FlexFit Studios" in first
    assert "already track FlexFit Studios" in again
    assert len(s.tables["subscriptions"]) == 1


def test_runtime_registers_all_variant_adapters():
    """agent/runtime.py cannot be imported without a database, so check the import is there."""
    from pathlib import Path
    assert "mockgyms" in (Path(__file__).resolve().parents[2] / "agent" / "runtime.py").read_text()
