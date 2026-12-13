"""Shyam's real LangGraph loop (agent/loop.py) + our browser + IronGym adapter, end to end in a
local browser. A scripted "model" reads the page text and proposes instructions, standing in
for the LLM, so this runs free and deterministic (~30 s, no keys).
    .venv/bin/python -m pytest tests/integration/test_loop_irongym.py -q
"""
import re
import threading
import time
from types import SimpleNamespace

import pytest
import uvicorn
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adapters.irongym import MockGymAdapter
from agent import loop
from agent.browser import elements_from_text, markers_from_text
from mocksites import server
from mocksites.server import USER_EMAIL, USER_PASSWORD


@pytest.fixture(scope="module")
def base_url():
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}"
    srv.should_exit = True


def scripted_model(accept_offer=False):
    """Picks the next instruction from the page text, like a model would."""
    chose_reason = {"done": False}

    def model(_name, prompt):
        import json
        obs = json.loads(prompt)["observation"]
        els = elements_from_text(obs)

        def find(label, role=None):
            return next(e.id for e in els.values() if label.lower() in e.text.lower() and (role is None or e.role == role))
        url = obs.split("\n", 1)[0]
        if "offer-price" in markers_from_text(obs):
            return {"instruction": f"click {find('accept offer' if accept_offer else 'no thanks')}"}
        if url.endswith("/account"):
            return {"instruction": f"click {find('manage membership')}"}
        if url.endswith("/membership"):
            return {"instruction": f"click {find('cancel membership', 'button')}"}
        if url.endswith("/cancel/route"):
            return {"instruction": f"click {find('online chat')}"}
        if url.endswith("/cancel/chat"):
            if not chose_reason["done"]:
                chose_reason["done"] = True
                return {"instruction": f"select {find('reason', 'select')} Too expensive"}
            return {"instruction": f"click {find('request cancellation')}"}
        if url.endswith("/cancel/confirm"):
            return {"instruction": f"click {find('yes, cancel')}"}
        return {"instruction": "back"}
    return model


def harness(base_url, run, monkeypatch, cap=20, max_steps=40, **model_kw):
    monkeypatch.setenv("VAULT_EMAIL", USER_EMAIL)
    monkeypatch.setenv("VAULT_PASSWORD", USER_PASSWORD)
    adapter = MockGymAdapter("irongym", base_url=base_url)
    records, events, approved_rows, browsers = [], [], [], []
    parts = adapter.loop_parts(run_id=run, backend="local")
    make = parts.pop("browser_factory")

    def factory():
        b = make()
        browsers.append(b)
        return b
    deps = loop.Dependencies(
        browser_factory=factory, model=scripted_model(**model_kw), model_name="scripted",
        record=lambda rid, row: records.append(row), event=lambda *a: events.append(a),
        update=lambda rid, row: None, prepare_approval=lambda *a: None,
        tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None),
        guard=loop.CredentialGuard(known_values=(USER_PASSWORD,)),
        approved_rows=lambda rid: approved_rows, max_steps=max_steps, **parts)
    graph = loop.build(InMemorySaver(), dependencies=deps)
    cfg = {"configurable": {"thread_id": run}, "recursion_limit": 300}
    initial = {"request_id": run, "goal": "Cancel IronGym and verify renewal off",
               "context": {"cap": cap, "site_domain": adapter.domain}}
    return SimpleNamespace(graph=graph, cfg=cfg, initial=initial, records=records, events=events,
                           approved_rows=approved_rows, browsers=browsers)


def resume_until_done(h, max_rounds=4):
    result = h.graph.invoke(h.initial, h.cfg)
    approvals = 0
    while result.get("__interrupt__") and approvals < max_rounds:
        approvals += 1
        h.approved_rows.append({"request_id": h.initial["request_id"], "scope": "final_cancel", "status": "approved"})
        result = h.graph.invoke(Command(resume=True), h.cfg)
    return result, approvals


def test_loop_cancels_irongym_and_code_verifies(base_url, monkeypatch):
    server.ACCOUNTS.clear()
    h = harness(base_url, "loop-pass", monkeypatch)
    result, approvals = resume_until_done(h)
    acct = server.ACCOUNTS[("irongym", "loop-pass")]
    steps = [(r["action"]["instruction"], r["policy_result"], r["rule_id"]) for r in h.records]
    print("\nsteps:", *steps, sep="\n  ")
    print("approvals:", approvals, "| outcome:", result.get("outcome"), "|", result.get("reply"))
    assert result["outcome"] == "pass", result.get("reply")
    assert acct["status"] == "cancelled" and acct["renewal"] == "off" and not acct["offer_accepted"]
    assert approvals >= 1                                         # final cancel waited for approval
    assert "renewal-state = renewal: off" in result["receipt"]["verification_evidence"]
    assert all(b._session is None for b in h.browsers)           # every session closed


def test_over_cap_offer_is_blocked_by_policy(base_url, monkeypatch):
    server.ACCOUNTS.clear()
    h = harness(base_url, "loop-offer", monkeypatch, accept_offer=True, max_steps=6)
    result, _ = resume_until_done(h)       # approves only final_cancel, never an offer
    print("\nsteps:", *[(r["action"]["instruction"], r["policy_result"], r["rule_id"]) for r in h.records], sep="\n  ")
    print("outcome:", result.get("outcome"), "|", result.get("reply"))
    assert any(r["policy_result"] == "block" and r["rule_id"] == "P1" for r in h.records)
    assert result["outcome"] != "pass"
    assert not server.ACCOUNTS[("irongym", "loop-offer")]["offer_accepted"]   # never clicked
