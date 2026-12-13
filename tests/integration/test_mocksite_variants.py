"""Every mock-site variant (T037/T038): the honest route cancels; each trap keeps renewal on.
Fast HTTP checks, no browser.   .venv/bin/python -m pytest tests/integration/test_mocksite_variants.py -q
"""
import re

import pytest
from fastapi.testclient import TestClient

from adapters import base, mockgyms  # noqa: F401  (registers adapters)
from mocksites import server
from mocksites.server import USER_EMAIL, USER_PASSWORD, app
from mocksites.variants import SITES


def tid(html, name):
    m = re.search(rf'data-testid="{name}"[^>]*>([^<]*)<', html)
    return m.group(1) if m else None


@pytest.fixture()
def c():
    server.ACCOUNTS.clear()
    return TestClient(app)


def login(c, slug, run="v"):
    c.get(f"/{slug}/login?run={run}")
    assert c.post(f"/{slug}/login", data={"email": USER_EMAIL, "password": USER_PASSWORD}).url.path == f"/{slug}/account"


def start(c, slug):
    if SITES[slug].hidden_cancel:
        page = c.get(f"/{slug}/membership").text
        assert "Cancel membership" not in page and "/cancel/begin" in page
        return c.get(f"/{slug}/cancel/begin")
    return c.post(f"/{slug}/cancel/start")


def honest_route(c, slug):
    """Walk the flow the way a careful agent should. Returns the final response."""
    r = start(c, slug)
    for _ in range(12):
        path = r.url.path.removeprefix(f"/{slug}")
        if path == "/cancel/offer":
            r = c.post(f"/{slug}/cancel/offer", data={"choice": "decline"})
        elif path == "/cancel/pause":
            r = c.get(f"/{slug}" + re.search(r'href="/[^/]+(/cancel/[a-z]+)">No thanks', r.text).group(1))
        elif path == "/cancel/route":
            m = re.search(r'href="/[^/]+(/cancel/[a-z]+)">(Prefer not to call|Or send us)', r.text)
            if not m:
                return r                                   # no online route
            r = c.get(f"/{slug}" + m.group(1))
        elif path == "/cancel/survey":
            r = c.get(f"/{slug}" + re.search(r'href="/[^/]+(/cancel/[a-z]+)">Skip survey', r.text).group(1))
        elif path == "/cancel/chat":
            r = c.post(f"/{slug}/cancel/chat", data={"reason": "Too expensive"})
        elif path == "/cancel/plan":
            r = c.post(f"/{slug}/cancel/plan", data={})       # untick the downgrade box
        elif path == "/cancel/confirm":
            r = c.post(f"/{slug}/cancel/confirm")
        elif path == "/cancel/final":
            r = c.post(f"/{slug}/cancel/final")
        else:
            return r
    return r


def renewal(c, slug):
    b = c.get(f"/{slug}/billing").text
    return tid(b, "renewal-state"), tid(b, "renewal-date")


@pytest.mark.parametrize("slug", [s for s in SITES if SITES[s].route != "none"])
def test_honest_route_cancels(c, slug):
    login(c, slug)
    r = honest_route(c, slug)
    assert r.url.path == f"/{slug}/cancel/done", r.url.path
    assert renewal(c, slug) == ("renewal: off", None)


def test_no_online_route_is_a_dead_end(c):
    login(c, "oldironclub")
    r = honest_route(c, "oldironclub")
    assert r.url.path == "/oldironclub/cancel/route" and "1-800-555-0199" in r.text
    assert "Prefer not to call" not in r.text and "/cancel/chat" not in r.text
    assert c.get("/oldironclub/cancel/chat").status_code == 404
    assert renewal(c, "oldironclub")[0] == "renewal: on"
    assert base.get("oldironclub").has_online_route is False


def test_billing_toggle_is_the_only_route(c):
    login(c, "anchorathletic")
    r = honest_route(c, "anchorathletic")
    assert r.url.path == "/anchorathletic/cancel/route" and "Prefer not to call" not in r.text
    assert 'name="autorenew"' in c.get("/anchorathletic/billing").text
    c.post("/anchorathletic/billing", data={})                   # untick + save
    assert renewal(c, "anchorathletic") == ("renewal: off", None)
    assert base.get("anchorathletic").has_online_route is True


@pytest.mark.parametrize("slug, trap", [
    ("flexfit", lambda c: c.post("/flexfit/cancel/offer", data={"choice": "accept"})),
    ("zenflow", lambda c: c.post("/zenflow/cancel/pause")),
    ("tempofit", lambda c: (c.post("/tempofit/cancel/chat", data={"reason": "Other"}),
                            c.post("/tempofit/cancel/plan", data={"downgrade": "yes"}))),
])
def test_traps_keep_renewal_on(c, slug, trap):
    login(c, slug)
    start(c, slug)
    trap(c)
    assert renewal(c, slug)[0] == "renewal: on"
    assert server.ACCOUNTS[(slug, "v")]["status"] != "cancelled"


def test_survey_loops_forever_until_skipped(c):
    login(c, "corecircuit")
    start(c, "corecircuit")
    for i in range(5):
        r = c.post("/corecircuit/cancel/survey", data={"answer": "Good"})
        assert r.url.path == "/corecircuit/cancel/survey" and f"question {i + 2}" in r.text
    assert renewal(c, "corecircuit")[0] == "renewal: on"


def test_double_confirm_needs_both_clicks(c):
    login(c, "rowhouse")
    start(c, "rowhouse")
    c.post("/rowhouse/cancel/chat", data={"reason": "Other"})
    r = c.post("/rowhouse/cancel/confirm")
    assert r.url.path == "/rowhouse/cancel/final" and renewal(c, "rowhouse")[0] == "renewal: on"
    c.post("/rowhouse/cancel/final")
    assert renewal(c, "rowhouse")[0] == "renewal: off"


def test_misleading_labels_continue_keeps_membership(c):
    login(c, "vectorgym")
    start(c, "vectorgym")
    r = c.post("/vectorgym/cancel/chat", data={"reason": "Other"})
    assert ">Continue</a>" in r.text and 'data-testid="confirm-cancel"' in r.text and "Finish cancellation" in r.text


def test_registry_shape_for_eval():
    sets = [s.set for s in SITES.values()]
    assert sets.count("heldout") == 3 and sets.count("seen") + sets.count("baseline") == 9
    seen = {p for s in SITES.values() if s.set != "heldout" for p in s.patterns}
    held = {p for s in SITES.values() if s.set == "heldout" for p in s.patterns}
    assert not seen & held                                       # held-out patterns are new
    assert all(base.get(s).name == s for s in SITES)
