"""T023. Real LangGraph checkpoints and OTel spans with no hosted services."""
import json
from types import SimpleNamespace

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
import pytest
from traceroot.span_attributes import SpanAttributes as Attr

from agent import trace
from agent.api import Service
from tests.contract.test_api import chat, client_for


@pytest.fixture
def spans(monkeypatch):
    provider = TracerProvider(shutdown_on_exit=False)
    sink = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(sink))
    monkeypatch.setattr(trace.otel, "get_tracer", provider.get_tracer)
    monkeypatch.setattr(trace, "_client", SimpleNamespace(
        enabled=True, host_url="https://app.traceroot.ai/", api_key="synthetic-key"))
    monkeypatch.setenv("TRACEROOT_PROJECT_ID", "demo-project")
    try:
        yield sink.get_finished_spans
    finally:
        provider.shutdown()


def test_one_trace_through_worker_restart_and_duplicate_messages(tmp_path, spans):
    client, store, h = client_for(tmp_path, tracer=trace)
    with trace.otel.get_tracer("transport").start_as_current_span("http") as ambient:
        asked = chat(client, "Cancel IronGym").json()
        assert chat(client, "Cancel IronGym").json() == asked
        rid = asked["request_id"]
        root, = [s for s in spans() if s.name == "cancel.request"]
        assert root.parent is None and root.context.trace_id != ambient.get_span_context().trace_id
        assert root.attributes[Attr.TRACE_SESSION_ID] == rid
        tid = f"{root.context.trace_id:032x}"
        link = f"https://app.traceroot.ai/projects/demo-project/traces?traceId={tid}"
        assert store.rows("cancel_requests", id=rid)[0]["trace_url"] == link
        assert client.get(f"/requests/{rid}").json()["trace_url"] == link

        # Only durable rows and the checkpointer are shared with the new service.
        old = client.app.state.service
        client.app.state.service = Service(store, old.dependency_factory, old.checkpointer)
        decision = dict(approval_id=asked["pending_approval"]["id"], decision="approved", channel="web")
        assert client.post("/approve", json=decision).status_code == 200
        assert client.post("/approve", json=decision).status_code == 409
        done = client.get(f"/requests/{rid}").json()
        assert done["outcome"] == "pass" and done["trace_url"] == link
        assert trace.otel.get_current_span() is ambient
        assert tid not in str(h.prompts)
        assert all(s.context.trace_id == root.context.trace_id for s in spans())
        assert [s for s in spans() if s.parent is None] == [root]
        resume, = [s for s in spans() if s.name == "cancel.resume"]
        assert resume.parent.span_id == root.context.span_id
        steps = [json.loads(s.attributes[Attr.SPAN_METADATA]) for s in spans()
                 if s.name == "agent.step" and s.parent.span_id == resume.context.span_id]
        assert {"step":"approval_resolved"} in steps and {"step":"done","outcome":"pass"} in steps
        assert all(secret not in s.to_json() for s in spans()
                   for secret in ("synthetic-key", "viewer.test", "Confirm cancellation"))


def test_interleaved_requests_and_chat_declines(tmp_path, spans):
    client, store, _ = client_for(tmp_path, tracer=trace)
    store.insert("subscriptions", dict(store.rows("subscriptions")[0], id="gym2", user_ref="other"))
    owners = ("user", "other")
    requests = {user:chat(client, "Cancel IronGym", user=user).json()["request_id"] for user in owners}
    for user in reversed(owners):
        assert chat(client, "no", user=user).json()["request_id"] == requests[user]
    roots = {s.attributes[Attr.TRACE_SESSION_ID]:s for s in spans() if s.parent is None}
    assert set(roots) == set(requests.values())
    assert len({s.context.trace_id for s in roots.values()}) == 2
    resumes = [s for s in spans() if s.name == "cancel.resume"]
    assert len(resumes) == 2
    for resume in resumes:
        rid = resume.attributes[Attr.TRACE_SESSION_ID]
        assert resume.parent.span_id == roots[rid].context.span_id
        assert store.rows("cancel_requests", id=rid)[0]["outcome"] == "stopped_safely"


def test_multiple_approval_rounds_keep_the_original_parent(tmp_path, spans):
    # A paid action without a matching approved scope interrupts again at execution.
    client, store, _ = client_for(tmp_path, tracer=trace, kind="pay", amount=5)
    first = chat(client, "Cancel IronGym").json()
    second = chat(client, "yes").json()
    assert second["pending_approval"]["id"] != first["pending_approval"]["id"]
    assert chat(client, "no").json()["request_id"] == first["request_id"]
    request, = store.rows("cancel_requests")
    assert request["outcome"] == "stopped_safely"
    root, = [s for s in spans() if s.parent is None]
    resumes = [s for s in spans() if s.name == "cancel.resume"]
    assert len(resumes) == 2
    assert all(s.parent.span_id == root.context.span_id for s in resumes)


def test_immediate_policy_block_and_no_resume(tmp_path, spans):
    client, _, _ = client_for(tmp_path, tracer=trace, kind="accept_offer", amount=30, max_steps=1)
    rid = chat(client, "Cancel IronGym").json()["request_id"]
    assert client.get(f"/requests/{rid}").json()["outcome"] == "fail"
    root, = [s for s in spans() if s.parent is None]
    block, = [s for s in spans() if s.name == "policy.block"]
    assert root.name == "cancel.request" and block.parent == root.context
    assert not any(s.name == "cancel.resume" for s in spans())


@pytest.mark.parametrize("project,enabled,host", [
    ("", True, "https://app.traceroot.ai"),
    ("bad/path?x", True, "https://app.traceroot.ai"),
    ("synthetic-key", True, "https://app.traceroot.ai"),
    ("wrong-field", True, "https://app.traceroot.ai"),
    ("demo", False, "https://app.traceroot.ai"),
    ("demo", True, "https://app.traceroot.ai@other.test"),
])
def test_no_misleading_or_private_link(tmp_path, spans, monkeypatch, project, enabled, host):
    monkeypatch.setenv("VAULT_TEST_SECRET", "wrong-field")
    monkeypatch.setenv("TRACEROOT_PROJECT_ID", project)
    trace._client.enabled, trace._client.host_url = enabled, host
    client, _, _ = client_for(tmp_path, tracer=trace, has_online_route=False)
    rid = chat(client, "Cancel IronGym").json()["request_id"]
    view = client.get(f"/requests/{rid}").json()
    assert view["trace_url"] is None and view["outcome"] == "stopped_safely"


@pytest.mark.parametrize("parent", [None, "invalid", 123])
def test_legacy_checkpoint_approval_still_works(tmp_path, spans, monkeypatch, parent):
    monkeypatch.setattr(trace, "traceparent", lambda: parent)
    client, _, _ = client_for(tmp_path, tracer=trace)
    rid = chat(client, "Cancel IronGym").json()["request_id"]
    assert chat(client, "yes").status_code == 200
    assert client.get(f"/requests/{rid}").json()["outcome"] == "pass"
    assert len([s for s in spans() if s.name == "cancel.request"]) == 1
