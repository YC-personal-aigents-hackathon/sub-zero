"""Issue #44: the final approval carries a screenshot link, served by the agent, sent over Photon."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.contract.test_api import chat, client_for
from channels import photon

JPEG = b"\xff\xd8\xff\xe0fakejpeg"


def test_approval_has_a_served_screenshot(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREENSHOT_DIR", str(tmp_path / "shots"))
    monkeypatch.setenv("AGENT_PUBLIC_URL", "https://agent.test")
    client, store, h = client_for(tmp_path)
    service = client.app.state.service
    service.shots_dir = tmp_path / "shots"
    from tests.integration import test_loop
    monkeypatch.setattr(test_loop.Browser, "screenshot", lambda self: JPEG, raising=False)
    body = chat(client, "Cancel IronGym").json()
    ref = body["pending_approval"]["screenshot_ref"]
    assert ref.startswith("https://agent.test/screenshots/") and ref.endswith(".jpg")
    got = client.get("/screenshots/" + ref.rsplit("/", 1)[1])
    assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"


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
    assert "Reply YES." in sent[0] and "https://agent.test/screenshots/ab.jpg" in sent[0]
