"""T042. Reuse one compiled team graph and change only its temporary lesson file."""
import json

from langgraph.types import Command

from eval.reviewer import review
from tests.integration.test_loop import harness


def test_next_request_reloads_new_reviewed_lesson(tmp_path, monkeypatch):
    h = harness(tmp_path)
    assert h.graph.invoke(h.initial, h.cfg)["__interrupt__"]
    h.graph.invoke(Command(resume=False), h.cfg)
    before = json.loads(h.prompts[0][1])["lessons"]
    source = tmp_path / "seen-failures.json"
    source.write_text(json.dumps([{
        "variant": "local", "split": "seen", "patterns": [], "has_online_route": True,
        "outcome": "fail", "steps": 2, "verified": False, "reason": "unverified", "events": ["reload"],
    }]))
    monkeypatch.setenv("MODEL_REVIEWER", "scripted")

    def model(name, prompt):
        return {"lessons": [{"pattern": "renewal_verification",
                             "advice": "Check the billing page for a renewal date."}]}

    added, = review(source, lessons_path=h.deps.lessons_path, model=model)
    assert added not in before
    second = h.graph.invoke(h.initial | {"request_id": "second"}, {"configurable": {"thread_id": "second"}})
    assert second["__interrupt__"]
    assert json.loads(h.prompts[1][1])["lessons"] == before + "\n" + added + "\n"
