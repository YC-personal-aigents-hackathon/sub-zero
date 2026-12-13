"""Outbound router (T035): one `send(user_id, text, image_ref)` for the whole agent.

The agent only knows a user's id (`subscriptions.user_ref`). Web sessions get server-made ids
that start with `web-` (channels/web.py); every other id is a Photon handle (phone or email).
Pass `channels.router.send` as the `send` service in the loop / approval dependencies.

Delivery problems never crash a cancellation: a failed send is logged (no content, P5) and
reported as False so the caller can decide; the ledger and trace remain the source of truth.
"""

from __future__ import annotations

import logging
from typing import Optional

from channels import photon, web

log = logging.getLogger("subzero.channels")
WEB_PREFIX = "web-"


def channel_for(user_id: str) -> str:
    return "web" if user_id.startswith(WEB_PREFIX) else "imessage"


def send(user_id: str, text: str, image_ref: Optional[str] = None) -> bool:
    """Deliver to the right channel. Returns True if handed off, False if it failed."""
    try:
        if channel_for(user_id) == "web":
            web.send(user_id, text, image_ref)
        else:
            photon.send(user_id, text, image_ref)
        return True
    except Exception as e:  # LookupError (never messaged us), network, Photon 5xx
        log.warning("send failed channel=%s error=%s", channel_for(user_id), type(e).__name__)
        return False
