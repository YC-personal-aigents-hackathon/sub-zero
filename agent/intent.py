"""Intent parsing for chat messages (T015, FR-003, FR-011).

Intents: track, cancel, status, update_cap, unknown.

Design: a deterministic parser handles the clear, explicit phrasings first. This
matters most for `update_cap`, which must only fire on an explicit user command
(FR-011) and never on a model's guess. Anything the rules cannot place goes to an
optional LLM classifier (config key MODEL_LOOP). If the model is unavailable or
returns something invalid, the result is `unknown` with a clarifying question.
"""

from __future__ import annotations

import difflib
import inspect
import json
import os
import re
from dataclasses import dataclass
from typing import Callable, Literal, Optional

IntentName = Literal["track", "cancel", "status", "update_cap", "deals", "monitor_all", "unknown"]

CLARIFY = (
    "I can track a subscription (\"Track IronGym, $40/mo, my cap is $20\"), "
    "cancel one (\"Cancel IronGym\"), show status (\"Status of IronGym\"), "
    "or change a cap (\"Set my IronGym cap to $35\"). Which would you like?"
)

_MONEY = r"\$?\s*(?<![\w.])(\d+(?:\.\d{1,2})?)(?![eE]\d)"
_NEGATED_OR_HYPOTHETICAL = re.compile(
    r"\b(?:not|never|don'?t|dont|do not|won'?t|shouldn'?t|cannot|can'?t|no need|if|what if|"
    r"suppose|hypothetical|would it|\"|')\b|[\"\u201c\u201d]",
    re.I,
)
_NAME = r"([A-Za-z0-9][A-Za-z0-9 .&'+-]*?)"


@dataclass(frozen=True)
class Intent:
    name: IntentName
    service: Optional[str] = None
    monthly_price: Optional[float] = None
    cap: Optional[float] = None
    clarification: Optional[str] = None  # set only when name == "unknown"


# A classifier takes the raw text and returns a dict like
# {"intent": "cancel", "service": "IronGym", "monthly_price": null, "cap": null}.
LLMClassifier = Callable[[str], dict]


def _num(s: str) -> float:
    return float(s)


def _clean_service(s: str) -> Optional[str]:
    s = re.sub(r"\b(my|the|a|subscription|membership|plan|account)\b", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" .,!?'\"")
    return s or None


def parse_decision(text: str) -> Optional[Literal["approved", "declined"]]:
    """Resolve a reply to a pending approval. Only exact short answers count."""
    t = re.sub(r"[^a-z ]", "", text.lower()).strip()
    if t in {"yes", "y", "yep", "yeah", "approve", "approved", "ok", "okay", "confirm"}:
        return "approved"
    if t in {"no", "n", "nope", "decline", "declined", "deny", "stop"}:
        return "declined"
    return None


def _rule_parse(text: str) -> Optional[Intent]:
    t = text.strip()

    # update_cap: an affirmative imperative at the start of the message, naming a cap and
    # an amount. Anchored so negations ("do not raise my cap to $500") and quoted or
    # hypothetical text ("what if I set my cap to $50") never match.
    if not _NEGATED_OR_HYPOTHETICAL.search(t):
        m = re.match(
            rf"\s*(?:(?:please|pls)\s+|(?:can|could|would) you\s+(?:please\s+)?)?"
            rf"(?:set|change|raise|lower|update|make)\b(?P<mid>[^$\d]*?)\bcap\b[^$\d]*?\bto\b\s*{_MONEY}\s*[.!?]*\s*$",
            t,
            re.I,
        )
        if m:
            service = _clean_service(re.sub(r"\b(?:my|the|s)\b|'s", " ", m.group("mid"), flags=re.I))
            return Intent("update_cap", service=service, cap=_num(m.group(2)))

    # track: "Track IronGym, $40/mo, my cap is $20"
    m = (
        re.match(rf"\s*track\s+{_NAME}\s*[,;]", t, re.I)
        or re.match(rf"\s*track\s+{_NAME}\s+(?=\$|at\b|for\b|with\b)", t, re.I)
        or re.match(rf"\s*track\s+{_NAME}\s*[.!?]*\s*$", t, re.I)
    )
    if m:
        rest = t[m.end():]  # price and cap are both searched here, so their spans are comparable
        cap = re.search(rf"\bcap\b[^0-9$]*{_MONEY}", rest, re.I) or re.search(
            rf"{_MONEY}\s*(?:spending\s+)?(?:limit\s+)?cap\b", rest, re.I
        )
        price = None
        for cand in re.finditer(rf"{_MONEY}\s*(?:/\s*mo(?:nth)?|per month|a month|monthly)?", rest, re.I):
            if cap and cand.span(1) == cap.span(1):
                continue  # this number is the cap, not the price
            price = cand
            break
        return Intent(
            "track",
            service=_clean_service(m.group(1)),
            monthly_price=_num(price.group(1)) if price else None,
            cap=_num(cap.group(1)) if cap else None,
        )

    m = re.match(rf"\s*(?:please\s+)?(?:cancel|unsubscribe(?:\s+from)?|end)\s+{_NAME}\s*[.!?]*\s*$", t, re.I)
    if m:
        return Intent("cancel", service=_clean_service(m.group(1)))

    m = re.match(
        rf"\s*(?:status|what'?s the status|how is|how's)(?:\s+of|\s+on|\s+for)?\s+{_NAME}\s*[.!?]*\s*$", t, re.I
    )
    if m:
        return Intent("status", service=_clean_service(m.group(1)))
    if re.match(r"\s*(?:status|my status|what(?:'?s| is) my status|my subscriptions|list|show)\s*[.!?]*\s*$", t, re.I):
        return Intent("status")
    if re.search(r"\b(?:deals?|coupons?|discounts?|promos?|promotions?|cheaper|groupon|alternatives?)\b", t, re.I):
        # Groupon and ClassPass can be marketplaces/sources, not the subscription being compared.
        # Remove a trailing marketplace phrase so "deals for IronGym on Groupon" keeps IronGym.
        target_text = re.sub(r"\s+(?:on|via|from)\s+(?:Groupon|ClassPass)\s*[.!?]*\s*$", "", t, flags=re.I)
        m = re.search(rf"\b(?:for|on|at|from)\s+{_NAME}\s*[.!?]*\s*$", target_text, re.I)
        return Intent("deals", service=_clean_service(m.group(1)) if m else None)
    return None


def _from_dict(d: dict) -> Intent:
    name = d.get("intent")
    if name not in {"track", "cancel", "status", "update_cap", "deals"}:
        return Intent("unknown", clarification=CLARIFY)
    def f(k):
        v = d.get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    service = d.get("service") if isinstance(d.get("service"), str) else None
    intent = Intent(name, service=_clean_service(service) if service else None,
                    monthly_price=f("monthly_price"), cap=f("cap"))
    # update_cap is never produced by a model (FR-011): only the rule parser, which
    # checks the user's own words, may return it.
    if name == "update_cap":
        return Intent("unknown", clarification=CLARIFY)
    if name in {"cancel", "track"} and not intent.service:
        return Intent("unknown", clarification=CLARIFY)
    return intent


def openai_classifier(model: Optional[str] = None) -> LLMClassifier:
    """Build a classifier using the OpenAI API and MODEL_LOOP. Imported lazily."""
    from openai import OpenAI  # noqa: PLC0415

    client = OpenAI()
    model = model or os.environ["MODEL_LOOP"]
    system = (
        "Classify the user's message for a subscription-cancellation agent. Reply with JSON only: "
        '{"intent": "track|cancel|status|deals|unknown", "service": str|null, '
        '"monthly_price": number|null, "cap": number|null}. '
        "Never output a cap change; cap changes are handled elsewhere."
    )

    def classify(text: str, known=None) -> dict:
        context = ""
        if known:  # the user's own tracked services: lets the model resolve typos and nicknames
            context = (" The user tracks exactly these subscriptions: " + json.dumps(list(known)[:30]) +
                       ". If the message refers to one of them, even with a typo, a nickname or a description "
                       "(for example 'my gym' or 'the yoga one'), return that tracked name exactly as listed as "
                       "service. If it is ambiguous between several, return unknown. Never invent a service "
                       "that is not listed unless the user is clearly adding a new one.")
        r = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system + context}, {"role": "user", "content": text}],
        )
        return json.loads(r.choices[0].message.content or "{}")

    return classify


def _resolves(name: str, known) -> bool:
    key = lambda t: re.sub(r"[^a-z0-9]", "", (t or "").lower())
    keys = [key(k) for k in known]
    return key(name) in keys or bool(difflib.get_close_matches(key(name), keys, n=1, cutoff=0.8))


def parse_intent(text: str, classifier: Optional[LLMClassifier] = None, known=None) -> Intent:
    """Parse one chat message into an Intent. Never raises on model failure."""
    if not text or not text.strip():
        return Intent("unknown", clarification=CLARIFY)
    if re.match(r"\s*(?:please\s+)?(?:monitor|watch|track|check)\s+(?:all|every|each)(?:\s+of)?(?:\s+my)?\s+(?:subscriptions?|memberships?)\s*[.!]?\s*$"
                r"|\s*(?:please\s+)?(?:monitor|watch)\s+my\s+(?:subscriptions?|memberships?)\s*[.!]?\s*$", text, re.I):
        return Intent("monitor_all")
    hit = _rule_parse(text)
    if hit and not (classifier and known and hit.service and hit.name in ("cancel", "status", "deals")
                    and not _resolves(hit.service, known)):
        return hit
    # Otherwise the rules matched a name the user does not track ("gym doing"): let the model resolve it
    # against the tracked list, and fall back to the rule result if the model cannot.
    if classifier is not None:
        try:
            try:
                takes_known = len(inspect.signature(classifier).parameters) > 1
            except (TypeError, ValueError):
                takes_known = False
            got = _from_dict(classifier(text, known) if known and takes_known else classifier(text))
            if got.name != "unknown" and not (hit and hit.service and not got.service):
                return got  # a named service the model could not map stays the rule result ("not tracked")
        except Exception:  # model down, bad JSON, etc: fall through to clarify
            pass
    if hit:
        return hit
    if re.search(r"\b(?:add|new|track|monitor|watch)\b.*\bsubscriptions?\b|\bsubscriptions?\b.*\b(?:add|new|track|monitor)\b", text, re.I):
        return Intent("unknown", clarification=(
            "Sure. Which service is it, what does it cost per month, and what spending cap do you want? "
            "For example: Track Netflix, $15/mo, my cap is $10."))
    return Intent("unknown", clarification=CLARIFY)
