"""Notte session wrapper (owner: sumanthvelagala). Credentials only as vault placeholders."""
from typing import Protocol


class Browser(Protocol):
    def open(self, url: str) -> None: ...
    def observe(self) -> str: ...
    def act(self, instruction: str) -> str: ...
    def screenshot(self) -> bytes: ...
    def reload(self) -> None: ...
    def viewer_url(self) -> str: ...
    def close(self) -> None: ...


class NotteBrowser:
    """TODO(T004): implement with notte_sdk (session + act/execute)."""

    def __init__(self) -> None:
        from notte_sdk import NotteClient

        self.client = NotteClient()  # NOTTE_API_KEY from env


def payment_step(card, amount) -> bool:
    """Authorize a simulated payment before executing any paid browser action.

    Callers must stop on False. This is independent of policy/approval checks;
    it neither calls the live browser nor changes subscription status.
    """
    return card.charge(amount)
