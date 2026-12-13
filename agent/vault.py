"""Notte owns login secrets. The subscription stores display metadata and a vault reference."""

from datetime import datetime, timezone
from urllib.parse import urlsplit

from notte_sdk import NotteClient
from notte_sdk.errors import NotteAPIError


class VaultError(RuntimeError):
    """A fixed error message at the provider boundary."""


class LoginRequired(RuntimeError):
    """The browser could not sign in."""

    def __init__(self):
        super().__init__("Login required.")


def site_origin(url: str) -> str:
    """Accept HTTPS, with HTTP available for local mock sites."""
    try:
        parsed = urlsplit(url)
        host, port = parsed.hostname, parsed.port
        if (
            not host or parsed.username is not None or any(c.isspace() for c in url)
            or parsed.scheme not in ("http", "https")
            or (parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"})
        ):
            raise ValueError
        host = host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        raise ValueError("Enter a valid HTTPS website URL.") from None
    host = f"[{host}]" if ":" in host else host
    default_port = 443 if parsed.scheme == "https" else 80
    return f"{parsed.scheme}://{host}" + (f":{port}" if port and port != default_port else "")


def status(subscription):
    return {
        "has_credentials": bool(subscription.get("vault_id")),
        "login_username": subscription.get("login_username"),
        "site_url": subscription.get("site_url"),
        "updated_at": subscription.get("credentials_updated_at"),
    }


def _delete(client, vault_id):
    try:
        client.vaults.delete(vault_id)
    except NotteAPIError as exc:
        if exc.status_code != 404:
            raise


def _discard(client, vault_id):
    try:
        _delete(client, vault_id)
    except Exception:
        # An unpublished staging vault is never reachable from a subscription.
        pass


class Vault:
    def __init__(self, store, client_factory=NotteClient):
        self.store = store
        self.client_factory = client_factory

    def save(self, subscription, site_url, username, password) -> str:
        old_id = subscription.get("vault_id")
        vault_id = None
        try:
            client = self.client_factory()
            vault_id = client.vaults.create(name=f"subzero-{subscription['id']}").vault_id
            login = {"email" if "@" in username else "username": username}
            client.Vault(vault_id=vault_id).add_credentials(url=site_url, password=password, **login)
        except Exception:
            if vault_id:
                _discard(client, vault_id)
            raise VaultError("Could not save login details.") from None

        # Publish the new vault, its display metadata and its approval version together.
        # Until that switch the previous account is the only one a browser can use.
        try:
            saved = self.store.update(
                "subscriptions",
                {"vault_id": vault_id, "site_url": site_url, "login_username": username,
                 "credentials_updated_at": datetime.now(timezone.utc).isoformat()},
                id=subscription["id"], vault_id=old_id,
            )
        except Exception:
            # A lost response can happen after Postgres commits. Check the pointer before
            # removing the staged vault so a retry can never delete the newly active login.
            try:
                saved = self.store.rows("subscriptions", id=subscription["id"], vault_id=vault_id)
            except Exception:
                raise VaultError("Could not confirm the saved login details.") from None
        if not saved:
            _discard(client, vault_id)
            raise VaultError("Could not save login details.")
        if old_id:
            try:
                _delete(client, old_id)
            except Exception:
                raise VaultError("Login was updated, but the old vault could not be removed.") from None
        return vault_id

    def clear(self, subscription) -> None:
        try:
            vault_id = subscription.get("vault_id")
            if vault_id:
                _delete(self.client_factory(), vault_id)
            cleared = self.store.update("subscriptions", dict.fromkeys(
                ("vault_id", "site_url", "login_username", "credentials_updated_at"),
            ), id=subscription["id"], vault_id=vault_id)
            if not cleared:
                raise VaultError("The login changed during removal.")
        except Exception:
            raise VaultError("Could not remove login details.") from None


def browser_secrets(vault_id: str, site_url: str) -> dict[str, str]:
    """Called from Browser at the first fill, after verifying the page origin."""
    try:
        credentials = NotteClient().Vault(vault_id=vault_id).get_credentials(url=site_url) or {}
        username = credentials.get("email") or credentials.get("username")
        password = credentials.get("password")
        if username and password:
            return {"email": username, "username": username, "password": password}
    except Exception:
        raise VaultError("Could not load login details.") from None
    raise LoginRequired()
