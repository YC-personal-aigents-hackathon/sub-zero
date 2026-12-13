"""T005 spike: Photon hello round trip (message in, reply out) against a stub agent.

Uses Photon Beta (2.0): REST client `photonhq-api` for sending, Socket.IO for receiving
(no public URL needed). Key format `pho_sk_...` + project id `pho_prj_...`.
Docs: https://photon.codes/docs/beta/get-started/receive-messages.md and send-messages.md

Env (never commit): PHOTON_API_KEY, PHOTON_PROJECT_ID.
Needs project:read and project:write on the key.

Run:  pip install photonhq-api==0.6.0 "python-socketio[asyncio_client]" aiohttp
      python -m channels.photon_spike            # listen + reply
      python -m channels.photon_spike --check    # only verify credentials, no listening

What it records for research.md R2 (printed as FINDINGS lines):
  - the shape of an inbound event (platform, content.type, attachments)
  - whether the reply send succeeds
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

API_VERSION = "2026-07-01"
HOST = "https://api.photon.codes"


def _env(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        sys.exit(f"Set {name} (see .env; never commit it)")
    return v


def stub_agent(text: str) -> str:
    """Stand-in for POST /chat. Uses the real intent parser so the demo is honest."""
    from agent.intent import parse_intent

    i = parse_intent(text)
    if i.name == "unknown":
        return i.clarification or "Sorry, I didn't get that."
    return f"[stub] I understood: {i.name}" + (f" {i.service}" if i.service else "")


def _headers() -> dict:
    return {"Authorization": f"Bearer {_env('PHOTON_API_KEY')}", "Photon-Version": API_VERSION}


async def check() -> None:
    """Verify credentials by listing received messages.

    Finding: SDK 0.6.0 `projects.get` raises ResponseValidationError against the live
    API (raw GET works), so we use list_messages, which validates fine.
    """
    from photon_api import AsyncPhoton
    from photon_api.rpc_generated import ListMessagesInput

    async with AsyncPhoton(headers=_headers()) as photon:
        page = await photon.projects.list_messages(
            ListMessagesInput.model_validate({
                "path": {"id": _env("PHOTON_PROJECT_ID")},
                "query": {"direction": "received", "pageSize": 5},
            })
        )
        print(f"OK: {len(page.items)} recent message(s)")
        for m in page.items:
            # Metadata only (P5): message text could contain a credential a user typed.
            d = m.model_dump(mode="json")
            print(" ", d.get("platform"), (d.get("content") or {}).get("type"))


async def run() -> None:
    import socketio
    from photon_api import AsyncPhoton
    from photon_api.rpc_generated import SendMessageInput

    project_id = _env("PHOTON_PROJECT_ID")
    photon = AsyncPhoton(headers=_headers())
    sio = socketio.AsyncClient()
    cursor = 0
    queue: asyncio.Queue = asyncio.Queue()

    async def reply(message: dict) -> None:
        content = message["content"]
        print("FINDINGS inbound:", json.dumps(
            {"platform": message.get("platform"), "content_type": content.get("type"),
             "keys": sorted(content.keys())}))
        if message["platform"] == "email" or message["sentBy"]["kind"] != "human":
            return
        if content["type"] != "text":
            print("FINDINGS non-text content received:", content["type"])
            return
        # No parentMessageId: a threaded iMessage reply failed with MESSAGE_FAILED (502)
        # while an unthreaded send to the same space was dispatched.
        text = stub_agent(content["text"])
        out = await photon.projects.send_message(
            SendMessageInput.model_validate({
                "path": {"id": project_id},
                "headers": {"idempotency-key": f"reply-{message['id']}"},
                "body": {
                    "spaceId": message["space"]["id"],
                    "senderId": message["receivedBy"]["id"],
                    "content": {"type": "text", "format": "plain", "text": text},
                },
            })
        )
        d = out.model_dump(mode="json")  # log id and status only: never content or handles
        print("FINDINGS reply:", json.dumps({"id": d.get("id"), "status": d.get("status")}))

    @sio.event
    async def connect():
        done = asyncio.Event()

        def on_sub(result):
            nonlocal cursor
            if result["ok"]:
                start = result.get("startSeq") or 0
                if cursor == 0 and start > 0:
                    cursor = start
                print("Listening. Text your Photon number. Ctrl+C to stop.")
            else:
                print("Subscribe failed:", result["error"]["code"])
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
            await reply(await queue.get())
    finally:
        await sio.disconnect()
        await photon.close() if hasattr(photon, "close") else None


if __name__ == "__main__":
    asyncio.run(check() if "--check" in sys.argv else run())
