"""The call-only site: through POST /chat, the user is told the listed number and that nothing was
cancelled. The number is read by code from the route page via the adapter (not the model)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from adapters.base import SiteAdapter
from adapters.irongym import MockGymAdapter
from agent import loop
from agent.api import Service, create_app
from agent.browser import Element, Observation
from tests.contract.test_api import Store, chat
from types import SimpleNamespace


class FakeBrowser:
    def __init__(self, log):
        self.log = log

    def open(self, url):
        self.log.append(url)
        return Observation(url=url, title="Cancel", text="To cancel, please call 1-800-555-0199",
                           elements=[Element("L1", "link", "1-800-555-0199", href="tel:18005550199")])

    def close(self):
        self.log.append("closed")


def make(route=False):
    opened = []
    adapter = MockGymAdapter("oldironclub", has_online_route=route, base_url="https://sites.test")
    adapter.browser_factory = lambda run_id=None, backend=None, **kw: FakeBrowser(opened)
    store = Store()
    store.tables["subscriptions"][0].update(service="Old Iron Club", site_domain="sites.test")

    def deps(subscription, request):
        return loop.Dependencies(**adapter.loop_parts(run_id=request["id"], backend="local"),
                                 model=lambda m, p: {"instruction": "click"}, record=lambda *a: None,
                                 event=lambda *a: None, update=lambda *a: None, prepare_approval=lambda *a: None,
                                 tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None))
    return TestClient(create_app(Service(store, deps, InMemorySaver()))), opened


def test_call_only_reply_names_the_number_and_says_not_cancelled():
    client, opened = make(route=False)
    body = chat(client, "Cancel Old Iron Club").json()
    assert "1-800-555-0199" in body["reply"]
    assert "not a completed cancellation" in body["reply"] and "still subscribed" in body["reply"]
    assert opened == ["https://sites.test/oldironclub/cancel/route", "closed"]   # read by code, session closed


def test_phone_finder_is_skipped_when_the_site_has_an_online_route():
    assert MockGymAdapter("flexfit", has_online_route=True).loop_parts()["find_phone"] is None


def test_phone_from_page_reads_tel_links_and_plain_text():
    obs = Observation(url="u", title="t", text="Call (415) 555-0100 today", elements=[])
    assert SiteAdapter.phone_from(obs) == "(415) 555-0100"
    assert SiteAdapter.phone_from(Observation(url="u", title="t", text="no number here")) is None


def test_unreadable_route_page_still_stops_safely_without_a_number():
    client, opened = make(route=False)
    import adapters.irongym as ig
    def boom(*a, **k):
        raise RuntimeError("browser down")
    # a fresh app whose browser fails to open
    adapter = MockGymAdapter("oldironclub", has_online_route=False, base_url="https://sites.test")
    adapter.browser_factory = boom
    store = Store(); store.tables["subscriptions"][0].update(service="Old Iron Club", site_domain="sites.test")
    deps = lambda s, r: loop.Dependencies(**adapter.loop_parts(run_id=r["id"], backend="local"),
                                          model=lambda m, p: {}, record=lambda *a: None, event=lambda *a: None,
                                          update=lambda *a: None, prepare_approval=lambda *a: None,
                                          tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None))
    body = chat(TestClient(create_app(Service(store, deps, InMemorySaver()))), "Cancel Old Iron Club").json()
    assert "not a completed cancellation" in body["reply"] and "1-800" not in body["reply"]
