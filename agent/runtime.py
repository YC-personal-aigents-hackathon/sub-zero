"""Production wiring for the API: adapter + Notte browser + OpenAI model + Postgres checkpointer.

Run:  uv run uvicorn agent.runtime:app --port 8010
Needs .env (OPENAI_API_KEY, NOTTE_API_KEY, SUPABASE_*, SUPABASE_DB_URL, MOCKSITE_URL, VAULT_EMAIL, VAULT_PASSWORD).
The approval waits in the Postgres checkpoint, so a restart does not lose a pending approval.
"""
import os

import psycopg
from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

load_dotenv()

from adapters import base, irongym, mockgyms  # noqa: E402,F401  (importing registers the adapters: IronGym + every mock variant)
from agent import config, loop, playbook  # noqa: E402
from agent.api import Service, create_app  # noqa: E402
from agent.channels_setup import mount_channels  # noqa: E402


def dependency_factory(subscription, request):
    adapter = base.get(subscription["adapter"])
    parts = adapter.loop_parts(
        run_id=request["id"], backend=os.getenv("BROWSER_BACKEND", "cloud"), require_login=True,
        vault_id=subscription.get("vault_id"), vault_site_url=subscription.get("site_url"),
    )
    noop = lambda *a, **k: None  # api.Service replaces record/event/update/prepare_approval with ledger writers
    return loop.Dependencies(**parts, model=loop.openai_model, record=noop, event=noop, update=noop,
                             prepare_approval=noop)


def make_service() -> Service:
    conn = psycopg.connect(config.get("SUPABASE_DB_URL"), autocommit=True, prepare_threshold=0, row_factory=dict_row)
    saver = PostgresSaver(conn)
    saver.setup()
    # Playbooks (US6): replay a verified route on a repeat cancel, save one after each verified pass.
    # PLAYBOOK_STORE=supabase keeps them in the `playbooks` table (survives restarts); default is a local dir.
    return Service(dependency_factory=dependency_factory, checkpointer=saver, playbooks=playbook.default_store())


service = make_service()
app = create_app(service)
mount_channels(app, service)  # web chat + phone sign-up (rcvgonzales)
