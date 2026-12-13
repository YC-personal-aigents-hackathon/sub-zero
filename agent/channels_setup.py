"""Mounts our channels on the production app (used by agent/runtime.py).

  - web chat: POST /web/session, POST /web/chat, GET /web/messages (channels/web.py), calling the
    chat handler in-process instead of looping back over HTTP;
  - phone sign-up: POST /web/pair (channels/pairing.py), the "Connect your phone" box.

Photon (iMessage / WhatsApp) is a separate process: `python -m channels.photon`.
"""

from __future__ import annotations

from agent import api
from channels import pairing, web


def mount_channels(app, service) -> None:
    web.chat_fn = lambda channel, user_id, text: service.chat(
        api.ChatBody(channel=channel, user_id=user_id, text=text), trusted=True,
    )
    app.include_router(web.router)
    app.include_router(pairing.router)
