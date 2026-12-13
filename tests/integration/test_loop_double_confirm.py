"""Double-confirm sites: the first "Yes, cancel" leads to a second confirmation page.
Verification must go back to that page instead of failing, and still fail closed."""
from types import SimpleNamespace

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import loop, policy


class TwoStepSite:
    """Fake browser: confirm page -> second confirm page -> cancelled."""

    def __init__(self, needs=2):
        self.clicks, self.needs, self.url = 0, needs, "https://gym.test/cancel/confirm"

    def open(self, url):
        self.url = url

    def reload(self):
        pass

    def current_url(self):
        return self.url

    def observe(self):
        if self.url.endswith("/billing"):
            return "renewal: off" if self.clicks >= self.needs else "renewal: on"
        return "URL: " + self.url + f"\n[B1] button: confirm (step {self.clicks + 1})"

    def act(self, instruction):
        self.clicks += 1
        self.url = "https://gym.test/cancel/final" if self.clicks < self.needs else "https://gym.test/cancel/done"
        return "ok"

    def viewer_url(self):
        return None

    def close(self):
        pass


def run(needs):
    site, approved, records = TwoStepSite(needs), [], []
    deps = loop.Dependencies(
        browser_factory=lambda: site, model=lambda m, p: {"instruction": "click B1"},
        resolve=lambda obs, prop: policy.Action(kind="confirm_cancel", element_text="Confirm cancellation"),
        start_url="https://gym.test/cancel/confirm", billing_url="https://gym.test/billing",
        record=lambda rid, row: records.append(row), event=lambda *a: None, update=lambda *a: None,
        prepare_approval=lambda *a: None, restore=lambda b, url, action: None,
        renewal_is_off=lambda text: text == "renewal: off",
        tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None),
        model_name="scripted", approved_rows=lambda rid: approved, max_steps=10)
    graph = loop.build(InMemorySaver(), dependencies=deps)
    cfg = {"configurable": {"thread_id": "r"}, "recursion_limit": 200}
    result = graph.invoke({"request_id": "r", "goal": "Cancel", "context": {"cap": 20, "site_domain": "gym.test"}}, cfg)
    while result.get("__interrupt__"):
        approved.append({"request_id": "r", "scope": "final_cancel", "status": "approved"})
        result = graph.invoke(Command(resume=True), cfg)
    return result, site


def test_second_confirmation_page_is_handled():
    result, site = run(needs=2)
    assert result["outcome"] == "pass" and site.clicks == 2


def test_single_confirm_still_passes_first_time():
    result, site = run(needs=1)
    assert result["outcome"] == "pass" and site.clicks == 1


def test_still_fails_closed_when_renewal_never_turns_off():
    result, site = run(needs=99)
    assert result["outcome"] == "fail" and site.clicks == 1 + loop.MAX_EXTRA_CONFIRMS
