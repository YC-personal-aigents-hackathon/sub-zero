"""Supabase access (owner: cliu78). Service-role client: agent process only."""
from functools import lru_cache

from supabase import Client, create_client

from agent import config


@lru_cache(maxsize=4)
def _client(url: str, key: str) -> Client:
    return create_client(url, key)


def client() -> Client:
    """One shared client per (url, key): building a new one per query cost a fresh connection every time."""
    return _client(config.get("SUPABASE_URL"), config.get("SUPABASE_SERVICE_ROLE_KEY"))


def log_event(request_id: str, kind: str, payload: dict) -> None:
    client().table("events").insert({"request_id": request_id, "kind": kind, "payload": payload}).execute()


class VirtualCard:
    """Simulated card backed by the authoritative mutable subscription row/object.

    The limit is derived on every charge, so explicit cap updates cannot leave a
    stale card limit. `spent` records successful charges; the cap is per charge,
    not a lifetime balance. This object performs no database or payment I/O.
    """

    def __init__(self, subscription, *, spent=0):
        from agent.policy import _money

        self._subscription = subscription
        self._spent = _money(spent)
        self.limit  # Validate the subscription cap immediately.

    @property
    def limit(self):
        from collections.abc import Mapping
        from agent.policy import _money

        cap = (self._subscription["cap"] if isinstance(self._subscription, Mapping)
               else self._subscription.cap)
        return _money(cap)

    @property
    def spent(self):
        return self._spent

    def charge(self, amount) -> bool:
        """Decline and trace invalid/over-limit charges, independently of check()."""
        from agent import trace
        from agent.policy import _money

        try:
            charge = _money(amount)
            limit = self.limit
        except (ValueError, KeyError, AttributeError):
            trace.block("P1", "virtual_card: declined invalid charge or limit")
            return False
        if charge > limit:
            trace.block("P1", f"virtual_card: declined charge {charge} above limit {limit}")
            return False
        self._spent += charge
        return True
