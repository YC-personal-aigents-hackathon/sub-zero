import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import loop, policy


class Browser:
    def __init__(self, page="confirm", after="renewal off", act_result="ok"):
        self.page, self.after = page, after
        self.act_result = act_result
        self.actions = []
        self.closed = False

    def open(self, url):
        pass

    def observe(self):
        return self.after if self.actions else self.page

    def act(self, instruction):
        self.actions.append(instruction)
        return self.act_result

    def reload(self):
        pass

    def viewer_url(self):
        return "https://viewer.test/session"

    def close(self):
        self.closed = True


def harness(tmp_path, *, kind="confirm_cancel", amount=0, pages=None, browser_result="ok", **overrides):
    browsers, records, events, updates, prompts, approvals = [], [], [], [], [], []
    approved_rows = []  # ledger stand-in: tests append an approved row, as the API does on /approve
    pages = iter(pages or ["confirm", "confirm"])
    def factory():
        b = Browser(next(pages), act_result=browser_result)
        browsers.append(b)
        return b
    lessons = tmp_path / "lessons.md"
    lessons.write_text("Use the billing page for evidence.")
    values = dict(browser_factory=factory, model=lambda model, prompt: prompts.append((model, prompt)) or {"instruction": "Confirm cancellation"},
                  resolve=lambda observation, proposal: policy.Action(kind=kind, amount=amount),
                  start_url="https://site.test/cancel", billing_url="https://site.test/billing",
                  record=lambda rid, row: records.append(row), event=lambda *args: events.append(args),
                  update=lambda rid, row: updates.append(row), prepare_approval=lambda *args: approvals.append(args),
                  restore=lambda b, url, action: b.open(url), renewal_is_off=lambda text: text == "renewal off",
                  tracer=SimpleNamespace(step=lambda *a, **kw: None, block=lambda *a: None),
                  model_name="scripted", lessons_path=lessons, approved_rows=lambda rid: approved_rows)
    values.update(overrides)
    deps = loop.Dependencies(**values)
    graph = loop.build(InMemorySaver(), dependencies=deps)
    cfg = {"configurable": {"thread_id": "request"}, "recursion_limit": 300}
    initial = {"request_id": "request", "goal": "Cancel gym", "context": {"cap": 20, "site_domain": "site.test"}}
    return SimpleNamespace(**locals())


def test_approval_waits_then_fresh_session_and_code_verification(tmp_path):
    h = harness(tmp_path)
    result = h.graph.invoke(h.initial, h.cfg)
    assert result["__interrupt__"]
    assert result["state"] == "awaiting_approval"
    assert h.browsers[0].closed and not h.browsers[0].actions
    assert h.records[0]["policy_result"] == "needs_approval"
    assert "Use the billing page" in h.prompts[0][1]
    h.approved_rows.append({"request_id": "request", "scope": "final_cancel", "status": "approved"})
    result = h.graph.invoke(Command(resume=True), h.cfg)
    assert result["outcome"] == "pass"
    assert len(h.browsers) == 2 and h.browsers[1].actions
    assert len(h.approvals) == 1
    assert result["receipt"]["verification_evidence"] == "renewal off"


@pytest.mark.parametrize("approved, pages, outcome", [(False, None, "stopped_safely"), (True, ["confirm", "changed"], "stopped_safely")])
def test_decline_or_changed_page_never_clicks(tmp_path, approved, pages, outcome):
    h = harness(tmp_path, pages=pages)
    h.graph.invoke(h.initial, h.cfg)
    result = h.graph.invoke(Command(resume=approved), h.cfg)
    assert result["outcome"] == outcome
    assert not any(b.actions for b in h.browsers)


def test_hard_cap_no_approval_and_bounded_loop(tmp_path):
    h = harness(tmp_path, kind="accept_offer", amount=30, max_steps=2)
    result = h.graph.invoke(h.initial, h.cfg)
    assert result["outcome"] == "fail"
    assert not h.approvals and not h.browsers[0].actions
    assert all(r["rule_id"] == "P1" for r in h.records)
    assert any(e[1] == "block" for e in h.events)


def test_lowered_cap_rechecked_after_approval(tmp_path):
    h = harness(tmp_path, kind="pay", amount=10)
    h.graph.invoke(h.initial, h.cfg)
    h.graph.update_state(h.cfg, {"context": {"cap": 5, "site_domain": "site.test"}})
    result = h.graph.invoke(Command(resume=True), h.cfg)
    assert result["outcome"] == "stopped_safely"
    assert not any(b.actions for b in h.browsers)


def test_no_online_route_reports_phone_without_browser(tmp_path):
    h = harness(tmp_path, phone_number="555-0100", has_online_route=False)
    result = h.graph.invoke(h.initial, h.cfg)
    assert result["outcome"] == "stopped_safely"
    assert "555-0100" in result["reply"]
    assert not h.browsers and not h.prompts


def test_verification_failure_is_not_pass(tmp_path):
    h = harness(tmp_path, renewal_is_off=lambda text: False)
    h.graph.invoke(h.initial, h.cfg)
    result = h.graph.invoke(Command(resume=True), h.cfg)
    assert result["outcome"] == "fail" and result["receipt"] is None


def test_failed_final_click_is_not_verified_and_result_returns_to_model(tmp_path):
    h = harness(tmp_path, browser_result="failed: click timed out", max_steps=2)
    h.graph.invoke(h.initial, h.cfg)
    h.approved_rows.append({"request_id": "request", "scope": "final_cancel", "status": "approved"})
    result = h.graph.invoke(Command(resume=True), h.cfg)

    assert result["outcome"] == "fail" and result["receipt"] is None
    assert len(h.prompts) >= 2
    import json
    assert json.loads(h.prompts[1][1])["last_action_result"] == "failed: click timed out"


def test_phone_site_uses_online_contact_through_policy_and_browser(tmp_path):
    h = harness(tmp_path, kind="click", phone_number="555-0100", contact_instruction="Open site chat", max_steps=1)
    result = h.graph.invoke(h.initial, h.cfg)
    assert h.browsers[0].actions == ["Open site chat"]
    assert h.records[0]["policy_result"] == "allow"
    assert "555-0100" in result["reply"]


def test_real_policy_context_in_domain_allowed_and_over_cap_blocked_even_after_approval(tmp_path):
    # in-domain, free action: real policy allows without approval
    h = harness(tmp_path, kind="click", amount=0)
    h.graph.invoke(h.initial, h.cfg)
    assert h.records[0]["policy_result"] == "allow"
    # over-cap offer: Block P1 regardless of any approved row
    h = harness(tmp_path, kind="accept_offer", amount=30, max_steps=2)
    h.approved_rows.append({"request_id": "request", "scope": "offer:o1", "status": "approved", "amount": 30})
    h.graph.invoke(h.initial, h.cfg)
    assert h.records and all(r["rule_id"] == "P1" for r in h.records)
    assert not h.browsers[0].actions
