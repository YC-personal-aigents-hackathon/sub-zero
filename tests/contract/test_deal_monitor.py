from datetime import datetime, timedelta, timezone
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agent import api, deals
from channels import router
from tests.contract.test_api import Store


def checked_ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def subscription(**changes):
    return {
        "id": str(uuid4()),
        "user_ref": "user",
        "service": "IronGym",
        "monthly_price": 40,
        "cap": 20,
        "status": "active",
        "deals_alerts": True,
        "deals_checked_at": None,
        **changes,
    }


class MonitorStore(Store):
    def insert(self, table, row):
        if table == "subscriptions":
            row = subscription(**row)
        return super().insert(table, row)


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("DEALS_MONITOR", "on")
    monkeypatch.setenv("DEALS_INTERVAL_HOURS", "24")
    monkeypatch.setenv("DEALS_MAX_PER_RUN", "5")
    calls, sent = [], []

    def search(question, service, price):
        calls.append(service)
        return "Monthly plan - $25/mo - Groupon https://example.test/p?utm_source=mail&code=abc&UTM_id=2"

    def send(user, text):
        sent.append((user, text))
        return True

    monkeypatch.setattr(deals, "find", search)
    monkeypatch.setattr(router, "send", send)
    store = MonitorStore()
    store.tables["subscriptions"] = []
    return store, calls, sent


def test_deduplicates_across_restart_and_sanitizes_message(setup, monkeypatch):
    store, calls, sent = setup
    row = store.insert("subscriptions", subscription())
    assert api.Service(store).deal_monitor.run() == {"checked": 1, "notified": 1, "skipped": 0}
    user, message = sent[0]
    assert user == "user"
    assert message.startswith("New deal for IronGym:")
    assert "$25.00/mo" in message and "Groupon" in message
    assert "You pay $40.00 now." in message and "exceeds your cap" in message
    assert 'Reply "cancel IronGym" to switch, or ignore this.' in message
    assert "utm_" not in message.lower() and "?code=abc" in message
    saved = store.rows("subscriptions", id=row["id"])[0]
    assert set(saved) - set(row) == {"deals_hash"}
    assert len(saved["deals_hash"]) == 64 and saved["deals_checked_at"]
    store.update("subscriptions", {"deals_checked_at": checked_ago(25)}, id=row["id"])
    monkeypatch.setattr(deals, "find", lambda *args: "**monthly plan** – $25 per month – GROUPON https://example.test/p?code=abc&utm_campaign=another")
    assert api.Service(store).deal_monitor.run() == {"checked": 1, "notified": 0, "skipped": 0}
    assert len(sent) == 1 and calls == ["IronGym"]
    store.update("subscriptions", {"deals_checked_at": checked_ago(25)}, id=row["id"])
    monkeypatch.setattr(deals, "find", lambda *args: "New plan - $15/mo - Groupon")
    assert api.Service(store).deal_monitor.run() == {"checked": 1, "notified": 1, "skipped": 0}
    assert "$15.00/mo" in sent[1][1] and "exceeds your cap" not in sent[1][1]


def test_checks_only_active_opted_in_due_rows_and_limits_searches(setup, monkeypatch):
    store, calls, sent = setup
    for row in [
        subscription(status="cancelled"),
        subscription(status="cancel-pending"),
        subscription(deals_alerts=False),
        subscription(service="Recent", deals_checked_at=checked_ago(0.5)),
        subscription(service="Manual due", deals_checked_at=checked_ago(2)),
        subscription(service="First"),
        subscription(service="Second"),
    ]:
        store.insert("subscriptions", row)
    monitor = api.Service(store).deal_monitor
    monkeypatch.setenv("DEALS_MAX_PER_RUN", "1")
    assert monitor.run() == {"checked": 1, "notified": 1, "skipped": 4}
    assert calls == ["First"]
    assert monitor.run() == {"checked": 1, "notified": 1, "skipped": 4}
    assert calls == ["First", "Second"]
    assert monitor.run(manual=True) == {"checked": 1, "notified": 1, "skipped": 4}
    assert calls == ["First", "Second", "Manual due"]
    assert monitor.run(manual=True) == {"checked": 0, "notified": 0, "skipped": 5}
    assert len(sent) == 3


@pytest.mark.parametrize("failure", ["find", "send", "rejected", "store"])
def test_failures_contained_without_logging_payloads(setup, monkeypatch, caplog, failure):
    store, _, _ = setup
    store.insert("subscriptions", subscription())

    def fail(*args, **kwargs):
        raise RuntimeError("do not log this payload")

    if failure == "find":
        monkeypatch.setattr(deals, "find", fail)
    elif failure == "send":
        monkeypatch.setattr(router, "send", fail)
    elif failure == "rejected":
        monkeypatch.setattr(router, "send", lambda *args: False)
    else:
        monkeypatch.setattr(store, "rows", fail)
    counts = api.Service(store).deal_monitor.run()
    assert counts == {"checked": int(failure != "store"), "notified": 0, "skipped": 0}
    assert "Deal monitor" in caplog.text
    assert "do not log this payload" not in caplog.text


def test_requires_cheaper_monthly_offer(setup, monkeypatch):
    store, _, sent = setup
    store.insert("subscriptions", subscription())
    monkeypatch.setattr(deals, "find", lambda *args: (
        "Annual plan - $10/year - Source\n"
        "Equal price - $40/mo - Source\n"
        "Higher price - $50/mo - Source\n"
        "Prepaid - $10 - Source"
    ))
    assert api.Service(store).deal_monitor.run() == {"checked": 1, "notified": 0, "skipped": 0}
    assert sent == []


def test_chat_opt_out_scoped_to_user_and_inherited_by_new_subscriptions(setup):
    store, _, _ = setup
    user = store.insert("subscriptions", subscription())
    other = store.insert("subscriptions", subscription(user_ref="other"))
    client = TestClient(api.create_app(api.Service(store)))

    def chat(text):
        return client.post("/chat", json={"user_id": "user", "text": text, "channel": "web"}).json()["reply"]

    assert chat("Stop deal alerts!") == "Deal alerts are off."
    assert store.rows("subscriptions", id=other["id"])[0]["deals_alerts"] is True
    assert store.rows("subscriptions", id=user["id"])[0]["deals_alerts"] is False
    assert chat("Track Example, $40/mo, my cap is $20").startswith("Tracking Example")
    assert all(not row["deals_alerts"] for row in store.rows("subscriptions", user_ref="user"))
    assert chat("start deal alerts") == "Deal alerts are on."
    assert all(row["deals_alerts"] for row in store.rows("subscriptions", user_ref="user"))


def test_manual_endpoint_target_and_global_cooldown(setup):
    store, calls, _ = setup
    target = store.insert("subscriptions", subscription(deals_checked_at=checked_ago(2)))
    store.insert("subscriptions", subscription(service="Other"))
    client = TestClient(api.create_app(api.Service(store)))

    response = client.post("/monitor/deals/run", json={"subscription_id": target["id"]})
    assert response.status_code == 200
    assert response.json() == {"checked": 1, "notified": 1, "skipped": 0}
    assert calls == ["IronGym"]
    limited = client.post("/monitor/deals/run")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "30"


def test_manual_cooldown_shared_across_api_workers(setup, monkeypatch):
    store, _, _ = setup
    claims = iter([True, False])
    monkeypatch.setattr(store, "claim_manual_deal_run", lambda: next(claims), raising=False)
    first = TestClient(api.create_app(api.Service(store)))
    second = TestClient(api.create_app(api.Service(store)))
    assert first.post("/monitor/deals/run").status_code == 200
    assert second.post("/monitor/deals/run").status_code == 429


def test_kill_switch_disables_manual_search(setup, monkeypatch):
    store, calls, _ = setup
    store.insert("subscriptions", subscription())
    monkeypatch.setenv("DEALS_MONITOR", "off")
    client = TestClient(api.create_app(api.Service(store)))
    response = client.post("/monitor/deals/run")
    assert response.json() == {"checked": 0, "notified": 0, "skipped": 0}
    assert calls == []


def test_lifespan_polls_in_background(setup, monkeypatch):
    store, _, _ = setup
    service = api.Service(store)
    polled = Event()
    monkeypatch.setattr(api, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(service.deal_monitor, "run", polled.set)
    with TestClient(api.create_app(service)) as client:
        assert client.get("/health").status_code == 200
        assert polled.wait(2)
