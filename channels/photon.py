"""Photon channel adapter (owner: rcvgonzales). T031. Built from channels/photon_spike.py.

Inbound:  Photon Socket.IO event -> `handle_inbound` -> POST {AGENT_API_URL}/chat -> reply back.
Outbound: `send(user_id, text, image_ref)` is called by the agent API (approval requests,
          receipts). `user_id` is the sender's handle (phone number or iMessage email).

Notes from the spike (research.md R2):
  - reply by space + sender id, never `parentMessageId` (threaded iMessage replies failed).
  - Images go out as a link in the text. Attachments are opt-in: live tests showed iMessage
    accepts them but they never appear on the phone, and WhatsApp refuses them (422).
  - We report `channel="imessage"` to the API for every Photon platform (iMessage or
    WhatsApp); the API enum only has `imessage` and `web`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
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
# Replies the agent already produced but we failed to deliver: message_id -> (user_id, reply).
# Retrying these only resends text; it never reruns the agent (no duplicate cancel actions).
_pending: dict[str, tuple[str, str]] = {}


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
    """Text plus a screenshot link (used as the fallback when an attachment is refused)."""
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


def _load_image(image_ref: str) -> tuple[bytes, str, str]:
    """Return (bytes, content_type, filename) for a local path or http(s) URL."""
    import mimetypes

    name = image_ref.split("?")[0].rsplit("/", 1)[-1] or "screenshot.png"
    ctype = mimetypes.guess_type(name)[0] or "image/png"
    if image_ref.startswith(("http://", "https://")):
        import httpx

        r = httpx.get(image_ref, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("content-type", ctype).split(";")[0], name
    with open(image_ref, "rb") as f:
        return f.read(), ctype, name


def _photon_send_image(space_id: str, sender_id: str, image_ref: str, key: str) -> None:
    """Upload then send as an attachment. Raises on any failure (caller falls back to a link).
    Live findings: upload works (201); WhatsApp personal spaces reject attachments with
    422 UNSUPPORTED_CONTENT. Captions are Telegram-only, so text is a separate message."""
    import httpx

    data, ctype, filename = _load_image(image_ref)
    boundary = "photon-part"
    meta = json.dumps({"contentType": ctype, "sizeBytes": len(data), "filename": filename}).encode()
    body = (
        f"--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode() + meta
        + f"\r\n--{boundary}\r\nContent-Type: {ctype}\r\n\r\n".encode() + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    base = f"{HOST}/v1/projects/{os.environ['PHOTON_PROJECT_ID']}"
    up = httpx.post(
        f"{base}/attachments", content=body, timeout=60,
        headers={**_headers(), "Content-Type": f"multipart/related; boundary={boundary}", "Idempotency-Key": f"up-{key}"},
    )
    up.raise_for_status()
    sent = httpx.post(
        f"{base}/messages", timeout=60, headers={**_headers(), "Idempotency-Key": key},
        json={"spaceId": space_id, "senderId": sender_id,
              "content": {"type": "attachment", "attachmentId": up.json()["id"]}},
    )
    sent.raise_for_status()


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
    image_fn: Callable[[str, str, str, str], None] = _photon_send_image,
    lookup_fn: Callable[[str], Optional[tuple[str, str]]] = _lookup_route,
    key: Optional[str] = None,
    attachments: Optional[bool] = None,
) -> None:
    """Outbound contract: send(user_id, text, image_ref). Raises LookupError if the user
    has never messaged us (we cannot start a conversation without a space).

    The screenshot always goes out as a link inside the text, because live tests showed
    Photon accepts iMessage attachments (`dispatched`) yet they never appear on the phone,
    and personal WhatsApp refuses them. Real attachments are opt-in (PHOTON_SEND_ATTACHMENTS=1)
    and sent in addition to the link, never instead of it. `image_ref` should be a public URL."""
    route = _routes.get(user_id) or lookup_fn(user_id)
    if route is None:
        raise LookupError(f"no Photon conversation known for {user_id!r}")
    _routes[user_id] = route
    base = key or "out-" + hashlib.sha256(f"{user_id}|{text}|{image_ref}".encode()).hexdigest()[:24]
    send_fn(route[0], route[1], format_outbound(text, image_ref), base)
    if attachments is None:
        attachments = os.environ.get("PHOTON_SEND_ATTACHMENTS") == "1"
    if image_ref and attachments:
        try:
            image_fn(route[0], route[1], image_ref, f"{base}-img")
        except Exception:
            pass  # the link already went out


# --- Listener position (survives restarts) -----------------------------------------------

def cursor_path() -> str:
    return os.environ.get("PHOTON_CURSOR_FILE", ".photon_cursor")


def load_cursor(path: Optional[str] = None) -> int:
    """Last processed event number, or 0 if none or unreadable (start from new events)."""
    try:
        with open(path or cursor_path()) as f:
            return max(0, int(f.read().strip() or 0))
    except (OSError, ValueError):
        return 0


def save_cursor(seq: int, path: Optional[str] = None) -> None:
    """Atomic write so a crash cannot leave a half-written number."""
    path = path or cursor_path()
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w") as f:
            f.write(str(int(seq)))
        os.replace(tmp, path)
    except OSError:
        pass  # a missed save only means a few events may replay; replies are deduped by message id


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
    """Process one Photon message. Returns the reply text, or None if ignored.

    Never raises. The agent runs at most once per message: if delivery of the reply fails, the
    reply is parked in `_pending` and `retry_pending` resends it later."""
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
        try:
            send_fn(inbound.user_id, reply)
        except Exception:
            _pending[inbound.message_id] = (inbound.user_id, reply)
    return reply or None


def retry_pending(send_fn: Callable[[str, str], None] = send) -> int:
    """Resend parked replies. Returns how many are still undelivered."""
    for mid, (user_id, reply) in list(_pending.items()):
        try:
            send_fn(user_id, reply)
            del _pending[mid]
        except Exception:
            pass
    return len(_pending)


async def listen() -> None:
    """Run forever: Socket.IO in, `handle_inbound` for each message. No public URL needed."""
    import socketio

    project_id = os.environ["PHOTON_PROJECT_ID"]
    sio = socketio.AsyncClient()
    cursor = load_cursor()  # resume after a restart without skipping or replaying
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
                    save_cursor(cursor)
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
            queue.put_nowait((seq, event["data"]["object"]))

    await sio.connect(
        HOST,
        socketio_path=f"/v1/projects/{project_id}/events/ws",
        transports=["websocket"],
        headers={"Authorization": _headers()["Authorization"]},
    )
    try:
        while True:
            try:
                seq, msg = await asyncio.wait_for(queue.get(), timeout=10)
            except asyncio.TimeoutError:
                if _pending:
                    await asyncio.to_thread(retry_pending)
                continue
            try:
                await asyncio.to_thread(handle_inbound, msg)  # blocking HTTP, keep the loop free
            except Exception:
                pass  # one bad message must never stop the listener
            save_cursor(seq)  # this message's own event number, only after it was handled (or parked for retry)
    finally:
        await sio.disconnect()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    asyncio.run(listen())
