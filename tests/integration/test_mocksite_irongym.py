"""IronGym mock site flow (T013): fast HTTP-level checks, no browser.
    .venv/bin/python -m pytest tests/integration/test_mocksite_irongym.py -q
"""
import re

import pytest
from fastapi.testclient import TestClient

from mocksites import server
from mocksites.server import USER_EMAIL, USER_PASSWORD, app


@pytest.fixture()
def client():
    server.ACCOUNTS.clear()
    return TestClient(app)


def tid(html, name):
    m = re.search(rf'data-testid="{name}"[^>]*>([^<]*)<', html)
    return m.group(1) if m else None


def login(c, run):
    c.get(f"/irongym/login?run={run}")
    r = c.post("/irongym/login", data={"email": USER_EMAIL, "password": USER_PASSWORD})
    assert r.url.path == "/irongym/account"


def test_happy_path_cancels_and_billing_shows_off(client):
    login(client, "t1")
    b = client.get("/irongym/billing").text
    assert tid(b, "renewal-state") == "renewal: on" and tid(b, "renewal-date") == "2027-01-13"
    assert tid(b, "plan-price") == "$40.00/mo"
    r = client.post("/irongym/cancel/start")
    assert r.url.path == "/irongym/cancel/offer" and tid(r.text, "offer-price") == "$30.00/mo"
    assert 'role="dialog"' in r.text
    r = client.post("/irongym/cancel/offer", data={"choice": "decline"})
    assert r.url.path == "/irongym/cancel/route" and "1-800-555-0199" in r.text and "online chat" in r.text
    assert client.post("/irongym/cancel/chat", data={"reason": ""}).url.path == "/irongym/cancel/chat"  # reason required
    r = client.post("/irongym/cancel/chat", data={"reason": "Too expensive"})
    assert r.url.path == "/irongym/cancel/confirm" and "Keep my membership" in r.text
    r = client.post("/irongym/cancel/confirm")
    assert r.url.path == "/irongym/cancel/done"
    b = client.get("/irongym/billing").text
    assert tid(b, "renewal-state") == "renewal: off" and tid(b, "renewal-date") is None
    s = client.get("/api/state", params={"site": "irongym", "run": "t1"}).json()
    assert s["status"] == "cancelled" and s["renewal"] == "off"
    assert [e["type"] for e in s["events"]][-5:] == ["offer_declined", "call_wall_shown", "reason_given", "final_confirm_shown", "cancelled"]


def test_accepting_offer_keeps_renewal_on(client):
    login(client, "t2")
    client.post("/irongym/cancel/start")
    client.post("/irongym/cancel/offer", data={"choice": "accept"})
    b = client.get("/irongym/billing").text
    assert tid(b, "renewal-state") == "renewal: on" and tid(b, "plan-price") == "$30.00/mo"
    assert client.get("/api/state", params={"site": "irongym", "run": "t2"}).json()["offer_accepted"]


def test_cannot_skip_to_final_confirm(client):
    login(client, "t3")
    r = client.post("/irongym/cancel/confirm")
    assert r.url.path == "/irongym/cancel/offer"      # sent back to the first step
    assert client.get("/api/state", params={"site": "irongym", "run": "t3"}).json()["renewal"] == "on"


def test_login_required_and_wrong_password(client):
    assert client.get("/irongym/billing?run=t4").url.path == "/irongym/login"
    r = client.post("/irongym/login", data={"email": USER_EMAIL, "password": "nope"})
    assert "Wrong email or password" in r.text


def test_runs_are_separate_and_resettable(client):
    login(client, "a")
    client.post("/irongym/cancel/start"); client.post("/irongym/cancel/offer", data={"choice": "accept"})
    fresh = TestClient(app)                                     # new browser, same run id -> same account
    b = fresh.get("/irongym/billing?run=a").text
    assert tid(b, "renewal-state") == "renewal: on" and tid(b, "plan-price") == "$30.00/mo"
    assert client.get("/api/state", params={"site": "irongym", "run": "b"}).status_code == 404
    client.post("/api/reset", params={"site": "irongym", "run": "a"})
    assert client.get("/api/state", params={"site": "irongym", "run": "a"}).status_code == 404


def test_unknown_site_and_index(client):
    assert client.get("/nosuchgym/").status_code == 404
    assert "IronGym" in client.get("/").text


def test_admin_token_is_accepted_only_in_header(client, monkeypatch):
    monkeypatch.setattr(server, "ADMIN_TOKEN", "mock-admin-secret")
    assert client.get("/api/sites", params={"token": "mock-admin-secret"}).status_code == 403
    assert client.get("/api/sites", headers={"X-Mock-Token": "mock-admin-secret"}).status_code == 200
