"""Exercise real SDK spans with a private in-memory collector and no credentials."""
from decimal import Decimal
import json
from uuid import uuid4

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
import pytest
from traceroot.span_attributes import SpanAttributes as Attr

from agent import trace
from agent.ledger import VirtualCard


@pytest.fixture
def recorded(monkeypatch):
    provider = TracerProvider(shutdown_on_exit=False)
    sink = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(sink))
    monkeypatch.setattr(trace.otel, "get_tracer", provider.get_tracer)
    yield sink
    provider.shutdown()


def meta(span):
    return json.loads(span.attributes[Attr.SPAN_METADATA])


def test_session_with_distinct_child_spans(recorded):
    rid = str(uuid4())
    with trace.request(rid) as tid:
        trace.step("step", step_no=1, source="loop", action={"kind": "offer"})
        trace.block("P1", "accept_offer")
        trace.cap_change(Decimal("0.00"), 4.50)
        trace.step("done", outcome="stopped_safely")
    first, block, cap, final, root = recorded.get_finished_spans()
    assert root.name == "cancel.request" and root.attributes[Attr.TRACE_SESSION_ID] == rid
    assert tid == f"{root.context.trace_id:032x}"
    for child in first, block, cap, final:
        assert child.parent == root.context
        assert child.status.status_code == StatusCode.OK
    assert meta(first) == dict(step="step", step_no=1, source="loop", action="offer")
    assert block.name == "policy.block"
    assert meta(block) == dict(policy_result="block", rule_id="P1", action="accept_offer")
    assert cap.name == "policy.cap_change"
    assert meta(cap) == dict(action="update_cap", old_cap="0.00", new_cap="4.5")
    assert meta(final)["outcome"] == "stopped_safely"


def test_repeated_card_declines_keep_both_events(recorded):
    card = VirtualCard({"cap": 0})
    with trace.request(str(uuid4())):
        assert not card.charge(10)
        assert not card.charge("invalid")
    first, second, _ = recorded.get_finished_spans()
    assert first.context.span_id != second.context.span_id
    assert meta(first) == meta(second) == dict(policy_result="block", rule_id="P1", action="virtual_card")


def test_vault_data_and_exception_cannot_enter_spans(recorded):
    secret = "canary-filled-value"
    with pytest.raises(RuntimeError, match=secret):
        with trace.request(secret):
            trace.step(secret, step_no=True, message=secret, executed=secret,
                       action={"kind": "login", "instruction": "{{vault.password}} " + secret},
                       nested=[{"url": secret}])
            trace.block(secret, "click " + secret)
            trace.cap_change(float("nan"), secret)
            raise RuntimeError(secret)
    step, block, cap, root = recorded.get_finished_spans()
    assert meta(step) == {"step": "step", "action": "login"}
    assert meta(block)["action"] == "click" and meta(block)["rule_id"] == "unknown"
    assert meta(cap) == {"action": "update_cap"}
    assert root.status.status_code == StatusCode.ERROR
    for span in recorded.get_finished_spans():
        assert secret not in span.to_json() and "vault.password" not in span.to_json()
        assert not span.events


def test_init_registers_redaction_once(monkeypatch):
    calls = []
    monkeypatch.setattr(trace, "_ready", False)
    monkeypatch.setattr(trace.traceroot, "initialize", lambda **kw: calls.append(kw))
    trace.init()
    trace.init()
    config, = calls
    assert config["integrations"] == [trace.Integration.LANGCHAIN, trace.Integration.OPENAI]
    redact = config["redact"]
    record = redact({Attr.SPAN_INPUT: "private", Attr.SPAN_OUTPUT: "private",
                     Attr.LLM_PROMPT: "private", "exception.message": "private",
                     Attr.SPAN_METADATA: json.dumps({"action": "pay", "other": "private"})})
    assert json.loads(record[Attr.SPAN_METADATA]) == {"action": "pay"}
    assert "private" not in str(record)
    assert redact({Attr.SPAN_METADATA: "not JSON"}) == {}
    assert redact({"pin": 123456, Attr.EVAL_SCORE_VALUE: 1}) == {Attr.EVAL_SCORE_VALUE: 1}


def test_existing_session_and_loop_events(recorded):
    rid = str(uuid4())
    with trace.otel.get_tracer("parent").start_as_current_span("outer"):
        trace.start_request(rid)
        trace.block("P1", "Accept $99 upgrade")
        trace.step("block", request_id=rid, action={"kind": "upgrade", "instruction": "private"},
                   rule_id="P1", policy_result="block", reason="private", source="loop")
    block, step, root = recorded.get_finished_spans()
    assert root.attributes[Attr.TRACE_SESSION_ID] == rid
    assert meta(block)["action"] == "accept_offer"
    assert meta(step) == dict(step="block", action="upgrade", rule_id="P1",
                              policy_result="block", source="loop")
