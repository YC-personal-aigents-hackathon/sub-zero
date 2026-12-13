"""Web chat adapter (owner: rcvgonzales). T033.

Same payload shape as /chat with `channel="web"`. Mount `router` in agent/api.py:
    from channels.web import router as web_router; app.include_router(web_router)

The user ID is NEVER taken from the client. A browser first calls `POST /web/session`, which
creates a server-side user ID and returns an unguessable session token. Every other route
needs `Authorization: Bearer <token>` and derives the user ID from it, so one visitor cannot
read or act on another's cancellations, approvals, receipts or screenshots.

  POST /web/session         -> {token}                      (no body)
  POST /web/chat            {text} -> {reply, request_id, pending_approval}
  GET  /web/messages        ?after=<id> -> messages the agent sent this session (approval
                            requests, receipts); the page polls this.

`send(user_id, text, image_ref)` is the outbound contract (same as channels/photon.py); the
agent API calls it with the server-side user ID it got from `/chat`.
"""

from __future__ import annotations

import os
import secrets
import threading
import uuid
from collections import defaultdict
from typing import Callable, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

CHANNEL = "web"
router = APIRouter(prefix="/web", tags=["web"])

_lock = threading.Lock()
_outbox: dict[str, list[dict]] = defaultdict(list)
_next_id = 0


def send(user_id: str, text: str, image_ref: Optional[str] = None) -> None:
    global _next_id
    with _lock:
        _next_id += 1
        box = _outbox[user_id]
        box.append({"id": _next_id, "text": text, "image_ref": image_ref})
        del box[:-MAX_OUTBOX]  # keep the newest only; a closed tab cannot grow memory forever


def messages_since(user_id: str, after: int = 0) -> list[dict]:
    with _lock:
        return [m for m in _outbox[user_id] if m["id"] > after]


def _post_chat(channel: str, user_id: str, text: str) -> dict:
    import httpx

    base = os.environ.get("AGENT_API_URL", "http://localhost:8000")
    r = httpx.post(f"{base}/chat", json={"channel": channel, "user_id": user_id, "text": text},
                  timeout=int(os.environ.get("AGENT_TIMEOUT", "240")))
    r.raise_for_status()
    return r.json()


# Replaceable: agent/api.py can set `chat_fn = <in-process chat handler>` to skip the loopback.
chat_fn: Callable[[str, str, str], dict] = _post_chat


_sessions: dict[str, str] = {}  # token -> user_id (server-generated)
MAX_SESSIONS = 5000   # /web/session is unauthenticated: bound it, oldest session drops first
MAX_OUTBOX = 200
MAX_TEXT = 2000


def new_session() -> tuple[str, str]:
    token, user_id = secrets.token_urlsafe(32), f"web-{uuid.uuid4().hex}"
    with _lock:
        _sessions[token] = user_id
        while len(_sessions) > MAX_SESSIONS:
            old = _sessions.pop(next(iter(_sessions)))
            _outbox.pop(old, None)
    return token, user_id


def user_for(authorization: Optional[str]) -> str:
    """Resolve `Authorization: Bearer <token>` to a user ID or raise 401."""
    scheme, _, token = (authorization or "").partition(" ")
    with _lock:
        user_id = _sessions.get(token) if scheme.lower() == "bearer" else None
    if not user_id:
        raise HTTPException(status_code=401, detail="missing or invalid session")
    return user_id


class ChatIn(BaseModel):
    text: str


@router.post("/session")
def web_session() -> dict:
    token, _ = new_session()
    return {"token": token}


@router.post("/chat")
def web_chat(body: ChatIn, authorization: Optional[str] = Header(default=None)) -> dict:
    user_id = user_for(authorization)
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="text is required")
    if len(body.text) > MAX_TEXT:
        raise HTTPException(status_code=413, detail=f"message too long (max {MAX_TEXT} characters)")
    try:
        return chat_fn(CHANNEL, user_id, body.text)
    except HTTPException:
        raise  # the agent's own 400/404/409 are the real answer
    except Exception:
        raise HTTPException(status_code=502, detail="agent unavailable")


@router.get("/messages")
def web_messages(after: int = 0, authorization: Optional[str] = Header(default=None)) -> list[dict]:
    return messages_since(user_for(authorization), after)
