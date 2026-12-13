"""Issue #44: the final approval carries a screenshot link, served by the agent, sent over Photon."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.contract.test_api import chat, client_for
from channels import photon

JPEG = b"\xff\xd8\xff\xe0fakejpeg"


def _asked(tmp_path, monkeypatch, public="https://agent.test"):
    monkeypatch.setenv("SCREENSHOT_DIR", str(tmp_path / "shots"))
    if public:
        monkeypatch.setenv("AGENT_PUBLIC_URL", public)
    else:
        monkeypatch.delenv("AGENT_PUBLIC_URL", raising=False)
    client, store, h = client_for(tmp_path)
    client.app.state.service.shots_dir = tmp_path / "shots"
    from tests.integration import test_loop
    monkeypatch.setattr(test_loop.Browser, "screenshot", lambda self: JPEG, raising=False)
    return client, store, chat(client, "Cancel IronGym").json()


def test_reply_has_a_signed_link_and_the_table_keeps_only_a_file_name(tmp_path, monkeypatch):
    client, store, body = _asked(tmp_path, monkeypatch)
    url = body["pending_approval"]["screenshot_ref"]
    assert url.startswith("https://agent.test/screenshots/") and "sig=" in url and "exp=" in url
    stored = store.tables["approvals"][0]["screenshot_ref"]
    assert "http" not in stored and "sig" not in stored          # anon readers get no usable link
    path = url.replace("https://agent.test", "")
    got = client.get(path)
    assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"


def test_screenshot_needs_a_valid_unexpired_signature(tmp_path, monkeypatch):
    client, store, body = _asked(tmp_path, monkeypatch)
    name = store.tables["approvals"][0]["screenshot_ref"]
    url = body["pending_approval"]["screenshot_ref"].replace("https://agent.test", "")
    assert client.get(f"/screenshots/{name}").status_code == 404                      # bare name: no access
    assert client.get(f"/screenshots/{name}?exp=9999999999&sig=" + "0" * 64).status_code == 404
    assert client.get(url[:-1] + ("0" if url[-1] != "0" else "1")).status_code == 404   # tampered signature
    monkeypatch.setattr("time.time", lambda: 4_000_000_000)
    assert client.get(url).status_code == 404                                           # expired


def test_without_a_public_url_there_is_no_link_not_a_relative_one(tmp_path, monkeypatch):
    client, store, body = _asked(tmp_path, monkeypatch, public=None)
    assert body["pending_approval"]["screenshot_ref"] is None


def test_screenshot_route_rejects_path_tricks(tmp_path):
    client, store, h = client_for(tmp_path)
    for bad in ["..%2Fsecret.png", "x.png", "a" * 32 + ".txt"]:
        assert client.get("/screenshots/" + bad).status_code in (404, 400)


def test_photon_sends_the_screenshot_link_with_the_approval():
    sent = []
    msg = {"id": "m1", "platform": "imessage", "sentBy": {"kind": "human", "handle": "+15551230000"},
           "content": {"type": "text", "text": "Cancel IronGym"}, "space": {"id": "s"}, "receivedBy": {"id": "r"}}
    photon._seen.discard("m1")
    chat_fn = lambda c, u, t: {"reply": "Cancel IronGym? Reply YES.",
                               "pending_approval": {"screenshot_ref": "https://agent.test/screenshots/ab.jpg"}}
    photon.handle_inbound(msg, chat_fn=chat_fn, send_fn=lambda u, t: sent.append(t))
    assert "Working on it" in sent[0]
    assert "Reply YES." in sent[-1] and "https://agent.test/screenshots/ab.jpg" in sent[-1]
