"""Approval via LangGraph interrupt (owner: shyam-1905). Waits indefinitely; ledger stays cancel-pending."""
from langgraph.types import interrupt


def request_approval(request_id: str, summary: str) -> bool:
    return bool(interrupt({"request_id": request_id, "summary": summary}))
