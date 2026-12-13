from agent import config


def test_known_credentials_includes_vault_values(monkeypatch):
    monkeypatch.setenv("VAULT_EMAIL", "member@example.test")
    monkeypatch.setenv("VAULT_PASSWORD", "test-password-123")

    known = config.known_credentials()

    assert "member@example.test" in known
    assert "test-password-123" in known
