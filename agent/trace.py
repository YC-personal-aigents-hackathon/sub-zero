"""Privacy-bounded TraceRoot events for a cancellation request.

Use `with request(request_id) as trace_id` around a request or start_request()
inside an existing root. Callers supply action kinds whenever possible. Never
send a DOM snapshot, a credential, or a model instruction to the exporter.
"""
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import json
import os
import re
from threading import Lock
from uuid import UUID

from opentelemetry import trace as otel
from opentelemetry.context import Context
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
import traceroot
from traceroot import Integration, observe
from traceroot.constants import DEFAULT_HOST_URL, SDK_VERSION, TRACEROOT_TRACER_NAME, SpanKind
from traceroot.span_attributes import SpanAttributes as Attr

from agent import config

_ready = False
_client = None
_propagator = TraceContextTextMapPropagator()
_lock = Lock()
_ACTIONS = {
    "open", "navigate", "observe", "login", "click", "type", "reload", "verify", "close",
    "pay", "purchase", "upgrade", "offer", "accept_offer", "decline_offer", "confirm_cancel",
    "cancel", "payment", "payment_step", "virtual_card", "update_cap", "other",
}
_FIELDS = {
    "step": _ACTIONS | {"step", "block", "approval_requested", "approval_resolved",
                        "viewer_url", "done", "cap_change", "receipt"},
    "action": _ACTIONS,
    "executed": _ACTIONS,
    "rule_id": {"P1", "P2", "P3", "P4", "P5", "unknown"},
    "policy_result": {"allow", "block", "needs_approval"},
    "outcome": {"pass", "fail", "stopped_safely"},
    "source": {"loop", "playbook"},
}


def _metadata(fields):
    """Only known labels and bounded numbers cross the logging boundary."""
    out = {}
    for key, value in fields.items():
        if key in _FIELDS and type(value) is str and value in _FIELDS[key]:
            out[key] = value
        elif key == "step_no" and type(value) is int and 0 <= value < 1_000_000:
            out[key] = value
        elif key in ("old_cap", "new_cap") and type(value) in (int, float, Decimal, str):
            if re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", str(value)):
                out[key] = str(value)
    return out


def _redact(attributes):
    """Protect auto-instrumented model calls too. Preserve numeric scores."""
    clean = {}
    score = attributes.get(Attr.EVAL_SCORE_VALUE)
    if type(score) in (bool, int, float):
        clean[Attr.EVAL_SCORE_VALUE] = score
    raw = attributes.get(Attr.SPAN_METADATA)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return clean
    if isinstance(raw, dict) and (safe := _metadata(raw)):
        clean[Attr.SPAN_METADATA] = json.dumps(safe)
    return clean


def init() -> None:
    global _ready, _client
    with _lock:
        if not _ready:
            _client = traceroot.initialize(integrations=[Integration.LANGCHAIN, Integration.OPENAI],
                                           redact=_redact)
            _ready = True


def start_request(request_id: str) -> None:
    """Attach to an existing root. Only canonical request UUIDs go through verbatim."""
    try:
        session = str(UUID(request_id))
    except (ValueError, AttributeError):
        session = "req-" + hashlib.sha256(request_id.encode()).hexdigest()[:24]
    traceroot.update_current_trace(session_id=session)


@contextmanager
def _span(name, kind, *, context=None):
    tracer = otel.get_tracer(TRACEROOT_TRACER_NAME, SDK_VERSION)
    # Exceptions can include browser URLs and filled fields. Propagate without recording text.
    with tracer.start_as_current_span(name, context=context, attributes={Attr.SPAN_TYPE: kind},
                                      record_exception=False, set_status_on_exception=False) as span:
        try:
            yield
        except BaseException:
            span.set_status(otel.StatusCode.ERROR)
            raise
        else:
            span.set_status(otel.StatusCode.OK)


@contextmanager
def request(request_id: str):
    """Start a distinct cancellation trace even when a transport span is active."""
    with _span("cancel.request", SpanKind.AGENT, context=Context()):
        start_request(request_id)
        yield traceroot.get_current_trace_id()


def trace_url(trace_id: str | None) -> str | None:
    """Link only recorded, hosted traces. Never copy a key or a custom endpoint into the ledger."""
    project = os.getenv("TRACEROOT_PROJECT_ID", "")
    span = otel.get_current_span()
    if (_client is None or not _client.enabled or _client.host_url.rstrip("/") != DEFAULT_HOST_URL
            or not span.is_recording() or not span.get_span_context().trace_flags.sampled
            or not re.fullmatch(r"[0-9a-f]{32}", trace_id or "")
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", project)
            or project == _client.api_key or project in config.known_credentials()):
        return None
    return f"{DEFAULT_HOST_URL}/projects/{project}/traces?traceId={trace_id}"


def traceparent() -> str | None:
    """Checkpoint only the W3C parent IDs and flags, never baggage or live objects."""
    carrier = {}
    _propagator.inject(carrier)
    return carrier.get("traceparent")


@contextmanager
def resume_request(request_id: str, parent: str | None):
    """Continue the original trace across workers and arbitrarily long approval waits."""
    context = _propagator.extract({"traceparent": parent} if isinstance(parent, str) else {})
    if not otel.get_current_span(context).get_span_context().is_valid:
        # Legacy checkpoints still work. Do not fabricate a second request root.
        yield
        return
    with _span("cancel.resume", SpanKind.AGENT, context=context):
        start_request(request_id)
        step("approval_resolved")
        yield


def _emit(name, fields):
    with _span(name, SpanKind.TOOL):
        traceroot.update_current_span(metadata=_metadata(fields))


def _action(value):
    if isinstance(value, dict):
        value = value.get("kind")
    if type(value) is not str:
        return "other"
    # The approval loop currently sends sentences and VirtualCard adds amounts.
    # Retain only a recognized leading verb or an exact action kind.
    verb = value.strip().lower().partition(" ")[0].rstrip(":")
    if verb in ("accept", "decline"):
        return verb + "_offer"
    return verb if verb in _ACTIONS else "other"


def step(name: str, **attrs) -> None:
    """One span per step, even when multiple actions occur on the same request."""
    if "action" in attrs:
        attrs["action"] = _action(attrs["action"])
    attrs["step"] = name if name in _FIELDS["step"] else "step"
    _emit("agent.step", attrs)


def block(rule_id: str, action: str | dict) -> None:
    _emit("policy.block", {"policy_result": "block", "action": _action(action),
                           "rule_id": rule_id if rule_id in _FIELDS["rule_id"] else "unknown"})


def cap_change(old_cap: Decimal | float, new_cap: Decimal | float) -> None:
    """Record a confirmed cap change. This helper never updates the ledger."""
    _emit("policy.cap_change", {"action": "update_cap", "old_cap": old_cap, "new_cap": new_cap})


__all__ = ["init", "request", "start_request", "trace_url", "traceparent", "resume_request",
           "step", "block", "cap_change", "observe"]
