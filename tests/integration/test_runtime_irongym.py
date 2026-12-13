"""The production wiring (agent/runtime.py + agent/main.py) end to end, with the REAL pieces:
the real FastAPI app, real LangGraph loop, real browser wrapper in a local Chromium, real
IronGym adapter and mock-site server. Only the model (scripted), the database (in-memory) and
the checkpointer (in-memory) are stand-ins. This is the closest thing to the demo that runs
without keys:   uv run pytest tests/integration/test_runtime_irongym.py -q   (~30 s)

It drives the web chat, so it also covers session auth and the in-process chat handler.
"""
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from adapters.irongym import MockGymAdapter
from agent import main, runtime
from mocksites.server import USER_EMAIL, USER_PASSWORD
from tests.integration.test_loop_irongym import base_url, scripted_model  # noqa: F401  (fixture + script)
from tests.integration.test_cancel_irongym import make_store


@pytest.fixture
def client(base_url, monkeypatch, tmp_path):
    monkeypatch.setenv("MOCKSITE_URL", base_url)           # tracked domain == the site the browser opens
    monkeypatch.setenv("VAULT_EMAIL", USER_EMAIL)
    monkeypatch.setenv("VAULT_PASSWORD", USER_PASSWORD)
    monkeypatch.setenv("MODEL_LOOP", "scripted")
    monkeypatch.setenv("MAX_STEPS", "40")
    store = make_store()
    service = runtime.create_service(
        store=store, checkpointer=InMemorySaver(),
        factory=lambda s, r: runtime.dependency_factory(s, r, model=scripted_model(), backend="local",
                                                  site=MockGymAdapter("irongym", base_url=base_url)))
    return TestClient(main.create(service)), store


def chat(client, token, text):
    r = client.post("/web/chat", json={"text": text}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    return r.json()


def test_web_chat_to_verified_cancel_with_real_browser(client):
    client, store = client
    token = client.post("/web/session").json()["token"]
    assert "Tracking IronGym" in chat(client, token, "Track IronGym, $40/mo, my cap is $20")["reply"]

    asked = chat(client, token, "Cancel IronGym")
    assert asked["pending_approval"], asked
    assert "Cancel IronGym?" in asked["reply"] and "Reply YES" in asked["reply"]
    assert client.get("/ledger").json()[0]["status"] == "cancel-pending"

    chat(client, token, "yes")
    view = client.get(f"/requests/{asked['request_id']}").json()
    assert view["state"] == "done" and view["outcome"] == "pass", view
    assert client.get("/ledger").json()[0]["status"] == "cancelled"
    assert USER_PASSWORD not in str(store.tables) and USER_PASSWORD not in str(view)
    assert [a["channel"] for a in store.rows("approvals")] == ["web"]


def test_web_chat_error_codes_come_through_unchanged(client):
    client, _ = client
    token = client.post("/web/session").json()["token"]
    r = client.post("/web/chat", json={"text": "Cancel Nonexistent"}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404                              # not rewritten to 502


def test_unknown_adapter_fails_clearly():
    with pytest.raises(RuntimeError, match="no site adapter"):
        runtime.dependency_factory({"adapter": "nosuchsite"}, {"id": "r1"})
