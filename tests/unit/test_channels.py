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
    web._outbox.clear(); web._sessions.clear(); photon._pending.clear()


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
    assert sent[-1] == ("+15551230000", "On it") and out == "On it"


def test_duplicate_delivery_is_ignored():
    sent = []
    f = dict(chat_fn=lambda *a: {"reply": "x"}, send_fn=lambda u, t: sent.append(t))
    photon.handle_inbound(msg("dup"), **f); photon.handle_inbound(msg("dup"), **f)
    assert sent.count("x") == 1


def test_agent_error_becomes_apology_not_crash():
    sent = []
    def boom(*a): raise RuntimeError("api down")
    photon.handle_inbound(msg(), chat_fn=boom, send_fn=lambda u, t: sent.append(t))
    assert "error" in sent[-1].lower()


def test_image_always_sent_as_link_in_text_and_no_attachment_by_default(monkeypatch):
    monkeypatch.delenv("PHOTON_SEND_ATTACHMENTS", raising=False)
    photon.handle_inbound(msg(), chat_fn=lambda *a: {"reply": ""}, send_fn=lambda *a: None)
    texts = []
    photon.send("+15551230000", "Cancel IronGym? Reply YES.", "https://x/shot.png",
                send_fn=lambda sp, se, text, key: texts.append((sp, se, text, key)),
                image_fn=lambda *a: pytest.fail("attachments are opt-in"),
                lookup_fn=lambda u: pytest.fail("should not look up"))
    assert len(texts) == 1
    assert texts[0][:2] == ("spc_1", "usr_agent")
    assert texts[0][2] == "Cancel IronGym? Reply YES.\n\nScreenshot: https://x/shot.png"


def test_attachment_is_extra_when_opted_in_and_failure_is_harmless(monkeypatch):
    monkeypatch.setenv("PHOTON_SEND_ATTACHMENTS", "1")
    texts, imgs = [], []
    photon.send("u", "hi", "https://x/s.png", send_fn=lambda sp, se, t, k: texts.append(t),
                image_fn=lambda sp, se, ref, k: imgs.append(ref), lookup_fn=lambda u: ("s", "a"))
    assert texts == ["hi\n\nScreenshot: https://x/s.png"] and imgs == ["https://x/s.png"]
    def refuse(*a): raise RuntimeError("422")
    photon.send("u", "hi", "https://x/s.png", send_fn=lambda *a: None, image_fn=refuse, lookup_fn=lambda u: ("s", "a"))


def test_no_image_means_no_image_call(monkeypatch):
    monkeypatch.setenv("PHOTON_SEND_ATTACHMENTS", "1")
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
def client():
    app = FastAPI(); app.include_router(web.router)
    return TestClient(app)


def login(client):
    tok = client.post("/web/session").json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def uid(h):
    return web.user_for(h["Authorization"])


def test_session_required(client):
    assert client.post("/web/chat", json={"text": "hi"}).status_code == 401
    assert client.get("/web/messages").status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/web/chat", json={"text": "hi"}, headers=bad).status_code == 401
    assert client.get("/web/messages", headers=bad).status_code == 401


def test_web_chat_uses_server_side_user_id_never_client_supplied(client, monkeypatch):
    seen = []
    monkeypatch.setattr(web, "chat_fn", lambda c, u, t: seen.append((c, u, t)) or {"reply": "ok"})
    h = login(client)
    # a hostile client tries to act as someone else
    r = client.post("/web/chat", json={"text": "cancel IronGym", "user_id": "victim"}, headers=h)
    assert r.status_code == 200
    assert seen == [("web", uid(h), "cancel IronGym")] and uid(h) != "victim"


def test_web_chat_validates_and_maps_agent_failure(client, monkeypatch):
    h = login(client)
    assert client.post("/web/chat", json={"text": "  "}, headers=h).status_code == 400
    assert client.post("/web/chat", json={}, headers=h).status_code == 422
    def boom(*a): raise RuntimeError
    monkeypatch.setattr(web, "chat_fn", boom)
    assert client.post("/web/chat", json={"text": "hi"}, headers=h).status_code == 502


def test_outbox_is_isolated_per_session(client):
    a, b = login(client), login(client)
    web.send(uid(a), "Cancel IronGym? Reply YES.", "http://shot")
    web.send(uid(b), "other user's receipt")
    web.send(uid(a), "Receipt")
    got = client.get("/web/messages", headers=a).json()
    assert [m["text"] for m in got] == ["Cancel IronGym? Reply YES.", "Receipt"]
    assert got[0]["image_ref"] == "http://shot"
    assert [m["text"] for m in client.get(f"/web/messages?after={got[0]['id']}", headers=a).json()] == ["Receipt"]
    assert [m["text"] for m in client.get("/web/messages", headers=b).json()] == ["other user's receipt"]


def test_failed_send_does_not_raise_or_rerun_agent_and_retry_only_resends():
    runs, sent = [], []
    state = {"fail": True}
    def flaky(u, t):
        if state["fail"]: raise ConnectionError("photon down")
        sent.append((u, t))
    out = photon.handle_inbound(msg("m9"), chat_fn=lambda *a: runs.append(1) or {"reply": "Cancelled"}, send_fn=flaky)
    assert out == "Cancelled" and runs == [1] and len(photon._pending) == 1
    # redelivery of the same event must not rerun the agent
    photon.handle_inbound(msg("m9"), chat_fn=lambda *a: runs.append(1) or {"reply": "x"}, send_fn=flaky)
    assert runs == [1]
    assert photon.retry_pending(flaky) == 1          # still failing, stays parked
    state["fail"] = False
    assert photon.retry_pending(flaky) == 0          # delivered
    assert sent == [("+15551230000", "Cancelled")] and runs == [1]


def test_adapters_never_log_message_content(capsys):
    secret = "my password is hunter2-SECRET"
    photon.handle_inbound(msg(text=secret), chat_fn=lambda *a: {"reply": "echo " + secret}, send_fn=lambda *a: None)
    web.send("u", secret)
    def boom(u, t): raise RuntimeError("down")
    photon.handle_inbound(msg("m2", text=secret), chat_fn=lambda *a: {"reply": "echo " + secret}, send_fn=boom)
    out = capsys.readouterr()
    assert "hunter2" not in out.out + out.err


def test_cursor_roundtrip_and_bad_files(tmp_path):
    f = str(tmp_path / "cur")
    assert photon.load_cursor(f) == 0                       # missing file: start from new events
    photon.save_cursor(41, f); photon.save_cursor(42, f)
    assert photon.load_cursor(f) == 42
    (tmp_path / "cur").write_text("garbage"); assert photon.load_cursor(f) == 0
    (tmp_path / "cur").write_text("-5"); assert photon.load_cursor(f) == 0
    photon.save_cursor(7, str(tmp_path / "no" / "such" / "dir"))   # unwritable: must not raise
    assert not (tmp_path / "cur.tmp").exists()


def test_cursor_file_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTON_CURSOR_FILE", str(tmp_path / "c"))
    photon.save_cursor(9)
    assert photon.load_cursor() == 9


def test_pending_reply_survives_restart_without_rerunning_agent(tmp_path):
    path = str(tmp_path / "cursor")
    user = "+15551230000"
    photon._pending.clear()
    photon._routes.clear()
    photon._seen.clear()
    photon._routes[user] = ("space", "agent")
    photon._pending["m9"] = (user, "Cancelled; renewal is off.")
    assert photon.save_cursor(9, path)
    assert photon.save_pending(path)
    assert (tmp_path / "cursor").stat().st_mode & 0o777 == 0o600

    # New process: restore its delivery route, retry only the reply and keep the cursor.
    photon._pending.clear()
    photon._routes.clear()
    photon._seen.clear()
    assert photon.load_cursor(path) == 9
    restored = photon.load_pending(path)
    photon._pending.update(restored)
    photon._seen.update(restored)
    assert photon._routes[user] == ("space", "agent") and "m9" in photon._seen
    runs = []
    assert photon.handle_inbound(
        msg("m9"), chat_fn=lambda *args: runs.append(args) or {"reply": "unexpected"}
    ) is None
    assert runs == []
    sent = []
    assert photon.retry_pending(lambda uid, text: sent.append((uid, text))) == 0
    assert sent == [(user, "Cancelled; renewal is off.")]
    assert photon.save_pending(path)
    assert photon.load_pending(path) == {}
    assert photon.load_cursor(path) == 9


def test_web_bounds_sessions_text_and_outbox():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import channels.web as w
    w._sessions.clear(); w._outbox.clear()
    w.chat_fn = lambda ch, u, t: {"reply": "ok"}
    app = FastAPI(); app.include_router(w.router); c = TestClient(app)
    first = c.post("/web/session").json()["token"]
    assert c.post("/web/chat", json={"text": "x" * (w.MAX_TEXT + 1)},
                  headers={"Authorization": "Bearer " + first}).status_code == 413
    old = w.MAX_SESSIONS
    w.MAX_SESSIONS = 3
    try:
        for _ in range(5):
            c.post("/web/session")
        assert len(w._sessions) == 3
        assert c.post("/web/chat", json={"text": "hi"}, headers={"Authorization": "Bearer " + first}).status_code == 401
    finally:
        w.MAX_SESSIONS = old
    for i in range(w.MAX_OUTBOX + 50):
        w.send("web-u", str(i))
    assert len(w.messages_since("web-u")) == w.MAX_OUTBOX


def test_photon_handle_cannot_claim_a_web_session_id():
    from channels.photon import parse_inbound
    msg = {"id": "m1", "platform": "imessage", "sentBy": {"kind": "human", "handle": "web-abc123"},
           "content": {"type": "text", "text": "YES"}, "space": {"id": "s"}, "receivedBy": {"id": "r"}}
    assert parse_inbound(msg) is None
    msg["sentBy"]["handle"] = "+15129470245"
    assert parse_inbound(msg) is not None


def test_photon_acknowledges_slow_requests_immediately():
    from channels import photon
    sent = []
    def msg(i, text):
        return {"id": i, "platform": "imessage", "sentBy": {"kind": "human", "handle": "+15551239999"},
                "content": {"type": "text", "text": text}, "space": {"id": "s"}, "receivedBy": {"id": "r"}}
    for i, text, slow in [("a1", "Cancel IronGym", True), ("a2", "YES", True), ("a3", "status", False)]:
        sent.clear()
        photon.handle_inbound(msg(i, text), chat_fn=lambda c, u, t: {"reply": "final"}, send_fn=lambda u, t: sent.append(t))
        assert (sent[0].startswith("Working on it") and sent[-1] == "final") if slow else sent == ["final"]
