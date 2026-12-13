"""#53: the production API saves a verified run as a playbook and replays it on the next cancel.
Offline: the fake site from test_playbook.py behind the real api.Service (chat -> approve)."""
from langgraph.checkpoint.memory import InMemorySaver

from agent import playbook
from agent.api import Service
from tests.contract.test_api import Store
from tests.integration.test_playbook import FakeSite


def subscription(store, sid, user):
    store.tables["subscriptions"].append({"id": sid, "user_ref": user, "service": "FakeGym", "monthly_price": 40,
                                          "cap": 20, "status": "active", "site_domain": "site.test", "adapter": "fakegym"})


def cancel(svc, store, user):
    r = svc.chat(type("B", (), {"channel": "web", "user_id": user, "text": "Cancel FakeGym"})())
    approval = r["pending_approval"]
    assert approval and approval["scope"] == "final_cancel"
    return svc.approve(approval["id"], "approved", "web")


def test_pass_saves_playbook_and_next_cancel_replays_without_model(tmp_path):
    store = Store()
    store.tables["subscriptions"].clear()
    playbooks = playbook.LocalStore(tmp_path / "pb")
    site = FakeSite()
    built = []
    svc = Service(store, lambda s, r: _deps(tmp_path, site, built), InMemorySaver(), playbooks=playbooks)

    subscription(store, "s1", "judge-a")
    first = cancel(svc, store, "judge-a")
    assert "cancelled" in first["reply"].lower() or first["pending_approval"] is None
    assert [s["status"] for s in store.tables["subscriptions"] if s["id"] == "s1"] == ["cancelled"]
    saved = playbooks.load("fakegym")
    assert saved and saved.verified and saved.steps                       # saved after the verified pass
    assert len(built[0]["calls"]) > 0                                     # first run: the model drove it

    site.cancelled = False
    subscription(store, "s2", "judge-b")
    cancel(svc, store, "judge-b")
    assert [s["status"] for s in store.tables["subscriptions"] if s["id"] == "s2"] == ["cancelled"]
    assert built[1]["calls"] == []                                        # second run: replayed, 0 model calls
    rows = [r for r in store.tables["action_log"] if r["request_id"] != store.tables["action_log"][0]["request_id"]]
    assert rows and {r["source"] for r in rows} == {"playbook"}           # still logged, through policy


def test_store_failure_never_blocks_a_cancel(tmp_path):
    class Broken:
        def load(self, domain): raise RuntimeError("db down")
        def save(self, pb): raise RuntimeError("db down")
    store, site, built = Store(), FakeSite(), []
    store.tables["subscriptions"].clear()
    svc = Service(store, lambda s, r: _deps(tmp_path, site, built), InMemorySaver(), playbooks=Broken())
    subscription(store, "s1", "judge-a")
    cancel(svc, store, "judge-a")
    assert [s["status"] for s in store.tables["subscriptions"] if s["id"] == "s1"] == ["cancelled"]


def test_no_store_means_no_replay_and_no_save(tmp_path):
    store, site, built = Store(), FakeSite(), []
    store.tables["subscriptions"].clear()
    svc = Service(store, lambda s, r: _deps(tmp_path, site, built), InMemorySaver())
    subscription(store, "s1", "judge-a")
    cancel(svc, store, "judge-a")
    assert {r["source"] for r in store.tables["action_log"]} == {"loop"}


def _deps(tmp_path, site, built):
    """loop.Dependencies for the fake site (same as test_playbook.harness), recording model calls."""
    from types import SimpleNamespace
    from agent import loop
    from tests.integration.test_playbook import FakeAdapter, FakeBrowser, model_by_label
    adapter, calls = FakeAdapter(), []
    built.append({"calls": calls})
    return loop.Dependencies(
        browser_factory=lambda: FakeBrowser(site), model=model_by_label(calls), model_name="scripted",
        resolve=adapter.resolve, restore=adapter.restore, start_url=adapter.start_url,
        billing_url=adapter.billing_url, renewal_is_off=adapter.renewal_is_off,
        record=lambda *a: None, event=lambda *a: None, update=lambda *a: None, prepare_approval=lambda *a: None,
        tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None),
        guard=loop.CredentialGuard(known_values=("hunter2-secret",)),
        lessons_path=tmp_path / "none.md", max_steps=12)
