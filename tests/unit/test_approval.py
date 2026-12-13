from copy import deepcopy
from functools import partial

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent.approval import (ApprovalRuntime, await_approval, decision_is_yes,
                            postgres_graph, request_approval, resume_command)


class MemoryLedger:
    def __init__(self):
        self.tables = {name: {} for name in (
            "subscriptions", "cancel_requests", "approvals", "offers", "receipts", "action_log")}
        self.upsert("subscriptions", {"id": "sub", "service": "IronGym", "user_ref": "user",
                                     "cap": "20", "monthly_price": "40", "status": "active"})
        self.upsert("cancel_requests", {"id": "req", "subscription_id": "sub"})

    def get(self, table, row_id):
        return deepcopy(self.tables[table][row_id])

    def update(self, table, row_id, values):
        self.tables[table][row_id].update(deepcopy(values))

    def upsert(self, table, values):
        key = values["request_id"] if table == "receipts" else values["id"]
        self.tables[table][key] = deepcopy(values)

    def list_for_request(self, table, request_id):
        return [deepcopy(row) for row in self.tables[table].values() if row["request_id"] == request_id]

    def ensure_approval(self, values):
        self.tables["approvals"].setdefault(values["id"], deepcopy(values))
        return self.get("approvals", values["id"])


class FakeBrowser:
    def __init__(self, text="confirm"):
        self.text = text
        self.calls = []

    def open(self, url):
        self.calls.append(("open", url))

    def reload(self):
        self.calls.append("reload")

    def observe(self):
        self.calls.append("observe")
        return self.text

    def close(self):
        self.calls.append("close")


@pytest.fixture
def rig():
    ledger = MemoryLedger()
    browsers, messages, actions = [], [], []

    def factory():
        browser = FakeBrowser()
        browsers.append(browser)
        return browser

    def execute(browser, state, approval_id):
        browser.calls.append("execute")
        actions.append(approval_id)
        return True

    runtime = ApprovalRuntime(ledger, factory,
        lambda browser, state: browser.open("https://mock.test/confirm"),
        lambda text: {"confirm": text == "confirm", "offer_id": "offer1", "price": "15"},
        execute, lambda *args: messages.append(args))
    builder = StateGraph(dict)
    builder.add_node("approval", partial(await_approval, services=runtime))
    builder.add_edge(START, "approval")
    builder.add_edge("approval", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "req"}}
    state = {"request_id": "req", "subscription_id": "sub", "summary": "Ends renewal",
             "screenshot_ref": "image-ref", "channel": "web"}
    return ledger, runtime, graph, config, state, browsers, messages, actions


def paused(rig, offer=False):
    ledger, runtime, graph, config, state, *_ = rig
    if offer:
        state["offer"] = {"id": "offer1", "price": "15"}
    result = graph.invoke(state, config)
    approval = result["__interrupt__"][0].value
    assert approval["status"] == "pending"
    return approval


def test_wait_resume_fresh_session_and_still_pending_until_verification(rig):
    ledger, runtime, graph, config, state, browsers, messages, actions = rig
    approval = paused(rig)
    assert approval["scope"] == "final_cancel"
    assert approval["screenshot_ref"] == "image-ref"
    assert ledger.get("subscriptions", "sub")["status"] == "cancel-pending"
    assert not browsers and not actions
    assert graph.get_state(config).next == ("approval",)
    result = graph.invoke(resume_command(approval["id"], "YES"), config)
    assert result["executed"]
    assert len(ledger.tables["approvals"]) == 1
    saved = ledger.get("approvals", approval["id"])
    assert saved["requested_at"] == approval["requested_at"] and saved["decided_at"]
    assert browsers[0].calls == [("open", "https://mock.test/confirm"), "observe", "execute", "close"]
    assert ledger.get("subscriptions", "sub")["status"] == "cancel-pending"
    assert ledger.get("cancel_requests", "req")["state"] == "verifying"


def test_decline_never_opens_browser(rig):
    ledger, _, graph, config, _, browsers, _, actions = rig
    approval = paused(rig)
    result = graph.invoke(resume_command(approval["id"], "no"), config)
    assert result["approved"] is False and not browsers and not actions
    assert ledger.get("subscriptions", "sub")["status"] == "active"
    assert ledger.get("approvals", approval["id"])["status"] == "declined"


def test_offer_bound_and_price_updated_after_acceptance(rig):
    ledger, runtime, graph, config, _, _, _, actions = rig
    approval = paused(rig, offer=True)
    assert approval["scope"] == "offer:offer1"
    assert "$15/mo" in approval["summary"] and "$20" in approval["summary"]
    assert ledger.get("subscriptions", "sub")["monthly_price"] == "40"
    graph.invoke(resume_command(approval["id"], True), config)
    assert actions == [approval["id"]]
    assert ledger.get("subscriptions", "sub")["monthly_price"] == "15"
    assert ledger.get("offers", "offer1")["approval_id"] == approval["id"]


def test_over_cap_never_interrupts_or_accepts_even_if_state_claims_approval(rig):
    ledger, _, graph, config, state, browsers, messages, actions = rig
    state.update(offer={"id": "offer1", "price": "30"}, approved=True)
    result = graph.invoke(state, config)
    assert result["decision"] == "block" and "__interrupt__" not in result
    assert not ledger.tables["approvals"] and not browsers and not actions
    assert messages[0][1] == ("IronGym offers $30/mo, above your $20 cap, so I declined it. "
                              "Say 'set cap to $35' if you want me to consider it.")


@pytest.mark.parametrize("change", ["price", "offer_id", "cap", "confirm", "execute"])
def test_recheck_fails_closed(rig, change):
    ledger, runtime, graph, config, _, browsers, messages, actions = rig
    approval = paused(rig, offer=True)
    if change == "cap":
        ledger.update("subscriptions", "sub", {"cap": "10"})
    elif change == "execute":
        runtime.execute = lambda *args: False
    else:
        facts = {"confirm": True, "offer_id": "offer1", "price": "15"}
        facts[change] = {"price": "16", "offer_id": "different", "confirm": False}[change]
        runtime.inspect = lambda text: facts
    result = graph.invoke(resume_command(approval["id"], "yes"), config)
    assert not result["executed"] and result["outcome"] == "fail"
    assert not actions
    assert ledger.get("subscriptions", "sub")["monthly_price"] == "40"
    assert ledger.get("subscriptions", "sub")["status"] == "active"
    assert browsers[0].calls[-1] == "close" and messages


def test_wrong_approval_id_cannot_resume_action(rig):
    *_, actions = rig
    approval = paused(rig)
    with pytest.raises(ValueError, match="bound"):
        rig[2].invoke(resume_command("wrong-id", True), rig[3])
    assert not actions


@pytest.mark.parametrize("value", ["maybe", "false", 1, {}, None])
def test_reject_ambiguous_decisions(value):
    with pytest.raises(ValueError):
        decision_is_yes(value)


def test_legacy_helper_does_not_treat_no_as_truthy(monkeypatch):
    monkeypatch.setattr("agent.approval.interrupt", lambda payload: "no")
    assert request_approval("req", "Cancel?") is False


def test_postgres_saver_lifetime_without_database(monkeypatch):
    from contextlib import contextmanager
    calls = []
    class Saver:
        def setup(self):
            calls.append("setup")
    saver = Saver()
    @contextmanager
    def connect(connection_string):
        calls.append("open")
        yield saver
        calls.append("close")
    class Builder:
        def compile(self, *, checkpointer):
            assert checkpointer is saver
            return "compiled"
    monkeypatch.setattr("agent.approval.PostgresSaver.from_conn_string", connect)
    with postgres_graph(Builder(), "fake-connection") as graph:
        assert graph == "compiled" and calls == ["open", "setup"]
    assert calls[-1] == "close"
