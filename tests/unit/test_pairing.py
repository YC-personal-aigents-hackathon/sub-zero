import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from channels import pairing, web


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    pairing._paired_sessions.clear(); pairing._new_pairings = 0
    web._sessions.clear()
    monkeypatch.setenv("MAX_PAIRINGS", "10")


@pytest.mark.parametrize("raw,clean", [("+1 (415) 555-0123", "+14155550123"), (" +14155550123 ", "+14155550123"),
                                       ("Me@Example.com", "me@example.com")])
def test_normalize_accepts_phone_and_email(raw, clean):
    assert pairing.normalize_handle(raw) == clean


@pytest.mark.parametrize("raw", ["", "4155550123", "+0123", "hello", "+1415", "a@b", "x" * 300 + "@a.com", "+1415555012345678"])
def test_normalize_rejects_bad_input(raw):
    with pytest.raises(ValueError):
        pairing.normalize_handle(raw)


def test_existing_assignment_is_reused_and_takes_no_seat():
    out = pairing.pair("+14155550123", list_fn=lambda p: [{"handle": "+14155550123", "assignedPhoneNumber": "+16282634622"}],
                       create_fn=lambda *a: pytest.fail("must not create"))
    assert out == {"number": "+16282634622", "already_paired": True} and pairing._new_pairings == 0


def test_new_assignment_created_once_with_chosen_platform():
    seen = []
    out = pairing.pair("+14155550123", "whatsapp", list_fn=lambda p: [],
                       create_fn=lambda p, h: seen.append((p, h)) or {"assignedPhoneNumber": "+16283581794"})
    assert seen == [("whatsapp", "+14155550123")] and out == {"number": "+16283581794", "already_paired": False}


def test_global_cap_and_failed_create_does_not_burn_a_seat(monkeypatch):
    monkeypatch.setenv("MAX_PAIRINGS", "1")
    def boom(*a): raise RuntimeError("photon 403")
    with pytest.raises(RuntimeError):
        pairing.pair("+14155550123", list_fn=lambda p: [], create_fn=boom)
    assert pairing._new_pairings == 0
    pairing.pair("+14155550123", list_fn=lambda p: [], create_fn=lambda *a: {"assignedPhoneNumber": "+1"})
    with pytest.raises(PermissionError):
        pairing.pair("+14155550124", list_fn=lambda p: [], create_fn=lambda *a: {"assignedPhoneNumber": "+1"})


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(pairing, "_list", lambda p: [])
    monkeypatch.setattr(pairing, "_create", lambda p, h: {"assignedPhoneNumber": "+16282634622"})
    app = FastAPI(); app.include_router(web.router); app.include_router(pairing.router)
    return TestClient(app)


def login(c):
    return {"Authorization": "Bearer " + c.post("/web/session").json()["token"]}


def test_pair_requires_session_and_validates(client):
    assert client.post("/web/pair", json={"handle": "+14155550123"}).status_code == 401
    h = login(client)
    assert client.post("/web/pair", json={"handle": "nope"}, headers=h).status_code == 400
    assert client.post("/web/pair", json={"handle": "+14155550123", "platform": "sms"}, headers=h).status_code == 400


def test_pair_returns_number_and_instructions_then_blocks_a_second_one(client):
    h = login(client)
    r = client.post("/web/pair", json={"handle": "+1 415 555 0123"}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["number"] == "+16282634622" and body["already_paired"] is False and "+16282634622" in body["instructions"]
    assert client.post("/web/pair", json={"handle": "+14155550199"}, headers=h).status_code == 409
    assert client.post("/web/pair", json={"handle": "+14155550199"}, headers=login(client)).status_code == 200


def test_photon_failure_is_a_clean_502_not_a_leak(client, monkeypatch):
    def boom(*a): raise RuntimeError("secret key pho_sk_123 rejected")
    monkeypatch.setattr(pairing, "_create", boom)
    r = client.post("/web/pair", json={"handle": "+14155550123"}, headers=login(client))
    assert r.status_code == 502 and "pho_sk" not in r.text


def test_mount_channels_gives_web_chat_and_pairing_on_the_real_app(tmp_path, monkeypatch):
    """Same wiring agent/runtime.py uses: real create_app + real Service, web chat in-process."""
    from langgraph.checkpoint.memory import InMemorySaver

    from agent.api import Service, create_app
    from agent.channels_setup import mount_channels
    from tests.contract.test_api import Store
    from tests.integration.test_loop import harness

    monkeypatch.setenv("MOCKSITE_URL", "https://site.test")
    monkeypatch.setattr(pairing, "_list", lambda p: [])
    monkeypatch.setattr(pairing, "_create", lambda p, h: {"assignedPhoneNumber": "+16282634622"})
    h, store = harness(tmp_path), Store()
    store.tables["subscriptions"].clear()
    real_insert = store.insert  # the real database assigns ids
    store.insert = lambda t, row: real_insert(t, row if "id" in row else {"id": f"{t}-{len(store.tables.get(t, []))}", **row})
    service = Service(store, lambda s, r: h.deps, InMemorySaver())
    app = create_app(service)
    mount_channels(app, service)
    c = TestClient(app)
    hdr = {"Authorization": "Bearer " + c.post("/web/session").json()["token"]}

    assert c.post("/web/pair", json={"handle": "+14155550123"}, headers=hdr).json()["number"] == "+16282634622"
    assert "Tracking IronGym" in c.post("/web/chat", json={"text": "Track IronGym, $40/mo, my cap is $20"}, headers=hdr).json()["reply"]
    asked = c.post("/web/chat", json={"text": "Cancel IronGym"}, headers=hdr).json()
    assert asked["pending_approval"] and "Reply YES" in asked["reply"]
    c.post("/web/chat", json={"text": "yes"}, headers=hdr)
    assert c.get(f"/requests/{asked['request_id']}").json()["outcome"] == "pass"
    # the agent's own errors pass through, and the browser may send Authorization (CORS preflight)
    assert c.post("/web/chat", json={"text": "Cancel Nope"}, headers=hdr).status_code == 404
    pre = c.options("/web/chat", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
                                          "Access-Control-Request-Headers": "authorization,content-type"})
    assert pre.status_code == 200 and "authorization" in pre.headers["access-control-allow-headers"].lower()
