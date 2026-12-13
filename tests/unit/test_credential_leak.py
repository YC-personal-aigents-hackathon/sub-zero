import pytest

from agent.loop import CredentialGuard, CredentialLeak
from agent import policy
from tests.integration.test_loop import harness


def test_placeholders_allowed_and_exception_redacted():
    guard = CredentialGuard(("synthetic-password",))
    assert guard.check("{{vault:gym_password}}")
    with pytest.raises(CredentialLeak) as exc:
        guard.check({"observation": "synthetic-password"})
    assert "synthetic-password" not in str(exc.value)


@pytest.mark.parametrize("surface", ["page", "model", "lesson", "goal", "span"])
def test_leak_stops_before_prompt_or_span(tmp_path, surface):
    secret = "synthetic-password"
    options = {"guard": CredentialGuard((secret,))}
    if surface == "page":
        options["pages"] = [secret]
    if surface == "model":
        options["model"] = lambda *a: {"instruction": secret}
    if surface == "span":
        options["check"] = lambda *args: policy.Block("P5", secret)
    h = harness(tmp_path, **options)
    if surface == "goal":
        h.initial["goal"] = secret
    if surface == "lesson":
        h.lessons.write_text(secret)
    result = h.graph.invoke(h.initial, h.cfg)
    assert result["outcome"] == "fail"
    assert "P5" in result["reply"]
    assert secret not in str(h.records + h.events + h.updates + h.prompts)
    assert not any(b.actions for b in h.browsers)


def test_process_credentials_are_guarded_by_default(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-process-key")
    with pytest.raises(CredentialLeak):
        CredentialGuard().check("synthetic-process-key")
