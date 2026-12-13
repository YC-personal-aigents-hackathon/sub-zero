"""Web chat adapter (owner: rcvgonzales). T033.

Same payload shape as /chat with `channel="web"`. Mount `router` in agent/api.py:
    from channels.web import router as web_router; app.include_router(web_router)

  POST /web/chat            {user_id, text} -> {reply, request_id, pending_approval}
  GET  /web/messages/{uid}  ?after=<id>     -> messages the agent sent this user (approval
                            requests, receipts) since `after`; the page polls this.

`send(user_id, text, image_ref)` is the outbound contract, same as channels/photon.py.
"""

from __future__ import annotations

import os
import threading
from collections import defaultdict
from typing import Callable, Optional

from fastapi import APIRouter, HTTPException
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
        _outbox[user_id].append({"id": _next_id, "text": text, "image_ref": image_ref})


def messages_since(user_id: str, after: int = 0) -> list[dict]:
    with _lock:
        return [m for m in _outbox[user_id] if m["id"] > after]


def _post_chat(channel: str, user_id: str, text: str) -> dict:
    import httpx

    base = os.environ.get("AGENT_API_URL", "http://localhost:8000")
    r = httpx.post(f"{base}/chat", json={"channel": channel, "user_id": user_id, "text": text}, timeout=60)
    r.raise_for_status()
    return r.json()


# Replaceable: agent/api.py can set `chat_fn = <in-process chat handler>` to skip the loopback.
chat_fn: Callable[[str, str, str], dict] = _post_chat


class ChatIn(BaseModel):
    user_id: str
    text: str


@router.post("/chat")
def web_chat(body: ChatIn) -> dict:
    if not body.user_id.strip() or not body.text.strip():
        raise HTTPException(status_code=400, detail="user_id and text are required")
    try:
        return chat_fn(CHANNEL, body.user_id, body.text)
    except Exception:
        raise HTTPException(status_code=502, detail="agent unavailable")


@router.get("/messages/{user_id}")
def web_messages(user_id: str, after: int = 0) -> list[dict]:
    return messages_since(user_id, after)
