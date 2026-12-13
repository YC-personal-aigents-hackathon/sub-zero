"""Integration test for agent/browser.py (T009) with a real local Notte browser.

Runs against tests/fixtures/browser_page.html served on a free port. No API keys, no cost.
    .venv/bin/python -m pytest tests/integration/test_browser_local.py -q
"""

import functools
import http.server
import socketserver
import threading
from pathlib import Path

import pytest

from agent.browser import Action, Browser

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture(scope="module")
def base_url():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *a, **k: None
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{srv.server_address[1]}"
        srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    b = Browser(backend="local", secrets={"email": "member@example.test"})
    yield b
    b.close()


def by_text(obs, text):
    return next(e for e in obs.elements if e.text.strip().lower() == text.lower())


def test_observe_reads_page(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    assert obs.title == "Wrapper test page"
    assert obs.testids["renewal-state"] == "renewal: on"
    assert obs.testids["offer-price"] == "$30.00/mo"
    assert not obs.modal_open and not obs.captcha_present
    roles = {e.text: e.role for e in obs.elements}
    assert roles["Billing"] == "link" and roles["Save"] == "button"
    assert by_text(obs, "Reason").options == ["Too expensive", "Moving away", "Other"]
    assert by_text(obs, "I understand").role == "checkbox"
    assert by_text(obs, "Billing").href.endswith("/billing")


def test_below_the_fold_button_is_found_and_clickable(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    bottom = by_text(obs, "Cancel anyway")          # Notte alone does not list it
    assert browser.act_action(Action(type="click", target=bottom.id)).ok
    assert browser.read_testid("echo") == "bottom clicked"


def test_form_fill_select_check_with_vault_placeholder(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    assert browser.act_action(Action(type="fill", target=by_text(obs, "Email").id, value="{{vault:email}}")).ok
    assert browser.act_action(Action(type="select", target=by_text(obs, "Reason").id, value="moving away")).ok
    assert browser.act_action(Action(type="check", target=by_text(obs, "I understand").id, value="true")).ok
    assert browser.act_action(Action(type="click", target=by_text(obs, "Save").id)).ok
    obs = browser.observe_page()
    # the page echoes the email: the wrapper must hand back the placeholder, never the secret (P5)
    assert obs.testids["echo"] == "email={{vault:email}} reason=Moving away agree=true"
    assert "member@example.test" not in obs.text


def test_bad_actions_fail_softly(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    r = browser.act_action(Action(type="select", target=by_text(obs, "Reason").id, value="Gold plan"))
    assert not r.ok and "not in dropdown" in r.error            # no 15 s hang
    r = browser.act_action(Action(type="click", target="B99"))
    assert not r.ok and "observe() again" in r.error
    r = browser.act_action(Action(type="fill", target=by_text(obs, "Email").id, value="{{vault:nope}}"))
    assert not r.ok and "vault" in r.error


def test_modal_shows_only_its_buttons(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    assert browser.act_action(Action(type="click", target=by_text(obs, "Open offer").id)).ok
    obs = browser.observe_page()
    assert obs.modal_open
    texts = {e.text for e in obs.elements}
    assert {"Accept offer", "No thanks"} <= texts and "Save" not in texts
    assert "renewal: on" in obs.text                              # page text still complete
    assert browser.act_action(Action(type="click", target=by_text(obs, "No thanks").id)).ok
    assert browser.read_testid("echo") == "offer declined"
    assert not browser.observe_page().modal_open


def test_screenshot_reload_and_local_extras(browser, base_url):
    browser.open(f"{base_url}/browser_page.html")
    shot = browser.screenshot()
    assert shot[:2] == b"\xff\xd8"                                 # JPEG
    assert browser.reload().testids["renewal-state"] == "renewal: on"
    assert browser.viewer_url() is None and browser.session_id is None   # cloud-only
    assert browser.elapsed_s > 0


def test_captcha_is_detected(browser, base_url):
    obs = browser.open(f"{base_url}/captcha_page.html")
    assert obs.captcha_present


def test_uncheck_checkbox(browser, base_url):
    obs = browser.open(f"{base_url}/browser_page.html")
    box = by_text(obs, "I understand").id
    assert browser.act_action(Action(type="check", target=box, value="true")).ok
    assert browser.act_action(Action(type="check", target=box, value="false")).ok
    assert browser.act_action(Action(type="click", target=by_text(obs, "Save").id)).ok
    assert browser.read_testid("echo").endswith("agree=false")


def test_navigation_actions(browser, base_url):
    browser.open(f"{base_url}/browser_page.html")
    r = browser.act_action(Action(type="goto", value=f"{base_url}/captcha_page.html"))
    assert r.ok and r.url.endswith("/captcha_page.html")
    r = browser.act_action(Action(type="back"))
    assert r.ok and r.url.endswith("/browser_page.html")
    assert browser.act_action(Action(type="scroll_down")).ok
    assert browser.act_action(Action(type="scroll_up")).ok
    t = browser.elapsed_s
    assert browser.act_action(Action(type="wait", value="300")).ok and browser.elapsed_s - t >= 0.3
    r = browser.act_action(Action(type="goto", value="javascript:alert(1)"))
    assert not r.ok and "absolute http" in r.error
    assert not browser.act_action(Action(type="dance")).ok


def test_close_twice_and_use_after_close(base_url):
    b = Browser(backend="local")
    b.open(f"{base_url}/browser_page.html")
    b.close()
    b.close()                                                     # safe
    assert not b.act_action(Action(type="scroll_down")).ok               # soft error, no crash


def test_untagged_popup_and_unlabelled_link(browser, base_url):
    obs = browser.open(f"{base_url}/untagged_popup.html")
    assert obs.modal_open                                         # no role=dialog, still a pop-up
    assert all(e.text for e in obs.elements)                      # nothing comes back blank
    assert browser.act_action(Action(type="click", target=by_text(obs, "Close").id)).ok
    obs = browser.observe_page()
    assert not obs.modal_open
    assert any(e.text == "Account settings" for e in obs.elements)   # image link labelled by its alt text
