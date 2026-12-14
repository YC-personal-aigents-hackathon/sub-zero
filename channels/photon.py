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
import tempfile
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


def _user_for(handle: str) -> str:
    """Demo link: with PHOTON_DEMO_USER set (e.g. "demo-user"), every paired phone acts as that user, so a
    phone chat and the dashboard share subscriptions. Replies still route back to the phone because the
    route is learned under this id. Unset (default): the sender's handle is the user id, as before."""
    return os.environ.get("PHOTON_DEMO_USER", "").strip() or handle


def parse_inbound(message: dict) -> Optional[Inbound]:
    """Return an Inbound for a plain human text message, else None."""
    try:
        if message.get("platform") == "email":
            return None
        if message["sentBy"]["kind"] != "human":
            return None
        if str(message["sentBy"]["handle"]).startswith("web-"):
            return None  # "web-" ids belong to browser sessions; a phone handle can never claim one
        content = message["content"]
        if content.get("type") != "text" or not (content.get("text") or "").strip():
            return None
        return Inbound(
            message_id=message["id"],
            user_id=_user_for(message["sentBy"]["handle"]),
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


def _read_state(path: str) -> tuple[int, dict]:
    """Read the cursor and pending replies; accept a legacy plain integer cursor."""
    try:
        raw = open(path).read().strip()
    except OSError:
        return 0, {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        try:
            return max(0, int(raw or 0)), {}
        except ValueError:
            return 0, {}
    if type(value) is int:  # legacy file written by the first cursor implementation
        return max(0, value), {}
    if not isinstance(value, dict):
        return 0, {}
    try:
        cursor = max(0, int(value.get("cursor", 0)))
    except (TypeError, ValueError):
        cursor = 0
    pending = value.get("pending", {})
    return cursor, pending if isinstance(pending, dict) else {}


def _write_state(path: str, cursor: int, pending: dict) -> bool:
    """Atomically persist cursor and pending replies with owner-only file permissions."""
    tmp = None
    try:
        directory = os.path.dirname(os.path.abspath(path))
        fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"cursor": max(0, int(cursor)), "pending": pending}, f, separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except (OSError, TypeError, ValueError):
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def load_cursor(path: Optional[str] = None) -> int:
    """Last processed event number, or 0 if none or unreadable (start from new events)."""
    return _read_state(path or cursor_path())[0]


def save_cursor(seq: int, path: Optional[str] = None) -> bool:
    """Atomically update the cursor while preserving any replies waiting to be sent."""
    path = path or cursor_path()
    _, pending = _read_state(path)
    return _write_state(path, seq, pending)


def load_pending(path: Optional[str] = None) -> dict[str, tuple[str, str]]:
    """Load replies parked before a restart; their message ids must not rerun the agent."""
    _, stored = _read_state(path or cursor_path())
    pending = {}
    for message_id, item in stored.items():
        if not isinstance(message_id, str) or not message_id or not isinstance(item, dict):
            continue
        user_id, reply = item.get("user_id"), item.get("reply")
        if not isinstance(user_id, str) or not isinstance(reply, str):
            continue
        route = item.get("route")
        if (isinstance(route, list) and len(route) == 2
                and all(isinstance(part, str) for part in route)):
            _routes[user_id] = (route[0], route[1])
        pending[message_id] = (user_id, reply)
    return pending


def save_pending(path: Optional[str] = None) -> bool:
    """Persist parked replies and delivery routes alongside the cursor."""
    path = path or cursor_path()
    cursor, _ = _read_state(path)
    stored = {
        message_id: {"user_id": user_id, "reply": reply,
                     "route": list(_routes[user_id]) if user_id in _routes else None}
        for message_id, (user_id, reply) in _pending.items()
    }
    return _write_state(path, cursor, stored)


# --- Inbound handling ---------------------------------------------------------------------

def post_chat(channel: str, user_id: str, text: str) -> dict:
    """POST /chat on the agent API. Returns the JSON body."""
    import httpx
    from agent.credential_access import photon_proof

    base = os.environ.get("AGENT_API_URL", "http://localhost:8000")
    r = httpx.post(f"{base}/chat", json={"channel": channel, "user_id": user_id, "text": text},
                   headers={"X-Photon-Proof": photon_proof(user_id)},
                   timeout=int(os.environ.get("AGENT_TIMEOUT", "240")))
    r.raise_for_status()
    return r.json()


def _is_slow(text: str) -> bool:
    """Cancel requests and YES/NO answers start a browser run, so say so right away."""
    from agent import credential_access, intent
    if credential_access.has_password_label(text):
        return False
    return intent.parse_decision(text) is not None or intent.parse_intent(text).name == "cancel"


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
    if _is_slow(inbound.text):
        try:
            send_fn(inbound.user_id, "Working on it. This can take about a minute.")
        except Exception:
            pass  # the real reply still follows
    try:
        body = chat_fn(CHANNEL, inbound.user_id, inbound.text)
        reply = body.get("reply") or ""
        shot = (body.get("pending_approval") or {}).get("screenshot_ref")
        if reply and shot:
            reply = format_outbound(reply, shot)  # approval screenshot goes out as a link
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
    _pending.update(load_pending())
    _seen.update(_pending)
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
                    save_pending()
                continue
            try:
                await asyncio.to_thread(handle_inbound, msg)  # blocking HTTP, keep the loop free
            except Exception:
                pass  # one bad message must never stop the listener
            # Persist a failed send before advancing the cursor. If the write fails,
            # keep the old cursor so Photon can replay the message after a restart.
            if not _pending or save_pending():
                save_cursor(seq)  # checkpoint this message, never a later queued event
    finally:
        await sio.disconnect()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    asyncio.run(listen())
