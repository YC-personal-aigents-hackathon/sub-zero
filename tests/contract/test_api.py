import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from copy import deepcopy

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from agent.api import Service, create_app
from tests.integration.test_loop import harness


class Store:
    def __init__(self):
        self.tables = {"subscriptions": [{"id": "gym", "user_ref": "user", "service": "IronGym", "monthly_price": 40,
                                          "cap": 20, "status": "active", "site_domain": "site.test"}]}

    def rows(self, table, **filters):
        return deepcopy([r for r in self.tables.get(table, []) if all(r.get(k) == v for k, v in filters.items())])

    def insert(self, table, row):
        self.tables.setdefault(table, []).append(deepcopy(row))
        return row

    def update(self, table, values, **filters):
        result = []
        for row in self.tables.get(table, []):
            if all(row.get(k) == v for k, v in filters.items()):
                row.update(deepcopy(values))
                result.append(deepcopy(row))
        return result


def client_for(tmp_path, **options):
    h = harness(tmp_path, **options)
    store = Store()
    service = Service(store, lambda s, r: h.deps, InMemorySaver())
    return TestClient(create_app(service)), store, h


def chat(client, text, user="user"):
    return client.post("/chat", json={"channel": "web", "user_id": user, "text": text})


def test_cancel_contract_to_receipt_and_duplicate_approval(tmp_path):
    client, store, h = client_for(tmp_path)
    response = chat(client, "Cancel IronGym")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reply", "request_id", "pending_approval"}
    aid = body["pending_approval"]["id"]
    assert "Reply YES" in body["reply"]
    assert client.get("/ledger").json()[0]["status"] == "cancel-pending"
    assert client.get(f"/requests/{body['request_id']}").json()["state"] == "awaiting_approval"
    response = client.post("/approve", json={"approval_id": aid, "decision": "approved", "channel": "web"})
    assert response.status_code == 200
    view = client.get(f"/requests/{body['request_id']}").json()
    assert set(view) == {"state", "outcome", "receipt", "trace_url", "recording_url"}
    assert view["outcome"] == "pass" and view["receipt"]
    assert client.get("/ledger").json()[0]["status"] == "cancelled"
    assert client.post("/approve", json={"approval_id": aid, "decision": "approved", "channel": "web"}).status_code == 409


def test_chat_approval_is_scoped_to_user(tmp_path):
    client, store, h = client_for(tmp_path)
    chat(client, "Cancel IronGym")
    assert chat(client, "yes", user="someone-else").json()["request_id"] is None
    assert not any(b.actions for b in h.browsers)
    assert chat(client, "no").status_code == 200
    assert client.get("/ledger").json()[0]["status"] == "active"


def test_no_route_keeps_ledger_unchanged(tmp_path):
    client, store, h = client_for(tmp_path, has_online_route=False, phone_number="555-0100")
    before = store.rows("subscriptions")
    body = chat(client, "Cancel IronGym").json()
    assert "555-0100" in body["reply"]
    assert client.get(f"/requests/{body['request_id']}").json()["outcome"] == "stopped_safely"
    assert store.rows("subscriptions") == before


def test_errors_and_cors(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_ORIGIN", "https://dashboard.test")
    client, store, h = client_for(tmp_path)
    assert client.post("/chat", json={"text": "hi"}).status_code == 400
    assert client.post("/chat", content="{").status_code == 400
    assert client.post("/approve", json={"approval_id": "missing", "decision": "approved", "channel": "web"}).status_code == 404
    assert client.get("/requests/missing").status_code == 404
    assert chat(client, "Cancel Missing").status_code == 404
    assert chat(client, "hello").json()["pending_approval"] is None
    response = client.options("/chat", headers={"Origin": "https://dashboard.test", "Access-Control-Request-Method": "POST"})
    assert response.headers["access-control-allow-origin"] == "https://dashboard.test"


def test_unconfigured_runtime_fails_before_creating_request():
    store = Store()
    client = TestClient(create_app(Service(store)))
    assert chat(client, "Cancel IronGym").status_code == 503
    assert not store.rows("cancel_requests")


def test_cap_change_only_on_explicit_command(tmp_path):
    client, store, h = client_for(tmp_path)
    chat(client, "what if I set my IronGym cap to $100")
    assert store.rows("subscriptions")[0]["cap"] == 20
    assert chat(client, "Set my IronGym cap to $35").status_code == 200
    assert store.rows("subscriptions")[0]["cap"] == 35
    assert store.rows("events")[0]["payload"]["action"] == "update_cap"


def test_deal_search_on_marketplaces_uses_single_tracked_subscription_cap(tmp_path, monkeypatch):
    from agent import deals
    seen = {}
    def fake_find(question, service=None, price=None, cap=None):
        seen.update(question=question, service=service, price=price, cap=cap)
        return "Groupon - $17 - groupon.com"
    monkeypatch.setattr(deals, "find", fake_find)
    client, store, h = client_for(tmp_path)
    for question in ("find me cheaper gym alternatives on groupon",
                     "find me cheaper gym alternatives on ClassPass",
                     "Any deals for IronGym on ClassPass"):
        seen.clear()
        response = chat(client, question)
        assert response.status_code == 200 and "Groupon - $17" in response.json()["reply"]
        assert seen == {"question": question, "service": "IronGym", "price": 40, "cap": 20}


def test_track_then_status_through_chat(tmp_path):
    client, store, h = client_for(tmp_path)
    real_insert = store.insert
    store.insert = lambda table, row: real_insert(table, {"id": f"id{len(store.tables.get(table, []))}", **row})  # DB assigns ids
    r = chat(client, "Track NetBox, $15/mo, my cap is $15", user="newuser")
    assert r.status_code == 200 and "Tracking NetBox" in r.json()["reply"]
    assert set(r.json()) == {"reply", "request_id", "pending_approval"}
    row = [s for s in store.tables["subscriptions"] if s["user_ref"] == "newuser"][0]
    assert (row["service"], row["monthly_price"], row["cap"], row["status"]) == ("NetBox", 15.0, 15.0, "active")
    assert [s["service"] for s in client.get("/ledger").json() if s["service"] == "NetBox"] == ["NetBox"]
    status = chat(client, "What is my status?", user="newuser").json()["reply"]
    assert "NetBox: $15.00/month; cap $15.00; active." in status
    assert "monthly_price" not in status and "history" not in status and "{" not in status
    specific = chat(client, "Status of NetBox", user="newuser").json()["reply"]
    assert "NetBox" in specific and "IronGym" not in specific
    # missing fields: asks, creates nothing
    n = len(store.tables["subscriptions"])
    assert "spending cap" in chat(client, "Track Foo, $9/mo", user="newuser").json()["reply"]
    assert len(store.tables["subscriptions"]) == n


def test_ledger_filters_by_user_id_for_the_dashboard(tmp_path):
    """Each dashboard browser has its own user id: /ledger?user_id= returns only that user's rows."""
    client, store, h = client_for(tmp_path)
    real_insert = store.insert
    store.insert = lambda table, row: real_insert(table, {"id": f"id{len(store.tables.get(table, []))}", **row})
    chat(client, "Track NetBox, $15/mo, my cap is $15", user="web-judge-a")
    assert [s["service"] for s in client.get("/ledger", params={"user_id": "web-judge-a"}).json()] == ["NetBox"]
    assert [s["service"] for s in client.get("/ledger", params={"user_id": "web-judge-b"}).json()] == []
    assert {s["service"] for s in client.get("/ledger").json()} == {"IronGym", "NetBox"}   # no filter: unchanged

def test_status_for_user_without_subscriptions_is_plain_language(tmp_path):
    client, store, _ = client_for(tmp_path)
    reply = chat(client, "What's my status?", user="newuser").json()["reply"]
    assert reply == "You aren't tracking any subscriptions yet. Say what you'd like to track and your spending cap."
