"""Production wiring for the cancellation runtime (the missing half of `agent.api.Service`).

`Service` needs a `dependency_factory(subscription, request) -> loop.Dependencies` and a
checkpointer. Tests supply fakes; this module supplies the real ones:

  - the site adapter from the registry, picked by `subscription["adapter"]` (adapters/),
    which brings the real browser factory, page-fact resolver, restore and renewal check;
  - the OpenAI model from `MODEL_LOOP` (`loop.openai_model`);
  - a credential guard that knows the vault password;
  - a Postgres checkpointer on `SUPABASE_DB_URL` so approval can wait indefinitely.

`Service` replaces record / event / update / prepare_approval / approved_rows with its own
ledger-backed ones, so the no-op placeholders here are never used in a real run.
"""

from __future__ import annotations

import os
import uuid
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Callable

import adapters.irongym  # noqa: F401  (registers the IronGym adapter)
from adapters import base as adapter_registry
from agent import loop

_stack = ExitStack()  # keeps the Postgres connection open for the life of the process


def _env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name, default)
    if not v:
        raise RuntimeError(f"missing env var {name} (see .env.example)")
    return v


def known_secrets() -> tuple[str, ...]:
    """Values that must never appear in any prompt, log, trace or reply."""
    return tuple(v for v in (os.environ.get("VAULT_PASSWORD"),) if v)


def dependency_factory(subscription: dict, request: dict, *, model: Callable | None = None,
                       backend: str | None = None, site=None) -> loop.Dependencies:
    """Real dependencies for one cancel request on one subscription.

    `site` overrides the registry lookup (the registered adapters read MOCKSITE_URL when imported,
    so tests that start their own server pass one built for that URL)."""
    if site is None:
        try:
            site = adapter_registry.get(subscription["adapter"])
        except KeyError:
            raise RuntimeError(f"no site adapter registered for {subscription.get('adapter')!r}") from None
    # One mock-site account per request, so a demo can be repeated from a clean membership.
    parts = site.loop_parts(run_id=request["id"], backend=backend)
    noop = lambda *a, **k: None  # noqa: E731  (Service replaces these with ledger-backed versions)
    return loop.Dependencies(
        model=model or loop.openai_model,
        model_name=_env("MODEL_LOOP"),
        record=noop, event=noop, update=noop, prepare_approval=noop,
        guard=loop.CredentialGuard(known_values=known_secrets()),
        max_steps=int(os.environ.get("MAX_STEPS", "40")),
        **parts,
    )


def postgres_checkpointer():
    """PostgresSaver on SUPABASE_DB_URL; tables created if missing; no approval timeout."""
    from langgraph.checkpoint.postgres import PostgresSaver

    saver = _stack.enter_context(PostgresSaver.from_conn_string(_env("SUPABASE_DB_URL")))
    saver.setup()
    return saver


def create_service(*, store=None, checkpointer=None, factory=None):
    """`Service` wired for real. Pass fakes to run the same code path in tests."""
    from agent.api import Service

    return Service(
        store=store,
        dependency_factory=factory or dependency_factory,
        checkpointer=checkpointer if checkpointer is not None else postgres_checkpointer(),
    )
