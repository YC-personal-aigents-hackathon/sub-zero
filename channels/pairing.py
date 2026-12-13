"""Phone sign-up for the demo: add a person's number to the Photon shared line from code.

Photon only delivers messages for numbers (or iMessage emails) that are added to the project, and
each one uses a seat. This is the "Connect your phone" box: the web page posts the number, we
create the assignment, and the page shows which Photon number to text. Texting it once is also the
opt-in that lets the agent message that person (see channels/photon.py).

  POST /web/pair   {handle, platform?}   needs a web session (Authorization: Bearer <token>)
                   -> {platform, number, already_paired, instructions}

Safeguards (this spends a limited seat on a shared account): a valid E.164 number or email only,
one new pairing per web session, and a process-wide cap (MAX_PAIRINGS, default 10).
The Photon key needs `platforms:write` for creating; `platforms:read` is enough for "already paired".
"""

from __future__ import annotations

import os
import re
import threading
from typing import Callable, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from channels import web

HOST = "https://api.photon.codes"
API_VERSION = "2026-07-01"
E164 = re.compile(r"^\+[1-9]\d{7,14}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PLATFORMS = ("imessage", "whatsapp")

router = APIRouter(prefix="/web", tags=["pairing"])
_lock = threading.Lock()
_paired_sessions: set[str] = set()
_new_pairings = 0


def normalize_handle(raw: str) -> str:
    """Return a clean E.164 number or lowercase email, or raise ValueError."""
    s = (raw or "").strip()
    phone = re.sub(r"[\s().-]", "", s)
    if E164.match(phone):
        return phone
    if EMAIL.match(s) and len(s) <= 254:
        return s.lower()
    raise ValueError("Enter a phone number in international format (+14155550123) or an iMessage email")


# --- Photon calls (replaceable in tests) -------------------------------------------------

def _headers(extra: Optional[dict] = None) -> dict:
    return {"Authorization": f"Bearer {os.environ['PHOTON_API_KEY']}", "Photon-Version": API_VERSION, **(extra or {})}


def _base() -> str:
    return f"{HOST}/v1/projects/{os.environ['PHOTON_PROJECT_ID']}/platforms"


def _list(platform: str) -> list[dict]:
    import httpx

    r = httpx.get(f"{_base()}/{platform}/assignments", headers=_headers(), timeout=20)
    r.raise_for_status()
    return r.json().get("assignments", [])


def _create(platform: str, handle: str) -> dict:
    import hashlib
    import httpx

    key = "pair-" + hashlib.sha256(f"{platform}|{handle}".encode()).hexdigest()[:32]  # a retry never takes a 2nd seat
    r = httpx.post(f"{_base()}/{platform}/assignments", headers=_headers({"Idempotency-Key": key}),
                   json={"handle": handle}, timeout=30)
    r.raise_for_status()
    return r.json()


def pair(handle: str, platform: str = "imessage", *, list_fn: Optional[Callable] = None, create_fn: Optional[Callable] = None) -> dict:
    """Pair a handle, reusing an existing assignment if there is one. Returns {number, already_paired}."""
    list_fn, create_fn = list_fn or _list, create_fn or _create  # looked up at call time
    handle = normalize_handle(handle)
    if platform not in PLATFORMS:
        raise ValueError(f"platform must be one of {PLATFORMS}")
    for a in list_fn(platform):
        if a.get("handle") == handle and a.get("assignedPhoneNumber"):
            return {"number": a["assignedPhoneNumber"], "already_paired": True}
    global _new_pairings
    with _lock:
        if _new_pairings >= int(os.environ.get("MAX_PAIRINGS", "10")):
            raise PermissionError("pairing limit reached")
        _new_pairings += 1
    try:
        made = create_fn(platform, handle)
    except Exception:
        with _lock:
            _new_pairings -= 1  # a failed attempt did not use a seat
        raise
    return {"number": made.get("assignedPhoneNumber"), "already_paired": False}


class PairIn(BaseModel):
    handle: str
    platform: str = "imessage"


@router.post("/pair")
def web_pair(body: PairIn, authorization: Optional[str] = Header(default=None)) -> dict:
    user_id = web.user_for(authorization)
    try:
        handle = normalize_handle(body.handle)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if body.platform not in PLATFORMS:
        raise HTTPException(status_code=400, detail=f"platform must be one of {list(PLATFORMS)}")
    with _lock:
        if user_id in _paired_sessions:
            raise HTTPException(status_code=409, detail="This session already added a phone")
    try:
        result = pair(handle, body.platform)
    except PermissionError:
        raise HTTPException(status_code=429, detail="Demo phone limit reached; ask the team to add your number")
    except Exception:
        raise HTTPException(status_code=502, detail="Could not add the number; ask the team to add it in the Photon dashboard")
    with _lock:
        _paired_sessions.add(user_id)
    num = result["number"]
    return {"platform": body.platform, "number": num, "already_paired": result["already_paired"],
            "instructions": f"Text 'Hi' to {num} from {handle} to connect. Then say: Track IronGym, $40/mo, my cap is $20"}
