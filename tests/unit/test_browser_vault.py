from types import SimpleNamespace

import pytest
from notte_core.credentials import EMAIL, PASSWORD

from agent import vault
from agent.browser import Action, Browser, Element


@pytest.mark.parametrize("backend", ["cloud", "local"])
def test_vault_retrieval_is_lazy_and_fill_uses_safe_values(monkeypatch, backend):
    password = "Test!/Password$"
    calls = []
    browser = Browser(backend=backend, vault_id="personal-vault", vault_site_url="https://site.test")
    executed = []

    def load(vault_id, site_url):
        calls.append((vault_id, site_url))
        return {"email": "person@example.com", "password": password}

    monkeypatch.setattr(vault, "browser_secrets", load)
    monkeypatch.setattr(browser, "_current_url", lambda: "https://site.test/login")

    def execute(**action):
        executed.append(action["value"])
        return SimpleNamespace(success=False, message=f"Provider failure on {password}")

    browser._session = SimpleNamespace(execute=execute, stop=lambda: None)
    browser._targets = {
        "I1": (Element("I1", "input", "Email"), "#email"),
        "I2": (Element("I2", "input", "Password"), "#password"),
    }
    assert not calls
    assert not browser.act_action(Action("fill", "I1", "{{vault:email}}")).ok
    result = browser.act_action(Action("fill", "I2", "{{vault:password}}"))
    assert password not in result.error
    assert calls == [("personal-vault", "https://site.test")]
    assert [str(value) for value in executed] == [EMAIL, PASSWORD]
    if backend == "local":
        assert executed[1].get_secret_value() == password
    assert browser._scrub("https://site.test/?value=Test%21%2FPassword%24") == (
        "https://site.test/?value={{vault:password}}"
    )
    browser.close()
    assert not browser._secrets


def test_vault_login_cannot_fill_on_another_origin_or_use_demo_fallback(monkeypatch):
    monkeypatch.setenv("VAULT_PASSWORD", "demo-only")
    browser = Browser(vault_id="personal-vault", vault_site_url="https://site.test")
    monkeypatch.setattr(browser, "_current_url", lambda: "https://other.site.test/login")
    assert browser._resolve_secret("{{vault:password}}") is None
    assert Browser()._resolve_secret("{{vault:password}}") == "demo-only"
