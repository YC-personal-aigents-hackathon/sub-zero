"""Photon channel adapter (owner: rcvgonzales). T031. Built from channels/photon_spike.py.

Inbound:  Photon Socket.IO event -> `handle_inbound` -> POST {AGENT_API_URL}/chat -> reply back.
Outbound: `send(user_id, text, image_ref)` is called by the agent API (approval requests,
          receipts). `user_id` is the sender's handle (phone number or iMessage email).

Notes from the spike (research.md R2):
  - reply by space + sender id, never `parentMessageId` (threaded iMessage replies failed).
  - Beta iMessage supports attachments in the docs but that is untested, so an image is
    sent as a link in the text (`format_outbound`).
  - We report `channel="imessage"` to the API for every Photon platform (iMessage or
    WhatsApp); the API enum only has `imessage` and `web`.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import dataclass
from typing import Callable, Optional

API_VERSION = "2026-07-01"
HOST = "https://api.photon.codes"
CHANNEL = "imessage"


@dataclass(frozen=True)
class Inbound:
    message_id: str
    user_id: str  # sender handle
    text: str
    space_id: str
    sender_id: str  # our agent user in that space (receivedBy.id)


# handle -> (space_id, sender_id), learned from inbound messages
_routes: dict[str, tuple[str, str]] = {}
_seen: set[str] = set()


def parse_inbound(message: dict) -> Optional[Inbound]:
    """Return an Inbound for a plain human text message, else None."""
    try:
        if message.get("platform") == "email":
            return None
        if message["sentBy"]["kind"] != "human":
            return None
        content = message["content"]
        if content.get("type") != "text" or not (content.get("text") or "").strip():
            return None
        return Inbound(
            message_id=message["id"],
            user_id=message["sentBy"]["handle"],
            text=content["text"],
            space_id=message["space"]["id"],
            sender_id=message["receivedBy"]["id"],
        )
    except (KeyError, TypeError):
        return None


def format_outbound(text: str, image_ref: Optional[str] = None) -> str:
    """Attachment support is unconfirmed, so a screenshot goes out as a link."""
    return f"{text}\n\nScreenshot: {image_ref}" if image_ref else text


# --- Photon calls (replaceable in tests) -------------------------------------------------

def _headers() -> dict:
    return {
        "Authorization": f"Bearer {os.environ['PHOTON_API_KEY']}",
        "Photon-Version": API_VERSION,
    }


def _photon_send(space_id: str, sender_id: str, text: str, key: str) -> None:
    from photon_api import Photon
    from photon_api.rpc_generated import SendMessageInput

    with Photon(headers=_headers()) as photon:
        photon.projects.send_message(
            SendMessageInput.model_validate({
                "path": {"id": os.environ["PHOTON_PROJECT_ID"]},
                "headers": {"idempotency-key": key},
                "body": {
                    "spaceId": space_id,
                    "senderId": sender_id,
                    "content": {"type": "text", "format": "plain", "text": text},
                },
            })
        )


def _lookup_route(user_id: str) -> Optional[tuple[str, str]]:
    """Find the space for a handle from recent received messages (e.g. after a restart)."""
    from photon_api import Photon
    from photon_api.rpc_generated import ListMessagesInput

    with Photon(headers=_headers()) as photon:
        page = photon.projects.list_messages(
            ListMessagesInput.model_validate({
                "path": {"id": os.environ["PHOTON_PROJECT_ID"]},
                "query": {"direction": "received", "pageSize": 50},
            })
        )
    for m in page.items:
        inbound = parse_inbound(m.model_dump(mode="json"))
        if inbound and inbound.user_id == user_id:
            return inbound.space_id, inbound.sender_id
    return None


def send(
    user_id: str,
    text: str,
    image_ref: Optional[str] = None,
    *,
    send_fn: Callable[[str, str, str, str], None] = _photon_send,
    lookup_fn: Callable[[str], Optional[tuple[str, str]]] = _lookup_route,
    key: Optional[str] = None,
) -> None:
    """Outbound contract: send(user_id, text, image_ref). Raises LookupError if the user
    has never messaged us (we cannot start a conversation without a space)."""
    route = _routes.get(user_id) or lookup_fn(user_id)
    if route is None:
        raise LookupError(f"no Photon conversation known for {user_id!r}")
    _routes[user_id] = route
    body = format_outbound(text, image_ref)
    send_fn(route[0], route[1], body, key or "out-" + hashlib.sha256(f"{user_id}|{body}".encode()).hexdigest()[:24])


# --- Inbound handling ---------------------------------------------------------------------

def post_chat(channel: str, user_id: str, text: str) -> dict:
    """POST /chat on the agent API. Returns the JSON body."""
    import httpx

    base = os.environ.get("AGENT_API_URL", "http://localhost:8000")
    r = httpx.post(f"{base}/chat", json={"channel": channel, "user_id": user_id, "text": text}, timeout=60)
    r.raise_for_status()
    return r.json()


def handle_inbound(
    message: dict,
    *,
    chat_fn: Callable[[str, str, str], dict] = post_chat,
    send_fn: Callable[[str, str], None] = send,
) -> Optional[str]:
    """Process one Photon message. Returns the reply text sent, or None if ignored.
    Never raises: an agent error becomes a short apology so the user is not left hanging."""
    inbound = parse_inbound(message)
    if inbound is None or inbound.message_id in _seen:
        return None
    _seen.add(inbound.message_id)
    _routes[inbound.user_id] = (inbound.space_id, inbound.sender_id)
    try:
        reply = chat_fn(CHANNEL, inbound.user_id, inbound.text).get("reply") or ""
    except Exception:
        reply = "Sorry, I hit an error and could not process that. Please try again."
    if reply:
        send_fn(inbound.user_id, reply)
    return reply or None


async def listen() -> None:
    """Run forever: Socket.IO in, `handle_inbound` for each message. No public URL needed."""
    import socketio

    project_id = os.environ["PHOTON_PROJECT_ID"]
    sio = socketio.AsyncClient()
    cursor = 0
    queue: asyncio.Queue = asyncio.Queue()

    @sio.event
    async def connect():
        done = asyncio.Event()

        def on_sub(result):
            nonlocal cursor
            if result["ok"]:
                start = result.get("startSeq") or 0
                if cursor == 0 and start > 0:
                    cursor = start
                print("Photon channel listening.")
            else:
                print("Photon subscribe failed:", result["error"]["code"])
            done.set()

        await sio.emit("subscribe", {"startSeq": cursor, "apiVersion": API_VERSION}, callback=on_sub)
        await asyncio.wait_for(done.wait(), timeout=10)

    @sio.on("delivery")
    def delivery(event, metadata):
        nonlocal cursor
        seq = metadata["seq"]
        if seq <= cursor:
            return
        cursor = seq
        if event["type"] == "message.received":
            queue.put_nowait(event["data"]["object"])

    await sio.connect(
        HOST,
        socketio_path=f"/v1/projects/{project_id}/events/ws",
        transports=["websocket"],
        headers={"Authorization": _headers()["Authorization"]},
    )
    try:
        while True:
            msg = await queue.get()
            await asyncio.to_thread(handle_inbound, msg)  # blocking HTTP, keep the loop free
    finally:
        await sio.disconnect()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    asyncio.run(listen())
