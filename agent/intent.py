"""Intent parsing for chat messages (T015, FR-003, FR-011).

Intents: track, cancel, status, update_cap, unknown.

Design: a deterministic parser handles the clear, explicit phrasings first. This
matters most for `update_cap`, which must only fire on an explicit user command
(FR-011) and never on a model's guess. Anything the rules cannot place goes to an
optional LLM classifier (config key MODEL_LOOP). If the model is unavailable or
returns something invalid, the result is `unknown` with a clarifying question.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Callable, Literal, Optional

IntentName = Literal["track", "cancel", "status", "update_cap", "unknown"]

CLARIFY = (
    "I can track a subscription (\"Track IronGym, $40/mo, my cap is $20\"), "
    "cancel one (\"Cancel IronGym\"), show status (\"Status of IronGym\"), "
    "or change a cap (\"Set my IronGym cap to $35\"). Which would you like?"
)

_MONEY = r"\$?\s*(\d+(?:\.\d{1,2})?)"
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

    # update_cap: must name a cap and an amount explicitly.
    m = re.search(
        rf"\b(?:set|change|raise|lower|update|make)\b.*?\bcap\b.*?\bto\b\s*{_MONEY}", t, re.I
    )
    if m:
        pre = re.search(rf"\b(?:my\s+)?{_NAME}\s+cap\b", t[: m.start(1)], re.I)
        service = None
        if pre:
            service = _clean_service(
                re.sub(r"^(set|change|raise|lower|update|make)\b", "", pre.group(1), flags=re.I)
            )
        return Intent("update_cap", service=service, cap=_num(m.group(1)))

    # track: "Track IronGym, $40/mo, my cap is $20"
    m = re.match(rf"\s*track\s+{_NAME}\s*[,;]", t, re.I) or re.match(
        rf"\s*track\s+{_NAME}\s+(?=\$|at\b|for\b)", t, re.I
    )
    if m:
        price = re.search(rf"{_MONEY}\s*(?:/\s*mo(?:nth)?|per month|a month|monthly)?", t[m.end():], re.I)
        cap = re.search(rf"\bcap\b[^0-9$]*{_MONEY}", t, re.I)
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
    if re.match(r"\s*(?:status|my subscriptions|list|show)\s*[.!?]*\s*$", t, re.I):
        return Intent("status")
    return None


def _from_dict(d: dict) -> Intent:
    name = d.get("intent")
    if name not in {"track", "cancel", "status", "update_cap"}:
        return Intent("unknown", clarification=CLARIFY)
    def f(k):
        v = d.get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    service = d.get("service") if isinstance(d.get("service"), str) else None
    intent = Intent(name, service=_clean_service(service) if service else None,
                    monthly_price=f("monthly_price"), cap=f("cap"))
    # update_cap is never inferred by a model: it needs an explicit amount.
    if name == "update_cap" and intent.cap is None:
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
        '{"intent": "track|cancel|status|update_cap|unknown", "service": str|null, '
        '"monthly_price": number|null, "cap": number|null}. '
        "Use update_cap only if the user explicitly asks to change a spending cap to a stated amount."
    )

    def classify(text: str) -> dict:
        r = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
        )
        return json.loads(r.choices[0].message.content or "{}")

    return classify


def parse_intent(text: str, classifier: Optional[LLMClassifier] = None) -> Intent:
    """Parse one chat message into an Intent. Never raises on model failure."""
    if not text or not text.strip():
        return Intent("unknown", clarification=CLARIFY)
    hit = _rule_parse(text)
    if hit:
        return hit
    if classifier is not None:
        try:
            return _from_dict(classifier(text))
        except Exception:  # model down, bad JSON, etc: fall through to clarify
            pass
    return Intent("unknown", clarification=CLARIFY)
