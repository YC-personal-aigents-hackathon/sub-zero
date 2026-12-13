"""T036: response shapes of /chat, /approve, /ledger and /requests/{id} against contracts/agent-api.md."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.contract.test_api import chat, client_for

APPROVAL_KEYS = {"id", "request_id", "scope", "summary", "status", "channel"}


def test_chat_returns_reply_request_id_pending_approval(tmp_path):
    client, store, h = client_for(tmp_path)
    plain = chat(client, "status").json()
    assert set(plain) == {"reply", "request_id", "pending_approval"}
    assert isinstance(plain["reply"], str) and plain["request_id"] is None and plain["pending_approval"] is None
    asked = chat(client, "Cancel IronGym").json()
    assert set(asked) == {"reply", "request_id", "pending_approval"}
    assert isinstance(asked["request_id"], str) and APPROVAL_KEYS <= set(asked["pending_approval"])
    assert asked["pending_approval"]["status"] == "pending" and "Reply YES" in asked["reply"]


def test_ledger_items_have_contract_fields(tmp_path):
    client, store, h = client_for(tmp_path)
    chat(client, "Cancel IronGym")
    items = client.get("/ledger").json()
    assert isinstance(items, list) and items
    for item in items:
        assert set(item) == {"id", "service", "monthly_price", "cap", "status", "history",
                             "site_url", "login_username", "has_credentials"}
        assert item["status"] in {"active", "cancel-pending", "cancelled"}
        assert isinstance(item["history"], list)
    assert items[0]["history"], "the cancel attempt shows up in history"


def test_request_view_fields_while_waiting_and_when_done(tmp_path):
    client, store, h = client_for(tmp_path)
    asked = chat(client, "Cancel IronGym").json()
    waiting = client.get(f"/requests/{asked['request_id']}").json()
    assert set(waiting) == {"state", "outcome", "receipt", "trace_url", "recording_url"}
    assert waiting["state"] == "awaiting_approval" and waiting["outcome"] is None and waiting["receipt"] is None
    client.post("/approve", json={"approval_id": asked["pending_approval"]["id"], "decision": "approved", "channel": "web"})
    done = client.get(f"/requests/{asked['request_id']}").json()
    assert set(done) == set(waiting) and done["state"] == "done" and done["outcome"] == "pass"
    assert {"verification_evidence"} <= set(done["receipt"])


def test_approve_returns_chat_shape_and_declines(tmp_path):
    client, store, h = client_for(tmp_path)
    asked = chat(client, "Cancel IronGym").json()
    r = client.post("/approve", json={"approval_id": asked["pending_approval"]["id"], "decision": "declined", "channel": "imessage"})
    assert r.status_code == 200 and set(r.json()) == {"reply", "request_id", "pending_approval"}
    assert client.get("/ledger").json()[0]["status"] == "active"


def test_error_codes_400_404_409(tmp_path):
    client, store, h = client_for(tmp_path)
    assert client.post("/chat", json={"channel": "sms", "user_id": "u", "text": "hi"}).status_code == 400
    assert client.post("/chat", json={"channel": "web", "user_id": "u"}).status_code == 400
    assert client.get("/requests/nope").status_code == 404
    assert client.post("/approve", json={"approval_id": "nope", "decision": "approved", "channel": "web"}).status_code == 404
    asked = chat(client, "Cancel IronGym").json()
    body = {"approval_id": asked["pending_approval"]["id"], "decision": "approved", "channel": "web"}
    assert client.post("/approve", json=body).status_code == 200
    assert client.post("/approve", json=body).status_code == 409
