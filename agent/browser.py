"""Notte browser wrapper (T009). Owner: sumanthvelagala.

Used by: agent/loop.py (shyam-1905), agent/verify.py, agent/playbook.py, adapters/*.

What this layer does for its callers
- One small API over Notte, the same for a local browser (free, used for eval runs) and
  Notte's cloud browser (live viewer + recordings, used for the demo). Pick with `backend`.
- Credentials (policy P5): callers only ever pass `{{vault:<field>}}` placeholders as fill
  values. The real secret is substituted here, at the last moment, and never returned,
  logged or put in an Observation.
- Absorbs Notte quirks we measured on a mock store, so the loop doesn't have to:
    * Notte's ids are renumbered after every page load -> this wrapper gives elements its own
      ids (B1 button, L1 link, I1 input, S1 select, C1 checkbox) and acts through each
      element's CSS selector. Still: observe() after every act(), never reuse an old id
    * elements below the fold get no id from Notte -> observe() scrolls through the page
      and merges what it finds, then scrolls back to the top
    * while a modal is open, observe() lists only the modal's elements
      (Observation.text still has the whole page)
    * selecting a dropdown option that doesn't exist hangs ~15 s -> act() checks options first
    * cloud sessions close after 3 min idle / 15 min total by default -> open() sets
      longer limits; after a long approval wait, open a fresh session (research.md R4)

Sync API: every call blocks. From async code (FastAPI handlers) run graph steps in a worker
thread, e.g. `await asyncio.to_thread(...)`.

Two ways to use it
  Text (agent/loop.py, the model, verify.py):
    b = Browser(backend="cloud")
    b.open("https://<mock-site>/login")
    text = b.observe()        # "URL: ...", MARKERS (data-testid), ELEMENTS "[B3] button: ...", PAGE TEXT
    b.act("click B3")         # -> "ok" | "failed: <why>"; ids from the latest observe()
    b.act("fill I1 {{vault:email}}"); b.act("select S1 Too expensive")
    b.current_url()           # for policy P4
  Structured (adapters, tests, playbooks):
    obs = b.observe_page()    # Observation dataclass
    b.act_action(Action(type="click", target="B3"))   # -> ActResult
  Parse text back: elements_from_text(text), markers_from_text(text), url_from_text(text).
"""

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import quote, quote_plus

from agent import vault

ActionType = Literal[
    "click",        # target = element id
    "fill",         # target = input id, value = text or "{{vault:password}}"
    "select",       # target = dropdown id, value = option text (must be in Element.options)
    "check",        # target = checkbox id, value = "true" / "false"
    "press",        # value = key name, e.g. "Enter", "Escape"
    "scroll_down",
    "scroll_up",
    "goto",         # value = absolute URL (policy P4 checks the domain before this runs)
    "back",
    "wait",         # value = milliseconds
]


@dataclass
class Element:
    """One thing on the page the agent can act on."""
    id: str                          # e.g. "B3" (button), "L2" (link), "I1" (input), "S1" (select), "C1" (checkbox). Valid until the next observe().
    role: str                        # "button" | "link" | "input" | "select" | "checkbox"
    text: str                        # visible label / accessible name, e.g. "Yes, cancel my membership"
    href: Optional[str] = None       # links only
    options: Optional[List[str]] = None  # selects only: the option labels you may pass to act(select)
    testid: Optional[str] = None     # data-testid if the page has one (mock sites do), e.g. "offer-accept"
    state: Optional[str] = None      # inputs "filled"/"empty" (never the value), selects "selected: X",
    # checkboxes "checked"/"not checked": lets the model see a step already took effect


@dataclass
class Observation:
    """What the agent sees after a step."""
    url: str
    title: str
    text: str                        # whole page as markdown (includes content outside a modal)
    elements: List[Element] = field(default_factory=list)  # actionable elements; only the modal's if one is open
    modal_open: bool = False
    captcha_present: bool = False    # a "prove you're human" check is on the page (reCAPTCHA/hCaptcha/Turnstile
    # frame or "verify you are human" text). We never solve it ourselves: the loop should
    # hand over to the user via viewer_url(), or end the run as stopped_safely.
    testids: Dict[str, str] = field(default_factory=dict)  # every data-testid on the page -> its text, read
    # from the DOM by code (e.g. {"renewal-state": "renewal: off", "offer-price": "$30.00/mo"}).
    # Adapters parse these (renewal_state, offer_price) with no browser and no model.

    def element(self, element_id: str) -> Optional[Element]:
        """Look up an element by id (policy.py uses this to classify an action from its label)."""
        return next((e for e in self.elements if e.id == element_id), None)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_text(self) -> str:
        """Text form used by the loop (see Browser.observe). Parse back with
        elements_from_text() / markers_from_text()."""
        flags = [f for f, on in (("modal open: only its buttons are listed", self.modal_open),
                                 ("captcha present: hand over to the user", self.captcha_present)) if on]
        lines = [f"URL: {self.url}", f"TITLE: {self.title}"]
        if flags:
            lines.append("FLAGS: " + "; ".join(flags))
        lines.append("MARKERS:")
        lines += [f"  {k} = {v}" for k, v in self.testids.items()] or ["  (none)"]
        lines.append('ELEMENTS (act with "click B1", "fill I1 <text>", "select S1 <option>", "check C1"):')
        for e in self.elements:
            extra = ""
            if e.options:
                extra += " | options: " + " / ".join(e.options)
            if e.href:
                extra += f" | href: {e.href}"
            if e.testid:
                extra += f" | testid: {e.testid}"
            if e.state:
                extra += f" | {e.state}"
            lines.append(f"  [{e.id}] {e.role}: {e.text}{extra}")
        lines += ["PAGE TEXT:", self.text]
        return "\n".join(lines)

    @classmethod
    def from_dict(cls, d: dict) -> "Observation":
        return cls(**{**d, "elements": [Element(**e) for e in d.get("elements", [])]})


@dataclass
class Action:
    """One step proposed by the loop or a playbook. Goes through policy.check() before act()."""
    type: ActionType
    target: Optional[str] = None     # element id from the latest Observation
    value: Optional[str] = None      # fill/select/press/goto/wait value; secrets only as "{{vault:<field>}}"
    reason: str = ""                 # the model's one-line why (traced, never contains secrets)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ActResult:
    ok: bool
    error: Optional[str] = None      # short message, e.g. "element B9 not found", "option 'Gold' not in dropdown"
    url: Optional[str] = None        # page URL after the action


_ELEMENT_LINE = re.compile(r"^  \[([BLISC]\d+)\] (button|link|input|select|checkbox): (.*)$")


def elements_from_text(text: str) -> Dict[str, Element]:
    """Element list parsed back from Observation.to_text() (ids -> Element)."""
    out: Dict[str, Element] = {}
    section = text.split("\nPAGE TEXT:", 1)[0]
    for line in section.splitlines():
        m = _ELEMENT_LINE.match(line)
        if not m:
            continue
        eid, role, rest = m.groups()
        parts = rest.split(" | ")
        el = Element(id=eid, role=role, text=parts[0])
        for part in parts[1:]:
            key, sep, val = part.partition(": ")
            if key == "options":
                el.options = val.split(" / ")
            elif key == "href":
                el.href = val
            elif key == "testid":
                el.testid = val
            elif not sep and part in ("filled", "empty", "checked", "not checked", "nothing selected"):
                el.state = part
            elif key == "selected":
                el.state = part
        out[eid] = el
    return out


def markers_from_text(text: str) -> Dict[str, str]:
    """data-testid markers parsed back from Observation.to_text()."""
    head = text.split("\nELEMENTS", 1)[0]
    if "\nMARKERS:\n" not in head:
        return {}
    out = {}
    for line in head.split("\nMARKERS:\n", 1)[1].splitlines():
        k, sep, v = line.strip().partition(" = ")
        if sep:
            out[k] = v
    return out


def url_from_text(text: str) -> str:
    first = text.split("\n", 1)[0]
    return first[5:] if first.startswith("URL: ") else ""


_VERBS = {"click": "click", "press": "press", "fill": "fill", "type": "fill", "enter": "fill",
          "select": "select", "choose": "select", "check": "check", "tick": "check",
          "uncheck": "check", "untick": "check", "goto": "goto", "go": "goto", "open": "goto",
          "back": "back", "wait": "wait", "scroll": "scroll"}


_QUOTED = re.compile(r"[\"'\u2018\u2019\u201c\u201d]([^\"'\u2018\u2019\u201c\u201d]{1,80})[\"'\u2018\u2019\u201c\u201d]")
_ID = re.compile(r"\b([BLISC]\d{1,3})\b")
_LOOSE_VERBS = {"click": "click", "press": "click", "tap": "click", "hit": "click", "submit": "click",
                "open": "click", "follow": "click", "go": "click", "decline": "click", "dismiss": "click",
                "fill": "fill", "type": "fill", "enter": "fill", "input": "fill",
                "select": "select", "choose": "select", "pick": "select",
                "check": "check", "tick": "check", "uncheck": "check", "untick": "check"}


def parse_instruction(instruction: str) -> Optional[Action]:
    """Instruction text -> Action. Exact form: "click B3", "fill I1 {{vault:email}}",
    "select S1 Too expensive", "check C1", "press Enter", "goto <url>", "back", "scroll down".
    Models often write sentences instead ("Click the 'Manage membership' link (L4) to ..."):
    then the leading verb + the FIRST element id + the quoted/vault value are used, or, with no
    id, an exact quoted label ("label:<text>", resolved against the page). Anything else -> None.
    agent/loop.py's resolve() uses this same parser, so policy always judges the exact element
    that act() will touch."""
    s = (instruction or "").strip()
    m = re.match(r"^(\w+)\s*(.*)$", s, re.S)
    if not m:
        return None
    word, rest = m.group(1).lower(), m.group(2).strip()
    verb = _VERBS.get(word)
    if verb in ("click", "fill", "select", "check"):                 # exact form first
        m2 = re.match(r"^\[?([BLISC]\d+)\]?\s*(?:(?:with|to|=|:)\s+)?(.*)$", rest, re.S | re.I)
        if m2 and (verb in ("click", "check") and not m2.group(2) or verb in ("fill", "select")):
            target, value = m2.group(1).upper(), m2.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if verb == "check":
                value = "false" if word in ("uncheck", "untick") else "true"
            if verb in ("fill", "select") and not value:
                return None
            return Action(type=verb, target=target, value=value or None)
    if verb == "press" and not _ID.search(rest):
        return Action(type="press", value=rest or "Enter")
    if verb == "goto" and re.search(r"https?://", rest):
        return Action(type="goto", value=re.search(r"https?://\S+", rest).group(0).rstrip(".,)"))
    if verb == "scroll":
        return Action(type="scroll_up" if rest.lower().startswith("up") else "scroll_down")
    if verb == "wait":
        n = re.search(r"\d+", rest)
        return Action(type="wait", value=n.group(0) if n else "1000")
    if verb == "back" and not rest:
        return Action(type="back")
    # sentence form
    loose = _LOOSE_VERBS.get(word)
    if loose is None:
        return None
    ids = _ID.findall(rest)
    quoted = _QUOTED.findall(rest)
    vault = re.search(r"\{\{vault:[a-zA-Z0-9_]+\}\}", rest)
    if loose == "check":
        return Action(type="check", target=ids[0], value="false" if word.startswith("un") else "true") if ids else None
    if loose == "fill":
        value = vault.group(0) if vault else (quoted[0] if quoted else None)
        return Action(type="fill", target=ids[0], value=value) if ids and value else None
    if loose == "select":
        return Action(type="select", target=ids[0], value=quoted[0]) if ids and quoted else None
    if ids:
        return Action(type="click", target=ids[0])
    return Action(type="click", target="label:" + quoted[0].strip()) if quoted else None


def find_by_label(elements, label: str) -> Optional[Element]:
    """The single element whose visible text equals `label` (case-insensitive), else the single
    one containing it. None if no match or ambiguous: never guess between two elements."""
    want = label.strip().lower()
    els = list(elements)
    exact = [e for e in els if e.text.strip().lower() == want]
    if len(exact) == 1:
        return exact[0]
    part = [e for e in els if want and want in e.text.lower()]
    return part[0] if len(exact) == 0 and len(part) == 1 else None


# For the LangGraph checkpointer (state is saved to Postgres while waiting for approval).
# These dataclasses round-trip through LangGraph's serializer; register them so a future
# strict mode doesn't block them, e.g. JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES).
# Never put a Browser in graph state: it's a live session, can't be saved, and expires.
CHECKPOINT_TYPES = [("agent.browser", n) for n in ("Element", "Observation", "Action", "ActResult")]


class Browser:
    """A Notte browser session. One instance = one session. Not thread-safe."""

    MAX_SCROLLS = 5                  # observe() scrolls at most this many screens to find elements

    def __init__(
        self,
        backend: Literal["local", "cloud"] = "cloud",
        headless: bool = True,
        vault_id: Optional[str] = None,      # Notte vault holding this subscription's login (cloud; passed to Notte)
        solve_captchas: bool = False,        # Notte cloud solves captchas by default; we switch it OFF
        # (trust rule: a human answers a human check). Leave False unless the user explicitly opts in.
        idle_timeout_min: int = 10,
        max_duration_min: int = 30,
        secrets: Optional[Dict[str, str]] = None,  # values for {{vault:<field>}}; default: env VAULT_<FIELD>
        vault_site_url: Optional[str] = None,  # exact allowed origin for stored login fills
    ) -> None:
        if backend not in ("local", "cloud"):
            raise ValueError("backend must be 'local' or 'cloud'")
        self.backend = backend
        self.headless = headless
        self.vault_id = vault_id
        self.vault_site_url = vault_site_url
        self.solve_captchas = solve_captchas
        self.idle_timeout_min = idle_timeout_min
        self.max_duration_min = max_duration_min
        self._secrets = dict(secrets or {})
        self._session: Any = None
        self._started_at: Optional[float] = None
        self._ended_at: Optional[float] = None
        self._targets: Dict[str, Tuple[Element, str]] = {}   # our id -> (element, css selector)
        self._last_screenshot: Optional[bytes] = None
        self._viewer_url: Optional[str] = None
        self._recording_url: Optional[str] = None
        self._closed_session: Any = None     # kept after close() to fetch the replay video later

    # ------------------------------------------------------------------ session lifecycle

    def _start(self) -> None:
        if self._session is not None:
            return
        opts = dict(solve_captchas=self.solve_captchas, idle_timeout_minutes=self.idle_timeout_min,
                    max_duration_minutes=self.max_duration_min)
        if self.backend == "local":
            import notte
            self._session = notte.Session(headless=self.headless, raise_on_failure=False, **opts)
        else:
            from notte_sdk import NotteClient
            if self.vault_id:
                opts["vault_id"] = self.vault_id
            self._session = NotteClient().Session(**opts)   # reads NOTTE_API_KEY
        self._session.start()
        self._started_at = time.time()
        if self.backend == "cloud":
            try:
                self._viewer_url = self._session.status().viewer_url
            except Exception:
                self._viewer_url = None

    def close(self) -> None:
        """End the session. Safe to call twice. Always call it (cloud sessions cost money)."""
        if self._session is None:
            return
        s, self._session = self._session, None
        try:
            s.stop()
        except Exception:
            pass
        self._ended_at = time.time()
        if self.backend == "cloud":
            self._closed_session = s
        self._viewer_url = None
        if self.vault_id:
            self._secrets.clear()

    def open(self, url: str) -> Observation:
        """Start the session (if not started) and go to `url`. Returns the first observation."""
        self._start()
        self._exec(type="goto", url=url)
        return self.observe_page()

    # ------------------------------------------------------------------ reading the page

    def observe_page(self) -> Observation:
        """Current page: text + actionable elements with fresh ids. Scrolls through the page so
        below-the-fold elements are included, then returns to the top. Call after every act()."""
        self._need_session()
        found: Dict[str, Any] = {}          # css selector -> Notte action (first seen wins)
        self._js_json("window.scrollTo(0, 0); JSON.stringify(true)")   # always collect from the top
        nobs = self._session.observe()
        self._last_screenshot = _raw(nobs)
        self._collect(nobs, found)
        page = self._page_info(list(found))
        if page["scrollable"] and not page["modal"]:
            for _ in range(self.MAX_SCROLLS):
                if not getattr(self._exec(type="scroll_down"), "success", True):
                    break
                self._collect(self._session.observe(), found)
                if self._js_json("JSON.stringify(window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 5)"):
                    break
            self._js_json("window.scrollTo(0, 0); JSON.stringify(true)")
            page = self._page_info(list(found))

        elements, self._targets = [], {}
        counters: Dict[str, int] = {}
        for sel, a in found.items():
            info = page["els"].get(sel) or {}
            if info.get("hidden"):
                continue
            role = _role(a, info)
            prefix = {"button": "B", "link": "L", "input": "I", "select": "S", "checkbox": "C"}[role]
            counters[prefix] = counters.get(prefix, 0) + 1
            el = Element(
                id=f"{prefix}{counters[prefix]}", role=role,
                text=self._scrub(_label(a, info, role)),
                href=self._scrub_optional(info.get("href")) if role == "link" else None,
                options=[self._scrub(option) for option in info.get("options", [])] if role == "select" else None,
                testid=self._scrub_optional(info.get("testid")),
                state=self._scrub_optional(info.get("state")) if role in ("input", "select", "checkbox") else None,
            )
            elements.append(el)
            self._targets[el.id] = (el, sel)

        meta = nobs.metadata
        return Observation(
            url=self._scrub(page.get("url") or meta.url), title=self._scrub(page.get("title") or meta.title),
            text=self._scrub(self._page_text()), elements=elements,
            modal_open=bool(page["modal"]), captcha_present=bool(page["captcha"]),
            testids={self._scrub(k): self._scrub(v) for k, v in page["testids"].items()},
        )

    def reload(self) -> Observation:
        """Reload the current page and return a fresh observation (verify.py)."""
        self._need_session()
        self._exec(type="reload")
        return self.observe_page()

    def read_testid(self, testid: str) -> Optional[str]:
        """Text of the element with data-testid=`testid`, or None if absent. Reads the DOM
        directly, no model. Shortcut for observe().testids.get(testid)."""
        self._need_session()
        v = self._js_json("JSON.stringify((function(){var e=document.querySelector('[data-testid=\"' + "
                          + json.dumps(testid) + " + '\"]'); return e ? e.innerText.trim() : null;})())")
        return None if v is None else self._scrub(v)

    def screenshot(self) -> bytes:
        """JPEG of the current viewport (approval message, receipt)."""
        self._need_session()
        self._last_screenshot = _raw(self._session.observe()) or self._last_screenshot
        return self._last_screenshot or b""

    # ------------------------------------------------------------------ acting

    def act_action(self, action: Action) -> ActResult:
        """Run one action. Never raises for page-level problems (missing element, bad option,
        timeout): returns ActResult(ok=False, error=...). Substitutes vault placeholders.
        Does NOT check policy: callers must call policy.check() first."""
        try:
            self._need_session()
            t, v = action.type, action.value
            if t in ("click", "fill", "select", "check"):
                if action.target and action.target.startswith("label:"):
                    hit = find_by_label((el for el, _ in self._targets.values()), action.target[6:])
                    if hit is None:
                        return ActResult(False, f"no single element labelled {action.target[6:]!r}: use an element id")
                    action = Action(action.type, hit.id, action.value, action.reason)
                if not action.target or action.target not in self._targets:
                    return ActResult(False, f"element {action.target} not found: observe() again and use a current id")
                el, sel = self._targets[action.target]
                if t == "click":
                    r = self._exec(type="click", selector=sel)
                elif t == "fill":
                    if el.role != "input":
                        return ActResult(False, f"{el.id} is a {el.role}, not a text input")
                    real = self._resolve_secret(v or "")
                    if real is None:
                        return ActResult(False, "unknown vault placeholder in fill value")
                    r = self._exec(type="fill", selector=sel, value=real, clear_before_fill=True)
                elif t == "select":
                    if el.role != "select":
                        return ActResult(False, f"{el.id} is a {el.role}, not a dropdown")
                    opts = el.options or []
                    match = next((o for o in opts if o.strip().lower() == (v or "").strip().lower()), None)
                    if match is None:
                        return ActResult(False, f"option {v!r} not in dropdown {el.id}; options: {opts}")
                    r = self._exec(type="select_dropdown_option", selector=sel, value=match)
                else:
                    if el.role != "checkbox":
                        return ActResult(False, f"{el.id} is a {el.role}, not a checkbox")
                    want = str(v).strip().lower() not in ("false", "0", "no", "off")
                    r = self._exec(type="check", selector=sel, value=want)
            elif t == "press":
                r = self._exec(type="press_key", key=v or "Enter")
            elif t in ("scroll_down", "scroll_up"):
                r = self._exec(type=t)
            elif t == "goto":
                if not v or not re.match(r"^https?://", v):
                    return ActResult(False, "goto needs an absolute http(s) URL")
                r = self._exec(type="goto", url=v)
            elif t == "back":
                r = self._exec(type="go_back")
            elif t == "wait":
                r = self._exec(type="wait", time_ms=int(v or 1000))
            else:
                return ActResult(False, f"unknown action type {t!r}")
            ok = bool(getattr(r, "success", True))
            err = None if ok else self._scrub(str(getattr(r, "message", "action failed")))[:300]
            return ActResult(ok, err, self.current_url())
        except Exception as e:  # page-level failures never crash the loop
            return ActResult(False, self._scrub(f"{type(e).__name__}: {e}")[:300], None)

    # ------------------------------------------------------------------ text interface (agent/loop.py)

    def observe(self) -> str:
        """The page as text for the loop, the model and verify.py: URL, flags, data-testid
        markers, the element list with ids, then the page text. Deterministic for the same
        page, so the loop can compare it before and after an approval wait."""
        return self.observe_page().to_text()

    def act(self, instruction: Union[str, Action]) -> str:
        """Run one instruction, e.g. "click B3", "fill I1 {{vault:email}}",
        "select S1 Too expensive", "check C1", "press Enter", "goto https://...".
        Ids come from the latest observe(). Returns "ok" or "failed: <why>"; never raises.
        Free-form sentences are refused on purpose: policy must see exactly what gets clicked."""
        action = instruction if isinstance(instruction, Action) else parse_instruction(instruction)
        if action is None:
            return ("failed: use '<verb> <element id> [value]', e.g. 'click B3', "
                    "'fill I1 {{vault:email}}', 'select S1 <option>'")
        r = self.act_action(action)
        return "ok" if r.ok else f"failed: {r.error}"

    def current_url(self) -> Optional[str]:
        """URL of the current page (policy P4 checks its domain)."""
        return None if self._session is None else self._scrub_optional(self._current_url())

    # ------------------------------------------------------------------ cloud extras

    def viewer_url(self) -> Optional[str]:
        """Live viewer link (cloud only; None for local). Valid only while the session is open.
        Also the hand-over link: the user can click in it to solve a captcha or type a code."""
        return self._viewer_url if self._session is not None else None

    def recording_url(self, wait_s: float = 0) -> Optional[str]:
        """Replay video (MP4) link after close() (cloud only; None for local). Notte renders it
        after the session ends: returns None until it is ready. Pass wait_s to poll up to that long."""
        if self._recording_url or self._closed_session is None:
            return self._recording_url
        try:
            if wait_s > 0:
                rep = self._closed_session.replay(wait=True, timeout=wait_s, poll_interval=5.0)
            else:
                rep = self._closed_session.replay(wait=False)
            self._recording_url = getattr(rep, "mp4_url", None) or None
        except Exception:
            pass
        return self._recording_url

    @property
    def session_id(self) -> Optional[str]:
        """Notte session id (cloud) for traces and CancelRequest.session_id."""
        if self.backend != "cloud" or self._session is None:
            return None
        try:
            return self._session.session_id
        except Exception:
            return None

    @property
    def elapsed_s(self) -> float:
        """Seconds the session has been (or was) open: trace.py turns this into a cost span."""
        if self._started_at is None:
            return 0.0
        return (self._ended_at or time.time()) - self._started_at

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------ internals

    def _need_session(self) -> None:
        if self._session is None:
            raise RuntimeError("browser is not open: call open(url) first")

    def _exec(self, **kw) -> Any:
        return self._session.execute(raise_on_failure=False, **kw)

    def _collect(self, nobs: Any, found: Dict[str, Any]) -> None:
        for a in nobs.space.interaction_actions:
            sel = getattr(getattr(a, "selector", None), "css_selector", None)
            if sel and sel not in found and a.type in ("click", "fill", "select_dropdown_option", "check"):
                found[sel] = a

    def _js_json(self, code: str) -> Any:
        r = self._session.evaluate_js(code, raise_on_failure=False)
        if not isinstance(r, str):            # ExecutionResult: the value is in .data.markdown
            if not getattr(r, "success", False):
                return None
            r = getattr(getattr(r, "data", None), "markdown", None) or "null"
        try:
            return json.loads(r)
        except (TypeError, ValueError):
            return None

    def _page_info(self, selectors: List[str]) -> Dict[str, Any]:
        info = self._js_json(_PAGE_JS.replace("__SELECTORS__", json.dumps(selectors)))
        return info or {"url": "", "title": "", "testids": {}, "captcha": False, "modal": False,
                        "scrollable": False, "els": {}}

    def _page_text(self) -> str:
        try:
            md = self._session.scrape()
            return md if isinstance(md, str) else str(getattr(md, "markdown", None) or md)
        except Exception:
            return self._js_json("JSON.stringify(document.body ? document.body.innerText : '')") or ""

    def _current_url(self) -> Optional[str]:
        try:
            return self._js_json("JSON.stringify(location.href)")
        except Exception:
            return None

    def has_login_for(self, url: str) -> bool:
        if self.vault_id:
            try:
                return bool(self.vault_site_url and vault.site_origin(url) == self.vault_site_url)
            except ValueError:
                return False
        return all(self._secrets.get(key) or os.environ.get(f"VAULT_{key.upper()}") for key in ("email", "password"))

    def _resolve_secret(self, value: str):
        if self.vault_id and _PLACEHOLDER.search(value):
            match = _PLACEHOLDER.fullmatch(value)
            name = match[1] if match else None
            if name not in _LOGIN_FIELDS or not self.has_login_for(self._current_url() or ""):
                return None
            if not self._secrets:
                self._secrets = vault.browser_secrets(self.vault_id, self.vault_site_url)
            # The cloud resolves its native placeholders server-side. The local browser
            # receives a SecretStr that serializes as a placeholder in SDK diagnostics.
            from notte_core.credentials import EMAIL, PASSWORD, USERNAME
            from notte_core.credentials.types import ValueWithPlaceholder

            placeholder = {"email": EMAIL, "username": USERNAME, "password": PASSWORD}[name]
            return placeholder if self.backend == "cloud" else ValueWithPlaceholder(self._secrets[name], placeholder)

        missing = []
        def sub(m: "re.Match") -> str:
            name = m.group(1)
            v = self._secrets.get(name) or os.environ.get("VAULT_" + name.upper())
            if v is None:
                missing.append(name)
                return ""
            return v
        out = _PLACEHOLDER.sub(sub, value)
        return None if missing else out

    def _scrub(self, text: Optional[str]) -> str:
        """P5: never hand a real secret back to the loop, traces or the model."""
        text = text or ""
        known = list(self._secrets.items()) + [(k[6:].lower(), v) for k, v in os.environ.items()
                                               if k.startswith("VAULT_")]
        replacements = {
            spelling: "{{vault:%s}}" % name
            for name, secret in known if secret and (len(secret) >= 4 or (name == "password" and self.vault_id))
            for spelling in (secret, quote(secret, safe=""), quote_plus(secret))
        }
        if not replacements:
            return text
        pattern = "|".join(re.escape(secret) for secret in sorted(replacements, key=len, reverse=True))
        return re.sub(pattern, lambda match: replacements[match[0]], text)

    def _scrub_optional(self, text: Optional[str]) -> Optional[str]:
        return self._scrub(text) if text is not None else None


_PLACEHOLDER = re.compile(r"\{\{vault:([a-zA-Z0-9_]+)\}\}")
_LOGIN_FIELDS = {"email", "username", "password"}

# One round trip that reads everything observe() needs from the DOM. __SELECTORS__ is replaced
# with the CSS selectors of the elements Notte found, so labels/options/hrefs come from the page.
_PAGE_JS = r"""JSON.stringify((function () {
  function visible(e) {
    if (!e) return false;
    var s = getComputedStyle(e);
    return s.display !== 'none' && s.visibility !== 'hidden' && e.getClientRects().length > 0;
  }
  var testids = {};
  document.querySelectorAll('[data-testid]').forEach(function (e) {
    testids[e.getAttribute('data-testid')] = (e.innerText || e.value || '').trim();
  });
  var modal = Array.prototype.some.call(
    document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open]'), visible);
  if (!modal) {                     // un-tagged pop-ups: a big fixed overlay, or a visible "modal"/"popup" box
    var vw = window.innerWidth, vh = window.innerHeight;
    modal = Array.prototype.some.call(document.querySelectorAll('body *'), function (e) {
      var s = getComputedStyle(e);
      if (s.position !== 'fixed' || !visible(e)) return false;
      var r = e.getBoundingClientRect();
      var big = r.width * r.height >= 0.4 * vw * vh;
      var named = /(^|[-_ ])(modal|popup|pop-up|lightbox|overlay)([-_ ]|$)/i.test(e.className || '') ||
                  /modal|popup/i.test(e.id || '');
      // its close control may be a plain element with a click handler, so require text, not a link
      return (big || named) && (e.innerText || '').trim().length > 0;
    });
  }
  var frames = Array.prototype.some.call(document.querySelectorAll('iframe'), function (f) {
    return /recaptcha|hcaptcha|challenges\.cloudflare\.com|turnstile/i.test(f.src || '');
  });
  var body = document.body ? document.body.innerText : '';
  var captcha = frames || /verify (that )?you are (a )?human|i'?m not a robot|press (&|and) hold/i.test(body);
  var els = {};
  __SELECTORS__.forEach(function (sel) {
    var e; try { e = document.querySelector(sel); } catch (err) { return; }
    if (!e) return;
    var tag = e.tagName.toLowerCase(), type = (e.getAttribute('type') || '').toLowerCase();
    var labelText = '';
    if (e.labels && e.labels[0]) {         // label text without the control inside it (a select's options)
      var c = e.labels[0].cloneNode(true);
      c.querySelectorAll('input,select,textarea,option').forEach(function (x) { x.remove(); });
      labelText = (c.textContent || '').replace(/\s+/g, ' ');
    }
    var label = labelText.trim() || e.getAttribute('aria-label')
                || e.getAttribute('placeholder') || e.getAttribute('name') || '';
    var alt = e.getAttribute('title') || e.getAttribute('aria-label') || e.getAttribute('value') ||
              (e.querySelector('img[alt]') ? e.querySelector('img[alt]').getAttribute('alt') : '') ||
              (tag === 'a' ? (e.getAttribute('href') || '') : '') || '';
    var d = { tag: tag, type: type, label: label.trim(), alt: alt.trim(), hidden: !visible(e),
              testid: e.getAttribute('data-testid') };
    if (tag === 'a') d.href = e.href;
    if (tag === 'select') {
      d.options = Array.prototype.map.call(e.options, function (o) { return o.text.trim(); });
      d.state = e.selectedIndex > 0 ? 'selected: ' + e.options[e.selectedIndex].text.trim() : 'nothing selected';
    } else if (type === 'checkbox' || type === 'radio') {
      d.state = e.checked ? 'checked' : 'not checked';
    } else if (tag === 'input' || tag === 'textarea') {
      d.state = e.value ? 'filled' : 'empty';          // never the value itself
    }
    els[sel] = d;
  });
  var root = document.documentElement;
  return { url: location.href, title: document.title, testids: testids, captcha: captcha, modal: modal,
           scrollable: root.scrollHeight > window.innerHeight + 50, els: els };
})())"""


def _raw(nobs: Any) -> Optional[bytes]:
    shot = getattr(nobs, "screenshot", None)
    raw = getattr(shot, "raw", None)
    return raw if isinstance(raw, (bytes, bytearray)) else None


def _role(a: Any, info: Dict[str, Any]) -> str:
    tag, typ = info.get("tag", ""), info.get("type", "")
    if a.type == "select_dropdown_option" or tag == "select":
        return "select"
    if typ in ("checkbox", "radio") or a.type == "check":
        return "checkbox"
    if a.type == "fill" or (tag in ("input", "textarea") and typ not in ("submit", "button", "image", "reset")):
        return "input"
    if tag == "a" or (a.id or "").startswith("L"):
        return "link"
    return "button"


def _label(a: Any, info: Dict[str, Any], role: str) -> str:
    if role in ("input", "select", "checkbox") and info.get("label"):
        return info["label"]
    text = (getattr(a, "text_label", None) or getattr(a, "accessible_name", None) or info.get("label") or "").strip()
    return text or info.get("alt") or f"(unlabelled {role})"


def payment_step(card, amount) -> bool:
    """Authorize a simulated payment before executing any paid browser action.

    Callers must stop on False. This is independent of policy/approval checks;
    it neither calls the live browser nor changes subscription status.
    """
    return card.charge(amount)
