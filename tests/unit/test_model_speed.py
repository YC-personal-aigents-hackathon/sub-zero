"""Speed: the loop model asks for low reasoning effort, falls back if the model refuses the
parameter, and one user's slow run does not block another user."""
import threading
from types import SimpleNamespace

import pytest

from agent import loop


class FakeClient:
    def __init__(self, reject=False):
        self.calls, self.reject = [], reject
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        if self.reject and "reasoning_effort" in kw:
            raise ValueError("unsupported parameter reasoning_effort")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"instruction":"click B1"}'))])


def run(monkeypatch, client, effort=None):
    import openai
    monkeypatch.setattr(openai, "OpenAI", lambda: client)
    if effort is None:
        monkeypatch.delenv("MODEL_REASONING_EFFORT", raising=False)
    else:
        monkeypatch.setenv("MODEL_REASONING_EFFORT", effort)
    return loop.openai_model("m", "p")


def test_asks_for_medium_effort_by_default(monkeypatch):
    c = FakeClient()
    assert run(monkeypatch, c) == {"instruction": "click B1"}
    assert c.calls[0]["reasoning_effort"] == "medium"


def test_retries_without_the_parameter_when_the_model_rejects_it(monkeypatch):
    c = FakeClient(reject=True)
    assert run(monkeypatch, c) == {"instruction": "click B1"}
    assert len(c.calls) == 2 and "reasoning_effort" not in c.calls[1]


def test_does_not_retry_transient_failures(monkeypatch):
    class TimeoutClient(FakeClient):
        def create(self, **kw):
            self.calls.append(kw)
            raise TimeoutError("request timed out")
    c = TimeoutClient()
    with pytest.raises(TimeoutError):
        run(monkeypatch, c)
    assert len(c.calls) == 1


def test_effort_can_be_turned_off(monkeypatch):
    c = FakeClient()
    run(monkeypatch, c, effort="off")
    assert "reasoning_effort" not in c.calls[0]


def test_user_locks_are_separate_but_same_user_shares_one():
    from agent.api import Service
    s = Service(store=SimpleNamespace(), dependency_factory=None, checkpointer=None)
    assert s.lock_for("a") is s.lock_for("a") and s.lock_for("a") is not s.lock_for("b")
    got = []
    with s.lock_for("a"):
        t = threading.Thread(target=lambda: (s.lock_for("b").acquire(), got.append("b ran")))
        t.start(); t.join(2)
    assert got == ["b ran"]
