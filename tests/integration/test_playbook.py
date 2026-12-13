"""Playbook save/replay (T049-T051). Offline: a fake site for the fast cases, plus one save+replay
on the real IronGym mock site in the local browser (~20 s, no keys).
    .venv/bin/python -m pytest tests/integration/test_playbook.py -q
"""
import json
from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adapters.base import SiteAdapter
from agent import loop, playbook
from agent.browser import Element, Observation, elements_from_text

BASE = "https://site.test"


class FakeSite:
    """account -> membership -> (offer) -> confirm -> billing (renewal off). Shared by every browser."""

    def __init__(self, confirm_label="Yes, cancel my membership", offer=False):
        self.confirm_label, self.offer = confirm_label, offer
        self.cancelled = self.offer_accepted = False

    def page(self, path):
        P = lambda title, els, markers=None: Observation(f"{BASE}{path}", title, title, els, testids=markers or {})
        if path == "/account":
            return P("Account", [Element("L1", "link", "Log out"), Element("B1", "button", "Manage membership")])
        if path == "/membership":
            # The cancel button's id differs from the saved run's on purpose (ids are not stable).
            return P("Membership", [Element("B1", "button", "Upgrade"), Element("B2", "button", "Cancel membership")])
        if path == "/offer":
            return P("Offer", [Element("B1", "button", "Accept offer", testid="offer-accept"),
                               Element("B2", "button", "No thanks", testid="offer-decline")],
                     {"offer-price": "$30.00/mo"})
        if path == "/confirm":
            return P("Confirm", [Element("B1", "button", "Keep membership"),
                                 Element("B2", "button", self.confirm_label, testid="confirm-cancel")])
        if path == "/billing":
            state = "renewal: off" if self.cancelled else "renewal: on"
            return P("Billing", [], {"renewal-state": state, **({} if self.cancelled else {"renewal-date": "Jan 1"})})
        return P("Not found", [])

    def click(self, path, label):
        if label == "Manage membership":
            return "/membership"
        if label == "Cancel membership":
            return "/offer" if self.offer else "/confirm"
        if label == "Accept offer":
            self.offer_accepted = True
            return "/account"
        if label == "No thanks":
            return "/confirm"
        if label == self.confirm_label:
            self.cancelled = True
            return "/billing"
        return path


class FakeBrowser:
    def __init__(self, site):
        self.site, self.path, self.actions, self.closed = site, "/account", [], False

    def open(self, url):
        self.path = url.replace(BASE, "") or "/account"

    def observe(self):
        return self.site.page(self.path).to_text()

    def reload(self):
        pass

    def current_url(self):
        return BASE + self.path

    def viewer_url(self):
        return "https://viewer.test/s"

    def act(self, instruction):
        self.actions.append(instruction)
        el = elements_from_text(self.observe()).get(instruction.split()[-1])
        if el is None:
            return "failed: element not found"
        self.path = self.site.click(self.path, el.text)
        return "ok"

    def close(self):
        self.closed = True


class FakeAdapter(SiteAdapter):
    name, domain = "fakegym", "site.test"
    start_url, billing_url, confirm_url = f"{BASE}/account", f"{BASE}/billing", f"{BASE}/confirm"


def model_by_label(calls):
    """Scripted stand-in for the LLM: picks the button whose label it knows. Counts calls."""
    order = ["Manage membership", "Cancel membership", "No thanks", "Yes, cancel my membership", "Yes, end it"]

    def model(_name, prompt):
        calls.append(prompt)
        els = elements_from_text(json.loads(prompt)["observation"])
        for label in order:
            hit = next((e for e in els.values() if e.text == label), None)
            if hit:
                return {"instruction": f"click {hit.id}"}
        return {"instruction": "back"}
    return model


def harness(tmp_path, site, pb=None, cap=20):
    adapter, browsers, records, events, calls, approved = FakeAdapter(), [], [], [], [], []

    def factory():
        browsers.append(FakeBrowser(site))
        return browsers[-1]
    deps = loop.Dependencies(
        browser_factory=factory, model=model_by_label(calls), model_name="scripted",
        resolve=adapter.resolve, restore=adapter.restore, start_url=adapter.start_url,
        billing_url=adapter.billing_url, renewal_is_off=adapter.renewal_is_off,
        record=lambda rid, row: records.append(row), event=lambda *a: events.append(a),
        update=lambda rid, row: None, prepare_approval=lambda *a: None,
        tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None),
        guard=loop.CredentialGuard(known_values=("hunter2-secret",)),
        lessons_path=tmp_path / "none.md", approved_rows=lambda rid: approved, max_steps=12, playbook=pb)
    graph = loop.build(InMemorySaver(), dependencies=deps)
    cfg = {"configurable": {"thread_id": "r1"}, "recursion_limit": 200}
    initial = {"request_id": "r1", "goal": "Cancel", "context": {"cap": cap, "site_domain": "site.test"}}
    return SimpleNamespace(graph=graph, cfg=cfg, initial=initial, records=records, events=events,
                           calls=calls, approved=approved, browsers=browsers)


def run(h):
    result = h.graph.invoke(h.initial, h.cfg)
    for _ in range(3):
        if not result.get("__interrupt__"):
            break
        h.approved.append({"request_id": "r1", "scope": "final_cancel", "status": "approved"})
        result = h.graph.invoke(Command(resume=True), h.cfg)
    return result


def saved_playbook(tmp_path):
    """A model-driven pass on the unchanged site, saved to a local store and loaded back."""
    h = run_h = harness(tmp_path, FakeSite())
    result = run(run_h)
    assert result["outcome"] == "pass"
    pb = playbook.from_run("fakegym", "r1", result["outcome"], h.records,
                           playbook.observations_from_history(h.graph, h.cfg), known_values=("hunter2-secret",))
    store = playbook.LocalStore(tmp_path / "playbooks")
    store.save(pb)
    return store.load("fakegym"), len(h.calls)


def test_save_only_verified_runs_with_labels_and_placeholders(tmp_path):
    pb, _ = saved_playbook(tmp_path)
    assert [(s.instruction, s.expect_text) for s in pb.steps] == [
        ("click <el>", "Manage membership"), ("click <el>", "Cancel membership"),
        ("click <el>", "Yes, cancel my membership")]
    assert pb.verified and pb.saved_from_request_id == "r1"
    assert json.loads((tmp_path / "playbooks" / "fakegym.json").read_text())["domain"] == "fakegym"
    rows = [{"step_no": 1, "action": {"instruction": "click B1"}, "policy_result": "allow"}]
    obs = {1: FakeSite().page("/account").to_text()}
    assert playbook.from_run("fakegym", "r2", "fail", rows, obs) is None            # not verified
    fill = [{"step_no": 1, "action": {"instruction": "fill I1 {{vault:email}}"}, "policy_result": "allow"}]
    login = Observation(f"{BASE}/login", "Login", "", [Element("I1", "input", "Email")]).to_text()
    step = playbook.from_run("fakegym", "r3", "pass", fill, {1: login}, known_values=()).steps[0]
    assert step.instruction == "fill <el> {{vault:email}}" and step.expect_text == "Email"
    leak = [{"step_no": 1, "action": {"instruction": "fill I1 hunter2-secret"}, "policy_result": "allow"}]
    assert playbook.from_run("fakegym", "r4", "pass", leak, {1: login}, known_values=("hunter2-secret",)) is None


def test_replay_on_unchanged_site_skips_the_model_but_not_approval_or_verification(tmp_path):
    pb, model_calls_first_run = saved_playbook(tmp_path)
    site = FakeSite()
    h = harness(tmp_path, site, pb)
    first = h.graph.invoke(h.initial, h.cfg)
    assert first["__interrupt__"] and first["state"] == "awaiting_approval"   # P3 still waits
    result = run_resumed(h)
    assert result["outcome"] == "pass" and site.cancelled
    assert model_calls_first_run >= 3 and h.calls == []                       # model never called
    assert len(h.browsers) == 2                                                # fresh session after approval
    assert {r["source"] for r in h.records} == {"playbook"}
    assert [r["policy_result"] for r in h.records] == ["allow", "allow", "needs_approval"]
    # the cancel button's id came from the current page (B2), not the saved run
    assert h.records[1]["action"]["instruction"] == "click B2"


def run_resumed(h):
    h.approved.append({"request_id": "r1", "scope": "final_cancel", "status": "approved"})
    return h.graph.invoke(Command(resume=True), h.cfg)


def test_changed_label_falls_back_to_the_model_at_that_step(tmp_path):
    pb, _ = saved_playbook(tmp_path)
    site = FakeSite(confirm_label="Yes, end it")
    h = harness(tmp_path, site, pb)
    result = run(h)
    assert result["outcome"] == "pass" and site.cancelled
    assert len(h.calls) == 1                                                   # only the changed step
    assert [r["source"] for r in h.records] == ["playbook", "playbook", "loop"]
    assert any(e[1] == "step" and e[2].get("playbook") == "fallback" and e[2]["at_step"] == 2 for e in h.events)


def test_replayed_over_cap_offer_is_blocked_logged_as_playbook_then_model_takes_over(tmp_path):
    pb = playbook.Playbook("fakegym", [
        playbook.Step("click <el>", "Manage membership", "button"),
        playbook.Step("click <el>", "Cancel membership", "button"),
        playbook.Step("click <el>", "Accept offer", "button"),      # a bad playbook: accept a $30 offer
        playbook.Step("click <el>", "Yes, cancel my membership", "button")])
    site = FakeSite(offer=True)
    h = harness(tmp_path, site, pb, cap=20)
    result = run(h)
    blocked = [r for r in h.records if r["policy_result"] == "block"]
    assert blocked and blocked[0]["rule_id"] == "P1" and blocked[0]["source"] == "playbook"
    assert any(e[1] == "block" and e[2]["source"] == "playbook" for e in h.events)
    assert not site.offer_accepted                                             # never clicked
    assert result["outcome"] == "pass"                                         # model declined, then cancel
    assert h.records[-1]["source"] == "loop" and len(h.calls) >= 1


def test_without_playbook_rows_are_loop_and_state_has_no_playbook_keys(tmp_path):
    h = harness(tmp_path, FakeSite())
    result = run(h)
    assert result["outcome"] == "pass"
    assert {r["source"] for r in h.records} == {"loop"}
    assert not {"playbook_step", "playbook_off", "source"} & set(result)


# ---------------------------------------------------------------- real mock site, local browser

def test_irongym_save_then_replay_in_local_browser(tmp_path, monkeypatch):
    pytest.importorskip("notte")
    from tests.integration import test_loop_irongym as real
    from mocksites import server
    import threading, time, uvicorn
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base_url = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    try:
        server.ACCOUNTS.clear()
        first = real.harness(base_url, "pb-save", monkeypatch)
        result, _ = real.resume_until_done(first)
        assert result["outcome"] == "pass"
        pb = playbook.from_run("irongym", "pb-save", result["outcome"], first.records,
                               playbook.observations_from_history(first.graph, first.cfg))
        assert pb and len(pb.steps) >= 4

        calls = []
        monkeypatch.setattr(real, "scripted_model", lambda **kw: (lambda *a: calls.append(a) or {"instruction": "back"}))
        orig = loop.Dependencies

        def with_playbook(**kw):
            return orig(**kw, playbook=pb)
        monkeypatch.setattr(loop, "Dependencies", with_playbook)
        second = real.harness(base_url, "pb-replay", monkeypatch)
        result, approvals = real.resume_until_done(second)
        acct = server.ACCOUNTS[("irongym", "pb-replay")]
        assert result["outcome"] == "pass" and approvals >= 1
        assert acct["renewal"] == "off" and not acct["offer_accepted"]
        assert calls == [] and {r["source"] for r in second.records} == {"playbook"}
    finally:
        srv.should_exit = True
