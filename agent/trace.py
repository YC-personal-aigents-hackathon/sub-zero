"""Privacy-bounded TraceRoot events for a cancellation request.

Use `with request(request_id) as trace_id` around a request or start_request()
inside an existing root. Callers supply action kinds whenever possible. Never
send a DOM snapshot, a credential, or a model instruction to the exporter.
"""
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import json
import re
from threading import Lock
from uuid import UUID

from opentelemetry import trace as otel
import traceroot
from traceroot import Integration, observe
from traceroot.constants import SDK_VERSION, TRACEROOT_TRACER_NAME, SpanKind
from traceroot.span_attributes import SpanAttributes as Attr

_ready = False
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
    global _ready
    with _lock:
        if not _ready:
            traceroot.initialize(integrations=[Integration.LANGCHAIN, Integration.OPENAI],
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
def _span(name, kind):
    tracer = otel.get_tracer(TRACEROOT_TRACER_NAME, SDK_VERSION)
    # Exceptions can include browser URLs and filled fields. Propagate without recording text.
    with tracer.start_as_current_span(name, attributes={Attr.SPAN_TYPE: kind},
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
    """Scope a whole cancellation. Yield the current trace ID, or None when disabled."""
    with _span("cancel.request", SpanKind.AGENT):
        start_request(request_id)
        yield traceroot.get_current_trace_id()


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


__all__ = ["init", "request", "start_request", "step", "block", "cap_change", "observe"]
