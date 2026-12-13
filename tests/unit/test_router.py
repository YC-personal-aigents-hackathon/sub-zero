from channels import photon, router, web


def test_routes_web_and_photon(monkeypatch):
    got = []
    monkeypatch.setattr(web, "send", lambda u, t, i=None: got.append(("web", u, t, i)))
    monkeypatch.setattr(photon, "send", lambda u, t, i=None: got.append(("photon", u, t, i)))
    assert router.send("web-abc", "hi", "http://s") and router.send("+15551230000", "yo")
    assert got == [("web", "web-abc", "hi", "http://s"), ("photon", "+15551230000", "yo", None)]
    assert router.channel_for("web-x") == "web" and router.channel_for("a@b.com") == "imessage"


def test_failed_send_returns_false_and_logs_no_content(monkeypatch, caplog):
    def boom(*a): raise LookupError("no Photon conversation known for 'secret-user-handle'")
    monkeypatch.setattr(photon, "send", boom)
    assert router.send("+1555", "my password is hunter2") is False
    assert "hunter2" not in caplog.text and "secret-user-handle" not in caplog.text
