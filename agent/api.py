"""Shared HTTP API. Configure a dependency factory and PostgresSaver for cancellation."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import difflib
import os
import secrets
import time
import re
from pathlib import Path
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from datetime import datetime, timezone
from threading import RLock, Thread
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from agent import config, credential_access, deals, intent, ledger, loop, messages, playbook, policy, trace, track, vault
from agent.deal_monitor import DealMonitor, MANUAL_COOLDOWN, POLL_SECONDS, enabled as deal_monitor_enabled

log = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc).isoformat()


class SupabaseStore:
    """Small bridge to the current ledger.client signature; no client at import time."""
    def rows(self, table, **filters):
        query = ledger.client().table(table).select("*")
        for key, value in filters.items():
            query = query.eq(key, value)
        return query.execute().data

    def rows_in(self, table, column, values):
        values = list(values)
        return ledger.client().table(table).select("*").in_(column, values).execute().data if values else []

    def insert(self, table, row):
        return ledger.client().table(table).insert(row).execute().data[0]

    def update(self, table, values, **filters):
        query = ledger.client().table(table).update(values)
        for key, value in filters.items():
            query = query.is_(key, "null") if value is None else query.eq(key, value)
        return query.execute().data

    def claim_manual_deal_run(self):
        return ledger.client().rpc("claim_manual_deal_run", {}).execute().data is True


class Service:
    def __init__(self, store=None, dependency_factory=None, checkpointer=None, playbooks=None, credential_vault=None):
        self.store = store if store is not None else SupabaseStore()
        self.dependency_factory = dependency_factory
        self.checkpointer = checkpointer
        self.playbooks = playbooks  # agent.playbook Store (US6): None = never replay or save
        self.credential_vault = credential_vault if credential_vault is not None else vault.Vault(self.store)
        self.login_links = credential_access.LoginLinks()
        self.graphs = {}
        self._recording_sources = {}
        self.lock = RLock()
        self._user_locks = {}
        self.deal_monitor = DealMonitor(self.store, self.lock_for)
        self.shots_dir = Path(os.getenv("SCREENSHOT_DIR", ".screenshots"))
        self.shots = {}  # request id -> screenshot file name (never a URL: the table is readable by anon)
        self.shot_secret = os.getenv("SCREENSHOT_SECRET") or secrets.token_hex(32)  # per process if unset

    def save_screenshot(self, request_id, data):
        """Keep the approval screenshot under an unguessable name; only the name is remembered."""
        if not data:
            return None
        ext = "png" if data[:4] == b"\x89PNG" else "jpg"
        name = f"{uuid4().hex}.{ext}"
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        (self.shots_dir / name).write_bytes(data)
        self.shots[request_id] = name
        return name

    def _shot_sig(self, name, exp):
        return hmac.new(self.shot_secret.encode(), f"{name}|{exp}".encode(), hashlib.sha256).hexdigest()

    def shot_url(self, name):
        """Short-lived signed link, built per reply and never stored. Needs AGENT_PUBLIC_URL;
        without it there is no link (a relative URL would be useless on a phone)."""
        base = os.getenv("AGENT_PUBLIC_URL", "").rstrip("/")
        if not name or not base:
            return None
        exp = int(time.time()) + int(os.getenv("SCREENSHOT_TTL", "900"))
        return f"{base}/screenshots/{name}?exp={exp}&sig={self._shot_sig(name, exp)}"

    def shot_ok(self, name, exp, sig):
        try:
            return int(exp) >= time.time() and hmac.compare_digest(str(sig), self._shot_sig(name, int(exp)))
        except (TypeError, ValueError):
            return False

    def lock_for(self, user_ref):
        """One lock per user: a slow browser run for one user no longer blocks everyone else."""
        with self.lock:
            return self._user_locks.setdefault(user_ref, RLock())

    def one(self, table, **filters):
        rows = self.store.rows(table, **filters)
        if not rows:
            raise HTTPException(404, "Unknown id or subscription")
        return rows[0]

    @staticmethod
    def subscription_view(subscription):
        status = vault.status(subscription)
        return {k: subscription[k] for k in ("id", "service", "monthly_price", "cap", "status")} | {
            "site_url": status["site_url"],
            "login_username": status["login_username"],
            "has_credentials": status["has_credentials"],
            "credentials_updated_at": status["updated_at"],
        }

    def login_access(self, subscription, token="", trusted_user=None):
        return (
            trusted_user is not None and subscription["user_ref"] == trusted_user
            or credential_access.matches(token, self.login_links.token(subscription))
        )

    def require_login_access(self, subscription, token="", trusted_user=None):
        if not self.login_access(subscription, token, trusted_user):
            raise HTTPException(403, "Open your secure subscription link to manage this login.")

    def save_credentials(self, subscription_id, body, token):
        owner = self.one("subscriptions", id=subscription_id)["user_ref"]
        with self.lock_for(owner):
            subscription = self.one("subscriptions", id=subscription_id)
            self.require_login_access(subscription, token)
            site_url = body.site_url or subscription.get("site_url")
            try:
                if not site_url:
                    mock_url = os.getenv("MOCKSITE_URL", "http://localhost:8001")
                    site_url = mock_url if urlsplit(mock_url).hostname == subscription["site_domain"] else (
                        f"https://{subscription['site_domain']}"
                    )
                site_url = vault.site_origin(site_url)
            except ValueError:
                raise HTTPException(400, "Enter a valid HTTPS website URL.") from None
            password = body.password.get_secret_value()
            if password == body.username or (len(password) >= 4 and (password in body.username or password in site_url)):
                raise HTTPException(400, "Enter the password only in the password field.")
            try:
                self.credential_vault.save(subscription, site_url, body.username, password)
            except vault.VaultError as exc:
                raise HTTPException(502, str(exc)) from None
            saved = self.subscription_view(self.one("subscriptions", id=subscription_id))
            return {k: saved[k] for k in ("has_credentials", "login_username", "credentials_updated_at")}

    def clear_credentials(self, subscription_id, token):
        owner = self.one("subscriptions", id=subscription_id)["user_ref"]
        with self.lock_for(owner):
            subscription = self.one("subscriptions", id=subscription_id)
            self.require_login_access(subscription, token)
            try:
                self.credential_vault.clear(subscription)
            except vault.VaultError as exc:
                raise HTTPException(502, str(exc)) from None

    def subscriptions(self, user_id=None):
        rows = self.store.rows("subscriptions", **({"user_ref": user_id} if user_id else {}))
        result = []
        if hasattr(self.store, "rows_in"):  # three queries in total, not one per subscription and run
            requests = self.store.rows_in("cancel_requests", "subscription_id", [s["id"] for s in rows])
            logs = self.store.rows_in("action_log", "request_id", [r["id"] for r in requests])
            by_request = {}
            for row in logs:
                by_request.setdefault(row["request_id"], []).append(row)
            request_ids = {}
            for r in requests:
                request_ids.setdefault(r["subscription_id"], []).append(r["id"])
        for s in rows:
            history = []
            if hasattr(self.store, "rows_in"):
                for rid in request_ids.get(s["id"], []):
                    history.extend(by_request.get(rid, []))
            else:
                for request in self.store.rows("cancel_requests", subscription_id=s["id"]):
                    history.extend(self.store.rows("action_log", request_id=request["id"]))
            # /ledger is intentionally public for the demo dashboard. Keep credential metadata
            # behind the signed /subscriptions/{id} endpoint, even when user_id is omitted.
            result.append({k: s[k] for k in ("id", "service", "monthly_price", "cap", "status")}
                          | {"history": history})
        return result

    @staticmethod
    def status_reply(rows, requested_service=None):
        """Format only user-facing subscription facts; never dump ledger fields/history."""
        if not rows:
            if requested_service:
                return f"I don't have a tracked subscription named {requested_service}."
            return "You aren't tracking any subscriptions yet. Say what you'd like to track and your spending cap."
        labels = {
            "active": "active",
            "cancel-pending": "waiting for approval",
            "cancelled": "cancelled; renewal verified off",
        }
        lines = ["Your tracked subscriptions:"]
        for row in rows:
            price = f"${float(row['monthly_price']):.2f}/month"
            cap = f"${float(row['cap']):.2f}"
            status = labels.get(row["status"], "status unavailable")
            lines.append(f"- {row['service']}: {price}; cap {cap}; {status}.")
        return "\n".join(lines)

    def request_view(self, request_id):
        request = self.one("cancel_requests", id=request_id)
        receipts = self.store.rows("receipts", request_id=request_id)
        return {"state": request["state"], "outcome": request.get("outcome"),
                "receipt": receipts[0] if receipts else None,
                "trace_url": request.get("trace_url"), "recording_url": request.get("recording_url")}

    def pending(self, request_id):
        rows = self.store.rows("approvals", request_id=request_id, status="pending")
        return rows[0] if rows else None

    def graph(self, request, subscription):
        request_id = request["id"]
        if request_id in self.graphs:
            return self.graphs[request_id]
        if self.dependency_factory is None or self.checkpointer is None:
            raise HTTPException(503, "Cancellation runtime is not configured")
        deps = self.dependency_factory(subscription, request)

        def browser_factory():
            browser = deps.browser_factory()
            self._recording_sources[request_id] = getattr(browser, "recording_url", None)
            return browser

        def event(rid, kind, payload):
            self.store.insert("events", {"request_id": rid, "type": kind, "payload": payload})

        def update(rid, values):
            changes = {k: v for k, v in values.items() if k in {"state", "outcome"}}
            if values.get("state") == "done":
                changes["ended_at"] = now()
                status = "cancelled" if values["outcome"] == "pass" else ("active" if subscription["status"] == "cancel-pending" else subscription["status"])
                self.store.update("subscriptions", {"status": status}, id=subscription["id"])
            self.store.update("cancel_requests", changes, id=rid)
            if values.get("receipt"):
                self.store.insert("receipts", values["receipt"] | {"service": subscription["service"], "completed_at": now(),
                    "offers_declined": self.store.rows("offers", request_id=rid, decision="declined"),
                    "approval_timestamps": [{"at": a.get("decided_at"), "channel": a.get("channel")} for a in self.store.rows("approvals", request_id=rid)]})

        def prepare(rid, summary, action):
            scope = "final_cancel"
            if action.kind != "confirm_cancel":
                offer_id = str(uuid4())
                self.store.insert("offers", {"id": offer_id, "request_id": rid, "label": summary, "price": action.amount, "over_cap": False, "decision": "declined"})
                scope = f"offer:{offer_id}"
            if not self.pending(rid):
                self.store.insert("approvals", {"id": str(uuid4()), "request_id": rid, "scope": scope,
                    "summary": self.approval_text(subscription, action), "status": "pending", "channel": request["channel"],
                    "screenshot_ref": self.shots.get(rid)})
            self.store.update("subscriptions", {"status": "cancel-pending"}, id=subscription["id"])

        def approved_rows(rid):
            rows = self.store.rows("approvals", request_id=rid, status="approved")
            offers = {o["id"]: o for o in self.store.rows("offers", request_id=rid)}
            return [r | ({"amount": offers[r["scope"][6:]]["price"]} if r["scope"].startswith("offer:") and r["scope"][6:] in offers else {})
                    for r in rows]

        graph_deps = replace(deps, browser_factory=browser_factory, approved_rows=approved_rows,
                             record=lambda rid, row: self.store.insert("action_log", row),
                             event=event, update=update, prepare_approval=prepare,
                             save_screenshot=self.save_screenshot)
        if graph_deps.playbook is None:
            graph_deps = replace(graph_deps, playbook=self.load_playbook(subscription))
        graph = loop.build(self.checkpointer, dependencies=graph_deps)
        self.graphs[request_id] = graph
        return graph

    def load_playbook(self, subscription):
        """The site's verified playbook (US6), or None. A failure here never blocks a cancel."""
        adapter = subscription.get("adapter")
        if self.playbooks is None or not adapter:
            return None
        try:
            return self.playbooks.load(adapter)
        except Exception:
            log.exception("playbook load failed for %s", adapter)
            return None

    def save_playbook(self, request_id, subscription, graph, cfg, result):
        """After a verified pass, save the run's steps for the next cancel on this site (US6).
        Credentials stay {{vault:...}} placeholders; from_run refuses a run containing a secret."""
        adapter = subscription.get("adapter")
        if self.playbooks is None or not adapter or result.get("outcome") != "pass":
            return
        try:
            rows = self.store.rows("action_log", request_id=request_id)
            pb = playbook.from_run(adapter, request_id, "pass", rows, playbook.observations_from_history(graph, cfg))
            if pb:
                self.playbooks.save(pb)
        except Exception:
            log.exception("playbook save failed for %s", adapter)

    @staticmethod
    def approval_text(subscription, action):
        """Plain-language approval request. Never echoes the model's browser instruction."""
        if action.kind == "confirm_cancel":
            return messages.final_cancel_message(subscription["service"])
        price = policy.effective_price(action)
        if price is None:
            return f"{subscription['service']} is asking for a payment or plan change. Accept? Reply YES."
        return messages.offer_approval_message(subscription["service"], price, subscription["cap"])

    def over_cap_reply(self, request_id):
        """Contract text for an offer refused by the hard cap (P1), or None."""
        offer_kinds = {"offer", "accept", "accept_offer", "upgrade"}
        blocks = [r for r in self.store.rows("action_log", request_id=request_id)
                  if (r.get("policy_result") == "block" and r.get("rule_id") == "P1"
                      and r.get("reason") == "Amount exceeds the hard spending cap"
                      and (r.get("action") or {}).get("kind") in offer_kinds
                      and (r.get("action") or {}).get("amount"))]
        if not blocks:
            return None
        request = self.one("cancel_requests", id=request_id)
        subscription = self.one("subscriptions", id=request["subscription_id"])
        return messages.over_cap_message(subscription["service"], blocks[-1]["action"]["amount"], subscription["cap"])

    def final_reply(self, request_id, result, reply, *, token="", trusted_user=None):
        """Plain-language wording for a finished run; leaves in-progress replies alone."""
        if result.get("state") != "done" and not result.get("outcome"):
            return reply
        request = self.one("cancel_requests", id=request_id)
        subscription = self.one("subscriptions", id=request["subscription_id"]) if request else None
        if subscription and reply == "Login required.":
            return self.login_reply(subscription, token, trusted_user)
        service = (subscription or {}).get("service") or "your subscription"
        return messages.final_message(service, result.get("outcome"), reply)

    @staticmethod
    def chat_reply(reply):
        return {"reply": reply, "request_id": None, "pending_approval": None}

    def login_reply(self, subscription, token="", trusted_user=None):
        link = self.login_links.url(subscription, grant=self.login_access(subscription, token, trusted_user))
        return f"Add your login securely so I can sign in for you: {link}"

    def _save_recording(self, request_id, recording_url):
        try:
            if url := recording_url(wait_s=15):
                self.store.update("cancel_requests", {"recording_url": url}, id=request_id, state="done")
        except Exception:
            # Provider and database exceptions can contain signed URLs.
            log.warning("Could not save the recording for request %s", request_id)

    def response(self, request_id, result, *, token="", trusted_user=None):
        # The graph has closed the latest session by the time it returns a terminal result.
        if result.get("state") == "done":
            recording_url = self._recording_sources.pop(request_id, None)
            if callable(recording_url):
                try:
                    Thread(target=self._save_recording, args=(request_id, recording_url), daemon=True).start()
                except RuntimeError:
                    log.warning("Could not start recording lookup for request %s", request_id)
        pending = self.pending(request_id)
        if pending:
            pending = {**pending, "screenshot_ref": self.shot_url(pending.get("screenshot_ref"))}
        reply = pending["summary"] if pending else result.get("reply", "Cancellation is running.")
        if not pending:
            over = None if result.get("outcome") == "pass" else self.over_cap_reply(request_id)
            reply = over or self.final_reply(request_id, result, reply, token=token, trusted_user=trusted_user)
        return {"reply": reply, "request_id": request_id, "pending_approval": pending}

    def approve(self, approval_id, decision, channel, *, token="", trusted_user=None):
        a = self.one("approvals", id=approval_id)
        owner = self.one("subscriptions", id=self.one("cancel_requests", id=a["request_id"])["subscription_id"]).get("user_ref")
        with self.lock_for(owner):
            a = self.one("approvals", id=approval_id)
            if a["status"] != "pending":
                raise HTTPException(409, "Approval already decided")
            request = self.one("cancel_requests", id=a["request_id"])
            subscription = self.one("subscriptions", id=request["subscription_id"])
            if subscription.get("vault_id"):
                self.require_login_access(subscription, token, trusted_user)
            graph = self.graph(request, subscription)
            cfg = {"configurable": {"thread_id": request["id"]}, "recursion_limit": 300}
            # Refresh cap from storage: approval can never override a lowered cap.
            snapshot = graph.get_state(cfg)
            if not snapshot.next:
                raise HTTPException(409, "Request is not awaiting approval")
            previous_login = snapshot.values.get("login_version")
            if previous_login:
                self.require_login_access(subscription, token, trusted_user)
            login_changed = previous_login != subscription.get("credentials_updated_at")
            if login_changed:
                # The approval is for the account observed before the wait.
                decision = "declined"
            graph.update_state(cfg, {"context": {"cap": subscription["cap"], "site_domain": subscription["site_domain"]}})
            changed = self.store.update("approvals", {"status": decision, "channel": channel, "decided_at": now()}, id=approval_id, status="pending")
            if not changed:
                raise HTTPException(409, "Approval already decided")
            with trace.resume_request(request["id"], snapshot.values.get("traceparent")):
                result = graph.invoke(Command(resume=decision == "approved"), cfg)
                self.save_playbook(request["id"], subscription, graph, cfg, result)
                response = self.response(request["id"], result, token=token, trusted_user=trusted_user)
                if login_changed:
                    response["reply"] = "The login changed while I waited. I stopped this run. Start a new cancellation when you're ready."
                return response

    def chat(self, body, *, token="", trusted=False):
        trusted_user = body.user_id if trusted else None
        if credential_access.has_password_label(body.text):
            rows = self.store.rows("subscriptions", user_ref=body.user_id)
            subscription = next((s for s in rows if self.login_access(s, token, trusted_user)), None)
            if subscription is None and len(rows) == 1:
                subscription = rows[0]
            link = self.login_links.url(subscription, grant=bool(
                subscription and self.login_access(subscription, token, trusted_user)
            ))
            return self.chat_reply(f"Please don't send passwords in chat. Add your login securely here: {link}")
        with self.lock_for(body.user_id):
            command = body.text.casefold().rstrip(".!?")
            if command in {"stop deal alerts", "start deal alerts"}:
                alerting = command.startswith("start")
                changed = self.store.update("subscriptions", {"deals_alerts": alerting}, user_ref=body.user_id)
                if not changed:
                    return self.chat_reply("Track a subscription first to change your deal alerts.")
                return self.chat_reply(f"Deal alerts are {'on' if alerting else 'off'}.")
            decision = intent.parse_decision(body.text)
            if decision:
                pending = []
                for s in self.store.rows("subscriptions", user_ref=body.user_id):
                    for r in self.store.rows("cancel_requests", subscription_id=s["id"]):
                        if a := self.pending(r["id"]):
                            pending.append(a)
                if len(pending) > 1:
                    raise HTTPException(409, "Choose a specific approval in the dashboard")
                if pending:
                    return self.approve(pending[0]["id"], decision, body.channel, token=token, trusted_user=trusted_user)
            parsed = _answer_pending_track(self, body.user_id, body.text) or intent.parse_intent(
                body.text, _model_classifier(), [r["service"] for r in self.store.rows("subscriptions", user_ref=body.user_id)])
            if parsed.name == "unknown":
                # A bare tracked service name ("core circuit") means "show me that one".
                rows_ = self.store.rows("subscriptions", user_ref=body.user_id)
                one_ = _match_service(rows_, body.text.strip(" .!?")) if 0 < len(body.text.split()) <= 4 else []
                if one_:
                    parsed = intent.Intent("status", service=one_[0]["service"])
            reply = parsed.clarification or "Please name a tracked subscription."
            if parsed.name == "track":
                if parsed.service and (parsed.monthly_price is None or parsed.cap is None):
                    # Already tracked? Answer from the database instead of asking for details we already hold.
                    existing = _match_service(self.store.rows("subscriptions", user_ref=body.user_id), parsed.service)
                    if existing:
                        row = existing[0]
                        parsed = replace(parsed, service=row["service"], monthly_price=float(row["monthly_price"]),
                                         cap=float(row["cap"]))
                _remember_pending_track(self, body.user_id, parsed)
                reply = track.track_subscription(
                    self.store, body.user_id, parsed,
                    login_link=lambda s, created: self.login_links.url(
                        s, grant=created or self.login_access(s, token, trusted_user),
                    ),
                )
            elif parsed.name == "monitor_all":
                rows = self.subscriptions(body.user_id)
                active = [r for r in rows if r["status"] == "active"]
                reply = (f"I'm already watching all {len(active)} of your active subscriptions. About once a day I look for "
                         "cheaper deals and message you here if I find one. Your caps stay hard limits.\n" +
                         self.status_reply(rows, None)) if rows else (
                         "You don't track any subscriptions yet. Say: Track Netflix, $15/mo, my cap is $10.")
            elif parsed.name == "status":
                rows = self.subscriptions(body.user_id)
                if parsed.service:
                    rows = _match_service(rows, parsed.service)
                reply = self.status_reply(rows, parsed.service)
            elif parsed.name == "deals":
                subscriptions = self.store.rows("subscriptions", user_ref=body.user_id)
                matches = _match_service(subscriptions, parsed.service) if parsed.service else []
                one = matches[0] if len(matches) == 1 else None
                service = parsed.service
                if not service and len(subscriptions) == 1:
                    one = subscriptions[0]
                    service = one["service"]
                reply = deals.find(body.text, service, one and one["monthly_price"], one and one["cap"])
            elif parsed.name in {"cancel", "update_cap"}:
                candidates = self.store.rows("subscriptions", user_ref=body.user_id)
                candidates = _match_service(candidates, parsed.service) if parsed.service else candidates
                if not candidates:
                    raise HTTPException(404, "Unknown subscription")
                if len(candidates) != 1:
                    raise HTTPException(400, "Name one subscription")
                s = candidates[0]
                if s.get("vault_id") and not self.login_access(s, token, trusted_user):
                    return self.chat_reply(self.login_reply(s))
                if parsed.name == "update_cap" and not (0 <= parsed.cap <= track.MAX_AMOUNT):
                    reply = "That cap doesn't look right. Please give an amount between $0 and $100,000."
                elif parsed.name == "update_cap":
                    self.store.update("subscriptions", {"cap": parsed.cap}, id=s["id"])
                    # DB trigger synchronizes the virtual card limit.
                    self.store.insert("events", {"type": "step", "payload": {"action": "update_cap", "subscription_id": s["id"], "cap": parsed.cap}})
                    reply = f"Set {s['service']} cap to ${parsed.cap:.2f}."
                else:
                    active = [r for r in self.store.rows("cancel_requests", subscription_id=s["id"]) if r["state"] != "done"]
                    if active:
                        return self.response(active[0]["id"], {})
                    request = {"id": str(uuid4()), "subscription_id": s["id"], "channel": body.channel, "state": "running"}
                    graph = self.graph(request, s)
                    with trace.request(request["id"]) as trace_id:
                        request["trace_url"] = trace.trace_url(trace_id)
                        self.store.insert("cancel_requests", request)
                        cfg = {"configurable": {"thread_id": request["id"]}, "recursion_limit": 300}
                        result = graph.invoke(
                            {"request_id": request["id"], "traceparent": trace.traceparent(),
                             "goal": f"Cancel {s['service']} and verify renewal off",
                             "context": {"cap": s["cap"], "site_domain": s["site_domain"]},
                             "login_version": s.get("credentials_updated_at")},
                            cfg,
                        )
                        self.save_playbook(request["id"], s, graph, cfg, result)
                        return self.response(request["id"], result, token=token, trusted_user=trusted_user)
            return self.chat_reply(reply)


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    channel: Literal["imessage", "web"]
    user_id: str = Field(min_length=1)
    text: str = Field(min_length=1, repr=False, exclude=True)


class CredentialsBody(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    site_url: str | None = Field(default=None, min_length=1, max_length=2048, repr=False)
    username: str = Field(min_length=1, max_length=254, repr=False)
    password: SecretStr = Field(min_length=1, max_length=1024, repr=False, exclude=True)

    @field_validator("site_url", "username", mode="before")
    @classmethod
    def strip_login_metadata(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def nonblank_password(cls, value):
        if not value.get_secret_value().strip():
            raise ValueError("Password is required.")
        return value


class ApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str = Field(min_length=1)
    decision: Literal["approved", "declined"]
    channel: Literal["imessage", "web"]


class DealMonitorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subscription_id: UUID | None = None


_NUMBERS = re.compile(r"^\s*(?:it(?:'s| is| costs)?\s*)?\$?\s*(\d+(?:\.\d+)?)\s*(?:/\s*mo(?:nth)?|per month|a month|monthly)?"
                      r"(?:[\s,/]*(?:and\s+)?(?:(?:with a )?cap(?:\s*(?:is|of))?)?\s*\$?\s*(\d+(?:\.\d+)?))?\s*(?:/\s*mo(?:nth)?|per month|a month|monthly)?\s*[.!]?\s*$", re.I)


def _remember_pending_track(service_obj, user_id, parsed):
    """After asking for a missing price or cap, remember what we were tracking so a bare number answers it."""
    pending = service_obj.__dict__.setdefault("_pending_track", {})
    if parsed.service and (parsed.monthly_price is None or parsed.cap is None):
        pending[user_id] = (parsed.service, parsed.monthly_price, parsed.cap)
    else:
        pending.pop(user_id, None)


def _answer_pending_track(service_obj, user_id, text):
    """A reply like "50" or "50, cap 20" to "What does X cost...?" completes the pending track."""
    pending = service_obj.__dict__.get("_pending_track", {})
    if user_id not in pending:
        return None
    m = _NUMBERS.match(text or "")
    if not m:
        pending.pop(user_id, None)  # the user moved on to something else
        return None
    service, price, cap = pending[user_id]
    first = float(m.group(1)); second = float(m.group(2)) if m.group(2) else None
    if price is None and cap is None:
        price, cap = first, second
    elif price is None:
        price = first
    else:
        cap = first
    return intent.Intent("track", service=service, monthly_price=price, cap=cap)


def _match_service(rows, name):
    """Rows whose service matches the typed name: exact (ignoring case, spaces, punctuation), else the single
    closest one when the typo is small ("puslsebox" -> PulseBox). Unknown names still match nothing."""
    key = lambda t: re.sub(r"[^a-z0-9]", "", (t or "").lower())
    want = key(name)
    exact = [r for r in rows if key(r["service"]) == want]
    if exact or not want:
        return exact
    close = difflib.get_close_matches(want, [key(r["service"]) for r in rows], n=1, cutoff=0.8)
    return [r for r in rows if close and key(r["service"]) == close[0]][:1]


_classifier = None


def _model_classifier():
    """One shared model classifier for messages the rules do not match (None if it cannot be built)."""
    global _classifier
    if _classifier is None:
        try:
            _classifier = intent.openai_classifier()
        except Exception:
            _classifier = False
    return _classifier or None


def create_app(service=None):
    async def monitor_deals(monitor):
        while True:
            await asyncio.sleep(POLL_SECONDS)
            try:
                await asyncio.to_thread(monitor.run)
            except Exception:
                log.warning("Deal monitor background check failed")

    @asynccontextmanager
    async def lifespan(app):
        if os.getenv("TRACEROOT_ENABLED", "true").lower() != "false":
            trace.init()
        task = None
        if deal_monitor_enabled():
            task = asyncio.create_task(monitor_deals(app.state.service.deal_monitor))
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="subzero-agent", lifespan=lifespan)
    app.state.service = service if service is not None else Service()
    origin = os.getenv("DASHBOARD_ORIGIN") or app.state.service.login_links.url()
    app.add_middleware(CORSMiddleware, allow_origins=[origin],
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "Authorization"])

    @app.exception_handler(RequestValidationError)
    async def bad_input(request, exc):
        return JSONResponse(status_code=400, content={"detail": "Invalid request body"})

    @app.exception_handler(Exception)
    async def failed(request, exc):
        return JSONResponse(status_code=500, content={"detail": "Request failed safely"})

    @app.get("/health")
    def health():
        return {"ok": True, "missing_env": config.missing()}

    @app.post("/monitor/deals/run")
    async def run_deal_monitor(body: DealMonitorBody | None = None):
        monitor = app.state.service.deal_monitor
        if not deal_monitor_enabled():
            return {"checked": 0, "notified": 0, "skipped": 0}
        try:
            allowed = await asyncio.to_thread(monitor.allow_manual)
        except Exception:
            log.warning("Deal monitor rate limit unavailable")
            raise HTTPException(503, "Deal monitor is temporarily unavailable.") from None
        if not allowed:
            raise HTTPException(429, "Deal monitor can run manually once every 30 seconds.",
                                headers={"Retry-After": str(MANUAL_COOLDOWN)})
        subscription_id = str(body.subscription_id) if body and body.subscription_id else None
        return await asyncio.to_thread(monitor.run, manual=True, subscription_id=subscription_id)

    @app.post("/chat")
    def chat(body: ChatBody, response: Response, authorization: str = Header(default=""),
             x_photon_proof: str = Header(default="")):
        response.headers["Cache-Control"] = "no-store"
        trusted = body.channel == "imessage" and credential_access.matches(
            x_photon_proof, credential_access.photon_proof(body.user_id),
        )
        return app.state.service.chat(body, token=credential_access.bearer(authorization), trusted=trusted)

    @app.post("/approve")
    def approve(body: ApprovalBody, authorization: str = Header(default="")):
        return app.state.service.approve(
            body.approval_id, body.decision, body.channel, token=credential_access.bearer(authorization),
        )

    @app.get("/screenshots/{name}")
    def screenshot(name: str, exp: str = "", sig: str = ""):
        if not re.fullmatch(r"[0-9a-f]{32}\.(?:png|jpg)", name) or not app.state.service.shot_ok(name, exp, sig):
            raise HTTPException(404, "Not found")
        path = app.state.service.shots_dir / name
        if not path.is_file():
            raise HTTPException(404, "Not found")
        return FileResponse(path, media_type="image/png" if name.endswith("png") else "image/jpeg")

    @app.get("/ledger")
    def get_ledger(response: Response, user_id: str | None = None):
        # Optional filter: the dashboard passes its per-browser user id; no parameter = every row.
        response.headers["Cache-Control"] = "no-store"
        return app.state.service.subscriptions(user_id or None)

    @app.get("/subscriptions/{subscription_id}")
    def get_subscription(subscription_id: str, response: Response, authorization: str = Header(default="")):
        service = app.state.service
        subscription = service.one("subscriptions", id=subscription_id)
        service.require_login_access(subscription, credential_access.bearer(authorization))
        response.headers["Cache-Control"] = "no-store"
        return service.subscription_view(subscription)

    @app.put("/subscriptions/{subscription_id}/credentials")
    def put_credentials(subscription_id: str, body: CredentialsBody, response: Response,
                        authorization: str = Header(default="")):
        response.headers["Cache-Control"] = "no-store"
        return app.state.service.save_credentials(subscription_id, body, credential_access.bearer(authorization))

    @app.delete("/subscriptions/{subscription_id}/credentials", status_code=204)
    def delete_credentials(subscription_id: str, authorization: str = Header(default="")):
        app.state.service.clear_credentials(subscription_id, credential_access.bearer(authorization))

    @app.get("/requests/{request_id}")
    def get_request(request_id: str):
        return app.state.service.request_view(request_id)

    return app


app = create_app()
