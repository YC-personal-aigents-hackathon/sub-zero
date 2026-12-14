from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agent import credential_access, intent, trace, vault
from agent.api import Service, create_app
from channels import photon
from tests.contract.test_api import Store, client_for

DETAIL = "/subscriptions/gym"
CREDENTIALS = DETAIL + "/credentials"
PASSWORD = "test-only-9UYPXq8x"
LOGIN = {"username": "test@example.com", "password": PASSWORD}


class FakeVaultClient:
    def __init__(self):
        self.vaults = self
        self.saved = {}

    def create(self, *, name):
        vault_id = str(uuid4())
        self.saved[vault_id] = {}
        return SimpleNamespace(vault_id=vault_id)

    def Vault(self, *, vault_id):
        return SimpleNamespace(add_credentials=lambda url, **login: self.saved[vault_id].update({url: login}))

    def delete(self, vault_id):
        del self.saved[vault_id]


@pytest.fixture
def credentials():
    store = Store()
    provider = FakeVaultClient()
    service = Service(store, credential_vault=vault.Vault(store, lambda: provider))
    with TestClient(create_app(service)) as client:
        yield client, store, service, provider


def auth(service, subscription=None):
    token = service.login_links.token(subscription or {"id": "gym"})
    return {"Authorization": f"Bearer {token}"}


def test_put_get_replace_and_delete(credentials, caplog, capsys):
    client, store, service, provider = credentials
    headers = auth(service)
    initial = client.get(DETAIL, headers=headers)
    assert initial.json() == {
        "id": "gym", "service": "IronGym", "monthly_price": 40, "cap": 20, "status": "active",
        "site_url": None, "login_username": None, "has_credentials": False, "credentials_updated_at": None,
    }
    saved = client.put(CREDENTIALS, headers=headers, json=LOGIN | {"site_url": "https://site.test/account"})
    assert saved.status_code == 200
    put_body = saved.json()
    assert put_body == {"has_credentials": True, "login_username": "test@example.com",
                        "credentials_updated_at": put_body["credentials_updated_at"]}
    assert put_body["credentials_updated_at"]
    detail = client.get(DETAIL, headers=headers)
    ledger = client.get("/ledger")
    assert detail.json() == initial.json() | put_body | {"site_url": "https://site.test"}
    assert ledger.json()[0] == {
        "id": "gym", "service": "IronGym", "monthly_price": 40, "cap": 20,
        "status": "active", "history": [],
    }
    assert not ({"site_url", "login_username", "has_credentials", "credentials_updated_at"}
                & set(ledger.json()[0]))
    first_vault = store.rows("subscriptions")[0]["vault_id"]
    assert provider.saved[first_vault] == {"https://site.test": {"email": "test@example.com", "password": PASSWORD}}
    replacement = " keep leading and trailing spaces "
    updated = client.put(CREDENTIALS, headers=headers, json={"username": "new-user", "password": replacement})
    assert updated.status_code == 200
    second_vault = store.rows("subscriptions")[0]["vault_id"]
    assert first_vault not in provider.saved
    assert provider.saved[second_vault]["https://site.test"] == {"username": "new-user", "password": replacement}
    rotated = client.put(CREDENTIALS, headers=headers, json=LOGIN | {"site_url": "https://other.test"})
    assert rotated.is_success and second_vault not in provider.saved
    assert len(provider.saved) == 1
    assert set(store.tables) == {"subscriptions"}
    assert client.delete(CREDENTIALS, headers=headers).status_code == 204
    assert client.delete(CREDENTIALS, headers=headers).status_code == 204
    assert not provider.saved
    assert client.get(DETAIL, headers=headers).json() == initial.json()
    assert store.rows("subscriptions")[0]["vault_id"] is None
    stdio = capsys.readouterr()
    for record in (saved.text, detail.text, ledger.text, rotated.text, updated.text, repr(store.tables),
                   caplog.text, stdio.out, stdio.err):
        assert PASSWORD not in record and replacement not in record


def test_credentials_reject_unproved_caller_and_wrong_subscription(credentials):
    client, store, service, provider = credentials
    for headers in ({}, auth(service, {"id": "other"})):
        assert client.get(DETAIL, headers=headers).status_code == 403
        assert client.put(CREDENTIALS, headers=headers, json=LOGIN).status_code == 403
        assert client.delete(CREDENTIALS, headers=headers).status_code == 403
    assert client.get("/subscriptions/missing", headers=auth(service)).status_code == 404
    assert not provider.saved


@pytest.mark.parametrize("bad", [
    {"username": ""}, {"username": " "}, {"username": "a" * 255}, {"username": LOGIN["password"]},
    {"password": " "}, {"password": "x" * 1025}, {"site_url": "file:///tmp/a"},
    {"site_url": "https://user:secret@site.test"}, {"extra": PASSWORD},
])
def test_validation_uses_fixed_error_and_creates_no_vault(credentials, bad):
    client, _, service, provider = credentials
    response = client.put(CREDENTIALS, headers=auth(service), json=LOGIN | bad)
    assert response.status_code == 400
    assert PASSWORD not in response.text and not provider.saved


def test_provider_errors_are_fixed_and_new_vault_is_cleaned(credentials, monkeypatch, caplog):
    client, store, service, provider = credentials
    secret_key = "test-only-api-key"

    def fail(**kwargs):
        raise RuntimeError(f"provider exposed {kwargs['password']} {secret_key}")

    monkeypatch.setattr(provider, "Vault", lambda **kw: SimpleNamespace(add_credentials=fail))
    response = client.put(CREDENTIALS, headers=auth(service), json=LOGIN)
    assert response.status_code == 502
    assert response.json() == {"detail": "Could not save login details."}
    assert not provider.saved and not store.rows("subscriptions")[0].get("vault_id")
    assert PASSWORD not in caplog.text + response.text and secret_key not in caplog.text + response.text


@pytest.mark.parametrize("committed", [False, True])
def test_db_failure_during_replace_keeps_the_published_vault(credentials, monkeypatch, committed):
    client, store, service, provider = credentials
    headers = auth(service)
    assert client.put(CREDENTIALS, headers=headers, json=LOGIN).is_success
    previous = store.rows("subscriptions")[0]
    update = store.update

    def lose_response(*args, **kwargs):
        if committed:
            update(*args, **kwargs)
        raise OSError("database response lost")

    monkeypatch.setattr(store, "update", lose_response)
    replaced = client.put(CREDENTIALS, headers=headers, json=LOGIN | {"username": "new-user"})
    current = store.rows("subscriptions")[0]
    assert list(provider.saved) == [current["vault_id"]]
    if committed:
        assert replaced.is_success and current["login_username"] == "new-user"
    else:
        assert replaced.status_code == 502 and current == previous


@pytest.mark.parametrize("message", [
    f"password is {PASSWORD}", f"pwd: {PASSWORD}", f"my password {PASSWORD}",
    f"Cancel IronGym, the PASSWORD={PASSWORD}",
])
@pytest.mark.parametrize("channel", ["web", "imessage"])
def test_password_chat_stops_before_parsing_or_recording(credentials, monkeypatch, caplog, capsys, message, channel):
    client, store, _, provider = credentials
    monkeypatch.setenv("DASHBOARD_URL", "https://dash.test/")
    before = store.rows("subscriptions")

    def unexpected(*args, **kwargs):
        pytest.fail("Sensitive chat reached intent parsing, a trace, or a database write")

    monkeypatch.setattr(intent, "parse_decision", unexpected)
    monkeypatch.setattr(intent, "parse_intent", unexpected)
    monkeypatch.setattr(trace, "request", unexpected)
    monkeypatch.setattr(store, "insert", unexpected)
    monkeypatch.setattr(store, "update", unexpected)
    response = client.post("/chat", json={"channel": channel, "user_id": "user", "text": message})
    assert response.json() == {
        "reply": "Please don't send passwords in chat. Add your login securely here: https://dash.test/subscriptions/gym",
        "request_id": None,
        "pending_approval": None,
    }
    assert not photon._is_slow(message)
    stdio = capsys.readouterr()
    assert PASSWORD not in caplog.text + stdio.out + stdio.err + response.text
    assert store.rows("subscriptions") == before and not provider.saved


def test_track_replies_with_a_link_that_authorizes_only_its_subscription(credentials, monkeypatch):
    client, store, _, _ = credentials
    insert = store.insert
    monkeypatch.setattr(store, "insert", lambda table, row: insert(table, {"id": "new", **row}))
    monkeypatch.setenv("DASHBOARD_URL", "https://dash.test/")
    body = {"channel": "web", "user_id": "new-user", "text": "Track IronGym, $40/mo, my cap is $20"}
    tracked = client.post("/chat", json=body).json()["reply"]
    original = 'Tracking IronGym: $40.00/mo, spending cap $20.00. Say "Cancel IronGym" any time.'
    assert tracked.startswith(original + " Add your login securely so I can sign in for you: ")
    link = urlsplit(tracked.rsplit(" ", 1)[1])
    assert (link.scheme, link.hostname, link.path) == ("https", "dash.test", "/subscriptions/new")
    token = parse_qs(link.fragment)["login_token"][0]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/subscriptions/new", headers=headers).status_code == 200
    assert client.get(DETAIL, headers=headers).status_code == 403
    assert "#login_token=" not in client.post("/chat", json=body).json()["reply"]


def test_photon_can_recover_link_for_its_own_user(credentials, monkeypatch):
    client, _, _, _ = credentials
    monkeypatch.setenv("PHOTON_API_KEY", "test-transport-key")
    body = {"channel": "imessage", "user_id": "user", "text": f"pwd: {PASSWORD}"}
    assert "#login_token=" not in client.post("/chat", json=body).json()["reply"]
    proof = credential_access.photon_proof("user")
    signed = client.post("/chat", json=body, headers={"X-Photon-Proof": proof})
    assert "#login_token=" in signed.json()["reply"]


def test_missing_login_explains_how_to_add_it(tmp_path):
    client, store, _ = client_for(tmp_path)
    service = client.app.state.service

    def require_login():
        raise vault.LoginRequired()

    factory = service.dependency_factory

    def without_login(subscription, request):
        deps = factory(subscription, request)
        deps.browser_factory = require_login
        return deps

    service.dependency_factory = without_login
    result = client.post("/chat", json={"channel": "web", "user_id": "user", "text": "Cancel IronGym"})
    assert "Add your login securely" in result.json()["reply"]
    assert store.rows("cancel_requests")[0]["outcome"] == "stopped_safely"


def test_vault_backed_approval_requires_proof_and_cannot_reuse_a_changed_login(tmp_path):
    client, store, harness = client_for(tmp_path)
    service = client.app.state.service
    store.update("subscriptions", {"vault_id": "test-vault", "credentials_updated_at": "v1"}, id="gym")
    body = {"channel": "web", "user_id": "user", "text": "Cancel IronGym"}
    assert client.post("/chat", json=body).json()["request_id"] is None
    assert not harness.browsers
    asked = client.post("/chat", json=body, headers=auth(service)).json()
    decision = {"approval_id": asked["pending_approval"]["id"], "decision": "approved", "channel": "web"}
    assert client.post("/approve", json=decision).status_code == 403
    store.update("subscriptions", {"vault_id": None, "credentials_updated_at": None}, id="gym")
    assert client.post("/approve", json=decision).status_code == 403
    stopped = client.post("/approve", json=decision, headers=auth(service))
    assert "login changed" in stopped.json()["reply"]
    assert len(harness.browsers) == 1
    assert store.rows("cancel_requests")[0]["outcome"] == "stopped_safely"
