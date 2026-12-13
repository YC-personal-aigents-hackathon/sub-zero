"""Supabase access (owner: cliu78). Service-role client: agent process only."""
from supabase import Client, create_client

from agent import config


def client() -> Client:
    return create_client(config.get("SUPABASE_URL"), config.get("SUPABASE_SERVICE_ROLE_KEY"))


def log_event(request_id: str, kind: str, payload: dict) -> None:
    client().table("events").insert({"request_id": request_id, "kind": kind, "payload": payload}).execute()
