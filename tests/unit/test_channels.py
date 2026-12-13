import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from channels import photon, web


def msg(i="m1", text="Cancel IronGym", handle="+15551230000", platform="imessage", kind="human", ctype="text"):
    return {
        "id": i, "platform": platform,
        "sentBy": {"kind": kind, "handle": handle},
        "receivedBy": {"id": "usr_agent"},
        "space": {"id": "spc_1"},
        "content": {"type": ctype, "format": "plain", "text": text},
    }


@pytest.fixture(autouse=True)
def reset():
    photon._routes.clear(); photon._seen.clear()
    web._outbox.clear()


def test_parse_inbound_accepts_human_text_only():
    got = photon.parse_inbound(msg())
    assert (got.user_id, got.text, got.space_id, got.sender_id) == ("+15551230000", "Cancel IronGym", "spc_1", "usr_agent")
    assert photon.parse_inbound(msg(platform="email")) is None
    assert photon.parse_inbound(msg(kind="agent")) is None
    assert photon.parse_inbound(msg(ctype="typing")) is None
    assert photon.parse_inbound(msg(text="   ")) is None
    assert photon.parse_inbound({"junk": 1}) is None


def test_inbound_calls_chat_with_imessage_channel_and_sends_reply():
    calls, sent = [], []
    out = photon.handle_inbound(
        msg(), chat_fn=lambda c, u, t: calls.append((c, u, t)) or {"reply": "On it"},
        send_fn=lambda u, t: sent.append((u, t)),
    )
    assert calls == [("imessage", "+15551230000", "Cancel IronGym")]
    assert sent == [("+15551230000", "On it")] and out == "On it"


def test_duplicate_delivery_is_ignored():
    sent = []
    f = dict(chat_fn=lambda *a: {"reply": "x"}, send_fn=lambda u, t: sent.append(t))
    photon.handle_inbound(msg("dup"), **f); photon.handle_inbound(msg("dup"), **f)
    assert len(sent) == 1


def test_agent_error_becomes_apology_not_crash():
    sent = []
    def boom(*a): raise RuntimeError("api down")
    photon.handle_inbound(msg(), chat_fn=boom, send_fn=lambda u, t: sent.append(t))
    assert "error" in sent[0].lower()


def test_send_text_then_image_attachment():
    photon.handle_inbound(msg(), chat_fn=lambda *a: {"reply": ""}, send_fn=lambda *a: None)
    texts, imgs = [], []
    photon.send("+15551230000", "Cancel IronGym? Reply YES.", "https://x/shot.png",
                send_fn=lambda sp, se, text, key: texts.append((sp, se, text, key)),
                image_fn=lambda sp, se, ref, key: imgs.append((sp, se, ref, key)),
                lookup_fn=lambda u: pytest.fail("should not look up"))
    assert texts == [("spc_1", "usr_agent", "Cancel IronGym? Reply YES.", texts[0][3])]
    assert imgs[0][:3] == ("spc_1", "usr_agent", "https://x/shot.png")


def test_image_refused_falls_back_to_link():
    texts = []
    def refuse(*a): raise RuntimeError("422 UNSUPPORTED_CONTENT")
    photon.send("u", "hi", "https://x/s.png", send_fn=lambda sp, se, t, k: texts.append(t),
                image_fn=refuse, lookup_fn=lambda u: ("s", "a"))
    assert texts == ["hi", "Screenshot: https://x/s.png"]


def test_no_image_means_no_image_call():
    photon.send("u", "hi", send_fn=lambda *a: None, image_fn=lambda *a: pytest.fail("no image"),
                lookup_fn=lambda u: ("s", "a"))


def test_send_looks_up_route_after_restart_and_fails_for_unknown_user():
    calls = []
    photon.send("u", "hi", send_fn=lambda *a: calls.append(a), lookup_fn=lambda u: ("s", "a"))
    assert calls[0][:3] == ("s", "a", "hi")
    with pytest.raises(LookupError):
        photon.send("nobody", "hi", send_fn=lambda *a: None, lookup_fn=lambda u: None)


def test_send_key_is_stable_for_retries():
    keys = []
    for _ in range(2):
        photon.send("u", "same", send_fn=lambda sp, se, t, k: keys.append(k), lookup_fn=lambda u: ("s", "a"))
    assert keys[0] == keys[1]


# --- web adapter ---

@pytest.fixture
def client(monkeypatch):
    app = FastAPI(); app.include_router(web.router)
    return TestClient(app)


def test_web_chat_forwards_with_web_channel(client, monkeypatch):
    seen = []
    monkeypatch.setattr(web, "chat_fn", lambda c, u, t: seen.append((c, u, t)) or {"reply": "ok", "request_id": None, "pending_approval": None})
    r = client.post("/web/chat", json={"user_id": "u1", "text": "status"})
    assert r.status_code == 200 and r.json()["reply"] == "ok"
    assert seen == [("web", "u1", "status")]


def test_web_chat_validates_and_maps_agent_failure(client, monkeypatch):
    assert client.post("/web/chat", json={"user_id": "u1", "text": "  "}).status_code == 400
    assert client.post("/web/chat", json={"text": "hi"}).status_code == 422
    def boom(*a): raise RuntimeError
    monkeypatch.setattr(web, "chat_fn", boom)
    assert client.post("/web/chat", json={"user_id": "u1", "text": "hi"}).status_code == 502


def test_web_outbox_polling(client):
    web.send("u1", "Cancel IronGym? Reply YES.", "http://shot")
    web.send("u2", "other")
    web.send("u1", "Receipt")
    got = client.get("/web/messages/u1").json()
    assert [m["text"] for m in got] == ["Cancel IronGym? Reply YES.", "Receipt"]
    assert got[0]["image_ref"] == "http://shot"
    assert [m["text"] for m in client.get(f"/web/messages/u1?after={got[0]['id']}").json()] == ["Receipt"]
    assert client.get("/web/messages/nobody").json() == []


def test_adapters_never_log_message_content(capsys):
    secret = "my password is hunter2-SECRET"
    photon.handle_inbound(msg(text=secret), chat_fn=lambda *a: {"reply": "echo " + secret}, send_fn=lambda *a: None)
    web.send("u", secret)
    out = capsys.readouterr()
    assert "hunter2" not in out.out + out.err
