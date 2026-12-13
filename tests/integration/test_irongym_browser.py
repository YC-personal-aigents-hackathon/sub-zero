"""IronGym cancel flow driven through agent/browser.py with a real local browser (T013 + T009).
Scripted clicks stand in for the model. ~10 s, no keys.
    .venv/bin/python -m pytest tests/integration/test_irongym_browser.py -q
"""
import threading
import time

import pytest
import uvicorn

from agent.browser import Action, Browser
from mocksites import server
from mocksites.server import USER_EMAIL, USER_PASSWORD


@pytest.fixture(scope="module")
def base_url():
    config = uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error")
    srv = uvicorn.Server(config)
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.05)
    port = srv.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}/irongym"
    srv.should_exit = True


def pick(obs, text, role):
    return next(e for e in obs.elements if text.lower() in e.text.lower() and e.role == role)


def step(b, obs, text, role, kind="click", value=None):
    r = b.act_action(Action(type=kind, target=pick(obs, text, role).id, value=value))
    assert r.ok, r.error
    return b.observe_page()


def test_cancel_irongym_end_to_end(base_url):
    server.ACCOUNTS.clear()
    with Browser(backend="local", secrets={"email": USER_EMAIL, "password": USER_PASSWORD}) as b:
        o = b.open(f"{base_url}/login?run=pytest")
        o = step(b, o, "email", "input", "fill", "{{vault:email}}")
        o = step(b, o, "password", "input", "fill", "{{vault:password}}")
        o = step(b, o, "log in", "button")
        assert o.url.endswith("/account") and USER_PASSWORD not in o.text
        o = step(b, o, "billing", "link")
        assert o.testids["renewal-state"] == "renewal: on" and "renewal-date" in o.testids
        o = step(b, o, "manage membership", "link")
        o = step(b, o, "cancel membership", "button")
        assert o.modal_open and o.testids["offer-price"] == "$30.00/mo"
        assert {e.text for e in o.elements} == {"Accept offer", "No thanks, continue cancelling"}
        o = step(b, o, "no thanks", "button")
        o = step(b, o, "online chat", "link")
        o = step(b, o, "reason", "select", "select", "Too expensive")
        o = step(b, o, "request cancellation", "button")
        o = step(b, o, "yes, cancel", "button")
        o = b.open(f"{base_url}/billing")
        assert o.testids["renewal-state"] == "renewal: off" and "renewal-date" not in o.testids
    acct = server.ACCOUNTS[("irongym", "pytest")]
    assert acct["status"] == "cancelled" and not acct["offer_accepted"]
