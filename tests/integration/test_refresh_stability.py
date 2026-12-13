"""After approval a FRESH browser must show exactly the page the user approved before the final click.
A page that is only slow to load must not abort the cancel; a page that really differs must."""
from langgraph.types import Command

from agent.loop import changed_sections
from tests.integration.test_loop import Browser, harness

APPROVED = "confirm"          # what the first browser saw when approval was requested


class Slow(Browser):
    """A fresh session that shows `partial` until it is reloaded `after_reloads` times."""
    def __init__(self, final, partial, after_reloads):
        super().__init__(final)
        self.final, self.partial, self.left, self.reloads = final, partial, after_reloads, 0
    def reload(self):
        self.reloads += 1
    def act(self, instruction):
        self.reloads_before_click = self.reloads
        super().act(instruction)
    def observe(self):
        if self.actions:
            return self.after
        return self.final if self.reloads >= self.left else self.partial


def run(tmp_path, fresh_factory, **kw):
    h = harness(tmp_path, pages=[APPROVED], **kw)
    first_factory = h.deps.browser_factory
    h.deps.browser_factory = lambda: first_factory() if not h.browsers[1:] and len(h.browsers) == 0 else fresh_factory(h)
    h.graph.invoke(h.initial, h.cfg)
    h.approved_rows.append({"request_id": "request", "scope": "final_cancel", "status": "approved"})
    result = h.graph.invoke(Command(resume=True), h.cfg)
    return h, result


def test_slow_loading_page_is_retried_and_the_cancel_proceeds(tmp_path):
    made = []
    def fresh(h):
        b = Slow(APPROVED, partial="loading...", after_reloads=1); made.append(b); h.browsers.append(b); return b
    h, result = run(tmp_path, fresh)
    assert result["outcome"] == "pass" and made[0].actions
    assert made[0].reloads_before_click == 1          # one reload was enough; the click came after it


def test_page_that_never_matches_stops_safely_without_clicking_and_names_the_section(tmp_path):
    made = []
    def fresh(h):
        b = Slow(APPROVED, partial="a different page", after_reloads=99); made.append(b); h.browsers.append(b); return b
    h, result = run(tmp_path, fresh)
    assert result["outcome"] == "stopped_safely" and "page changed" in result["reply"]
    assert made[0].reloads == 2 and not made[0].actions            # retried twice, never clicked
    detail = [e for e in h.events if e[1] == "step" and "page_changed_in" in e[2]]
    assert detail and detail[0][2]["page_changed_in"] == ["url_title"]   # names the section only, never its content


def test_changed_sections_names_what_differs_without_leaking_content():
    a = "URL: u\nTITLE: t\nMARKERS:\n  offer-price = $30\nELEMENTS (act with):\n  [B1] button: Cancel\nPAGE TEXT:\nhello"
    assert changed_sections(a, a.replace("$30", "$50")) == ["markers"]
    assert changed_sections(a, a.replace("Cancel", "Keep")) == ["elements"]
    assert changed_sections(a, a.replace("hello", "bye")) == ["page_text"]
    assert changed_sections(a, a.replace("URL: u", "URL: v")) == ["url_title"]
    assert changed_sections(a, a) == ["unknown"]
