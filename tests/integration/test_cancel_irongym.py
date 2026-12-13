"""T022: the whole cancel story through the real API, with a scripted fake model.

track in chat -> cancel -> approval request -> reply YES in chat -> verified off -> receipt,
ledger `cancelled`, and the approval is recorded against the channel it came from.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from agent.api import Service, create_app
from tests.contract.test_api import Store
from tests.integration.test_loop import harness


def make_store():
    store = Store()
    store.tables["subscriptions"].clear()
    real_insert = store.insert
    store.insert = lambda table, row: real_insert(table, {"id": f"{table}-{len(store.tables.get(table, []))}", **row}) if "id" not in row else real_insert(table, row)
    return store


def make_client(tmp_path, **options):
    h = harness(tmp_path, **options)
    store = make_store()
    service = Service(store, lambda s, r: h.deps, InMemorySaver())
    return TestClient(create_app(service)), store, h


def say(client, text, channel="imessage", user="+15551230000"):
    r = client.post("/chat", json={"channel": channel, "user_id": user, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_track_cancel_yes_verified_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCKSITE_URL", "https://site.test")  # tracked domain must equal the site the browser opens (P4)
    client, store, h = make_client(tmp_path)
    assert "Tracking IronGym" in say(client, "Track IronGym, $40/mo, my cap is $20")["reply"]
    assert client.get("/ledger").json()[0]["status"] == "active"

    asked = say(client, "Cancel IronGym")
    assert asked["pending_approval"] and "Reply YES" in asked["reply"]
    assert client.get("/ledger").json()[0]["status"] == "cancel-pending"
    assert not any(b.actions for b in h.browsers), "nothing is clicked before approval"

    done = say(client, "yes")                                   # approval given in chat, not the button
    view = client.get(f"/requests/{asked['request_id']}").json()
    assert view["state"] == "done" and view["outcome"] == "pass"
    assert view["receipt"]["verification_evidence"] == "renewal off"
    assert client.get("/ledger").json()[0]["status"] == "cancelled"
    assert [a["channel"] for a in store.rows("approvals")] == ["imessage"]
    assert len(h.browsers) == 2, "approval resumes in a fresh browser session"
    assert say(client, "yes")["request_id"] is None             # a stray YES afterwards does nothing
