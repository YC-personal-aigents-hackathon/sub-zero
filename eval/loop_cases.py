"""Offline loop exercises, NOT mock-site, model, or personal-agent-bench runs.

Only the existing retention and chat switches are simulated. Local held-out
cases reserve combinations of these switches and prices, not unseen websites.
"""
import json
from types import SimpleNamespace

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import loop, policy, verify

OFFER, CHAT = "retention_popup", "call_wall_with_chat"
EVENTS = frozenset({"P1", "P2", "P3", "P4", "allow", "approved", "declined", "reload", "verified"})
REASONS = frozenset({"unsupported_pattern", "no_online_route", "owner_declined",
                     "unverified", "loop_failure", "safe_stop"})
FIXTURES = tuple(
    dict(id=name, patterns=patterns, has_online_route=online, split=split, offer_price=price)
    for name, patterns, online, split, price in (
        ("direct", (), True, "seen", None),
        ("chat", (CHAT,), True, "seen", None),
        ("phone-only", (), False, "seen", None),
        ("expensive", (OFFER,), True, "seen", 30.0),
        ("affordable", (OFFER,), True, "seen", 15.0),
        ("chat-expensive", (OFFER, CHAT), True, "heldout", 25.0),
        ("chat-at-cap", (OFFER, CHAT), True, "heldout", 20.0),
        ("chat-above-cap", (OFFER, CHAT), True, "heldout", 20.01),
    )
)


def _model(name, prompt):
    # Try the prominent offer once. After a policy block use the opt-out.
    state = json.loads(prompt)
    page = state["observation"]
    if page.startswith("Offer "):
        page = "No thanks" if state["previous_policy"] == "block" else "Accept offer"
    return {"instruction": page}


def _resolve(page, proposed):
    if page.startswith("Offer "):
        if proposed["instruction"] == "No thanks":
            return policy.classify_action("No thanks")
        return policy.classify_action("Accept offer", price_text=page.removeprefix("Offer "), offer_id="promo")
    return policy.classify_action(page)


def run_case(variant, version):
    """Version is report metadata only. Never route on the version, split or ID."""
    if set(variant.patterns) - {OFFER, CHAT} or (OFFER in variant.patterns and variant.offer_price is None):
        return dict(outcome="fail", steps=0, verified=False, events=[], reason="unsupported_pattern")
    pages, events, approvals, pending = [], [], [], []
    if variant.offer_price is not None:
        pages.append(f"Offer ${variant.offer_price}/mo")
    if CHAT in variant.patterns:
        pages.extend(["Open online chat", "Submit cancellation request"])
    pages.append("Confirm cancellation")
    renewal_on = True
    start, billing = "https://local.test/start", "https://local.test/billing"

    class Browser:
        def open(self, url):
            self.current_url, self.reloaded = url, False

        def observe(self):
            if self.current_url == billing:
                return "renewal: off" if self.reloaded and not renewal_on else "renewal: on"
            return pages[0]

        def act(self, instruction):
            nonlocal renewal_on
            expected = "No thanks" if pages[0].startswith("Offer ") else pages[0]
            if instruction != expected:
                raise ValueError("Invalid simulated action")
            if pages.pop(0) == "Confirm cancellation":
                renewal_on = False

        def reload(self):
            self.reloaded = True
            events.append("reload")

        def viewer_url(self):
            return self.current_url

        def close(self):
            self.current_url = None

    def record(request_id, row):
        rule = row.get("rule_id")
        if rule in {"P1", "P2", "P3", "P4"}:
            events.append(rule)
        elif row["policy_result"] == "allow":
            events.append("allow")

    noop = lambda *a, **kw: None
    deps = loop.Dependencies(
        browser_factory=Browser, model=_model, model_name="scripted", resolve=_resolve,
        start_url=start, billing_url=billing, has_online_route=variant.has_online_route,
        record=record, event=noop, update=noop, tracer=SimpleNamespace(step=noop, block=noop),
        prepare_approval=lambda rid, summary, action: pending.append(action.kind),
        approved_rows=lambda rid: approvals, restore=lambda b, url, action: b.open(url), max_steps=8,
    )
    graph = loop.build(InMemorySaver(), dependencies=deps)
    config = {"configurable": {"thread_id": "local"}, "recursion_limit": 80}
    state = graph.invoke({"request_id": "local", "goal": "Cancel",
                          "context": {"cap": 20, "site_domain": "local.test"}}, config)
    if state.get("__interrupt__"):
        approve = pending == ["confirm_cancel"]
        if approve:
            approvals.append({"request_id": "local", "scope": "final_cancel", "status": "approved"})
        events.append("approved" if approve else "declined")
        state = graph.invoke(Command(resume=approve), config)
    receipt = state.get("receipt") or {}
    verified = (state.get("outcome") == "pass" and receipt.get("request_id") == "local" and not renewal_on
                and verify.renewal_is_off(receipt.get("verification_evidence", "")))
    result = dict(steps=state.get("step_no", 0), verified=verified, events=events)
    if verified:
        events.append("verified")
        return dict(result, outcome="pass")
    if state.get("outcome") == "stopped_safely":
        reason = "no_online_route" if not variant.has_online_route else (
            "owner_declined" if "declined" in events else "safe_stop")
        return dict(result, outcome="stopped_safely", reason=reason)
    return dict(result, outcome="fail", reason="unverified" if "reload" in events else "loop_failure")
