"""TraceRoot helpers (owner: cliu78). Every policy block must show in the trace."""
import traceroot
from traceroot import Integration, observe

_ready = False


def init() -> None:
    global _ready
    if not _ready:
        # reads TRACEROOT_API_KEY from env; no-op safe if unset
        traceroot.initialize(integrations=[Integration.LANGCHAIN, Integration.OPENAI])
        _ready = True


def start_request(request_id: str) -> None:
    traceroot.update_current_trace(session_id=request_id)


def step(name: str, **attrs) -> None:
    traceroot.update_current_span(metadata={"step": name, **attrs})


def block(rule_id: str, action: str) -> None:
    """Record a policy block (e.g. P1 over cap) on the current span."""
    traceroot.update_current_span(metadata={"policy_block": rule_id, "action": action})


__all__ = ["init", "start_request", "step", "block", "observe"]
