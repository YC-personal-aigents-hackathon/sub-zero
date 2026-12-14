"""Scheduled read-only deal checks and notification deduplication."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from agent import deals
from channels import router

log = logging.getLogger(__name__)
POLL_SECONDS = 600
MANUAL_COOLDOWN = 30

_SEARCH = (
    "Find current deals for this service. Use 'Offer - $N/mo - Source site' for each line. "
    "Only include recurring USD monthly prices. Exclude one-time discounts, trials, "
    "introductory rates, and prices that require an annual commitment."
)
_URL = re.compile(r"https?://[^\s<>\"'\[\]()]+", re.I)
_MONTHLY = re.compile(r"\$([0-9]+(?:\.[0-9]{1,2})?)\s*(?:/\s*(?:mo(?:nth)?)|per\s+month)", re.I)


def enabled():
    return os.getenv("DEALS_MONITOR", "on").strip().lower() != "off"


def _clean_link(match):
    raw = match.group()
    url = raw.rstrip(".,;!")
    try:
        parts = urlsplit(url)
        if not parts.hostname or parts.username is not None:
            return ""
        query = sorted((key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
                       if not key.casefold().startswith("utm_"))
        return urlunsplit(parts._replace(query=urlencode(query))) + raw[len(url):]
    except ValueError:
        return ""


def _offer_lines(result):
    for line in result.splitlines()[:5]:
        line = re.sub(r"^\s*(?:[-*•]|\d+\.)\s+", "", line).replace("**", "")
        fields = re.split(r"\s+[-–—]\s+", line, maxsplit=2)
        if len(fields) != 3:
            continue
        offer, price, source = (part.strip() for part in fields)
        # Compare only an explicit monthly price in the dedicated price field.
        match = _MONTHLY.fullmatch(price)
        if match and offer and source:
            amount = Decimal(match[1])
            description = _URL.sub(_clean_link, f"{offer} – ${amount:.2f}/mo – {source}")
            yield amount, " ".join(description.split())


class DealMonitor:
    def __init__(self, store, lock_for):
        self.store = store
        self.lock_for = lock_for
        self._manual_lock = Lock()
        self._last_manual = float("-inf")

    def allow_manual(self):
        claim = getattr(self.store, "claim_manual_deal_run", None)
        if claim is not None:
            return claim()
        with self._manual_lock:
            now = time.monotonic()
            if now - self._last_manual < MANUAL_COOLDOWN:
                return False
            self._last_manual = now
            return True

    def run(self, *, manual=False, subscription_id=None):
        counts = dict(checked=0, notified=0, skipped=0)
        if not enabled():
            return counts
        try:
            gap = timedelta(hours=1 if manual else max(1, int(os.getenv("DEALS_INTERVAL_HOURS", "24"))))
            limit = max(0, int(os.getenv("DEALS_MAX_PER_RUN", "5")))
            filters = {"id": subscription_id} if subscription_id else {"status": "active"}
            rows = self.store.rows("subscriptions", **filters)
            rows.sort(key=lambda row: row.get("deals_checked_at") or "")
            for row in rows:
                try:
                    if counts["checked"] >= limit or not self._claim(row, gap):
                        counts["skipped"] += 1
                        continue
                    counts["checked"] += 1
                    if self._check(row):
                        counts["notified"] += 1
                except Exception:
                    log.warning("Deal monitor subscription check failed")
        except Exception:
            log.warning("Deal monitor pass failed")
        return counts

    def _claim(self, row, gap):
        if row["status"] != "active" or row.get("deals_alerts") is not True:
            return False
        now = datetime.now(timezone.utc)
        previous = row.get("deals_checked_at")
        if previous and now - datetime.fromisoformat(previous) < gap:
            return False
        # Claim before search. The timestamp condition also protects against other workers.
        stamp = now.isoformat()
        claimed = self.store.update(
            "subscriptions", {"deals_checked_at": stamp}, id=row["id"], status="active",
            deals_alerts=True, deals_checked_at=previous,
        )
        if claimed:
            row["deals_checked_at"] = claimed[0]["deals_checked_at"]
        return bool(claimed)

    def _check(self, row):
        text = deals.find(_SEARCH, row["service"], float(row["monthly_price"]))
        if text == deals.SEARCH_UNAVAILABLE:
            log.warning("Deal monitor search unavailable")
            return False
        offers = list(_offer_lines(text))
        with self.lock_for(row["user_ref"]):
            filters = dict(id=row["id"], status="active", deals_alerts=True, deals_checked_at=row["deals_checked_at"])
            current = self.store.rows("subscriptions", **filters)
            if not current:
                return False
            current = current[0]
            price = Decimal(str(current["monthly_price"]))
            cap = Decimal(str(current["cap"]))
            cheaper = [(amount, line) for amount, line in offers if amount < price]
            normalized = sorted({line.casefold() for _, line in cheaper})
            digest = hashlib.sha256("\n".join(normalized).encode()).hexdigest()
            if digest == current.get("deals_hash"):
                return False
            # Record before sending so a restart can't resend the same alert.
            if not self.store.update("subscriptions", {"deals_hash": digest}, **filters):
                return False
            if not cheaper:
                return False
            amount, line = min(cheaper)
            service = current["service"]
            cap_note = " This offer exceeds your cap, so I can’t accept it." if amount > cap else ""
            message = (f"New deal for {service}: {line[:300]}. You pay ${price:.2f} now."
                       f'{cap_note} Reply "cancel {service}" to switch, or ignore this.')
            if not router.send(current["user_ref"], message):
                log.warning("Deal monitor delivery failed")
                return False
            return True
