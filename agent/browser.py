"""Notte browser wrapper (T009). Owner: sumanthvelagala.

STUB: signatures and types are final enough to code against; method bodies land next.
Used by: agent/loop.py (shyam-1905), agent/verify.py, agent/playbook.py, adapters/*.

What this layer does for its callers
- One small API over Notte, the same for a local browser (free, used for eval runs) and
  Notte's cloud browser (live viewer + recordings, used for the demo). Pick with `backend`.
- Credentials (policy P5): callers only ever pass `{{vault:<field>}}` placeholders as fill
  values. The real secret is substituted here, at the last moment, and never returned,
  logged or put in an Observation.
- Absorbs Notte quirks we measured on a mock store, so the loop doesn't have to:
    * element ids (B3, I1, L2) are renumbered after every page load -> observe() after
      every act(), never reuse an old id
    * elements below the fold may have no id -> observe() scrolls and re-observes
    * while a modal is open, observe() lists only the modal's elements
      (Observation.text still has the whole page)
    * selecting a dropdown option that doesn't exist hangs ~15 s -> act() checks options first
    * cloud sessions close after 3 min idle / 15 min total by default -> open() sets
      longer limits; after a long approval wait, open a fresh session (research.md R4)

Sync API: every call blocks. From async code (FastAPI handlers) run graph steps in a worker
thread, e.g. `await asyncio.to_thread(...)`.

Usage (what the loop will look like)
    b = Browser(backend="cloud")
    b.open("https://<mock-site>/login")
    obs = b.observe()                      # page text + elements with ids
    r = b.act(Action(type="click", target="B3"))
    obs = b.observe()                      # ids changed: always re-observe
    b.read_testid("renewal-state")         # -> "renewal: off" (used by verify.py)
    b.close()
"""

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Literal, Optional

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
    id: str                          # Notte id, e.g. "B3" (button), "I1" (input), "L2" (link). Valid until the next page change.
    role: str                        # "button" | "link" | "input" | "select" | "checkbox" | ...
    text: str                        # visible label / accessible name, e.g. "Yes, cancel my membership"
    href: Optional[str] = None       # links only
    options: Optional[List[str]] = None  # selects only: the option labels you may pass to act(select)
    testid: Optional[str] = None     # data-testid if the page has one (mock sites do), e.g. "offer-accept"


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


# For the LangGraph checkpointer (state is saved to Postgres while waiting for approval).
# These dataclasses round-trip through LangGraph's serializer; register them so a future
# strict mode doesn't block them, e.g. JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES).
# Never put a Browser in graph state: it's a live session, can't be saved, and expires.
CHECKPOINT_TYPES = [("agent.browser", n) for n in ("Element", "Observation", "Action", "ActResult")]


class Browser:
    """A Notte browser session. One instance = one session. Not thread-safe."""

    def __init__(
        self,
        backend: Literal["local", "cloud"] = "cloud",
        headless: bool = True,
        vault_id: Optional[str] = None,      # Notte vault holding this subscription's login
        solve_captchas: bool = False,        # Notte cloud solves captchas by default; we switch it OFF
        # (trust rule: a human answers a human check). Leave False unless the user explicitly opts in.
        idle_timeout_min: int = 10,
        max_duration_min: int = 30,
    ) -> None:
        raise NotImplementedError

    def open(self, url: str) -> Observation:
        """Start the session (if not started) and go to `url`. Returns the first observation."""
        raise NotImplementedError

    def observe(self) -> Observation:
        """Current page: text + actionable elements with fresh ids. Scrolls if needed to give
        below-the-fold elements an id. Call after every act()."""
        raise NotImplementedError

    def act(self, action: Action) -> ActResult:
        """Run one action. Never raises for page-level problems (missing element, bad option,
        timeout): returns ActResult(ok=False, error=...). Substitutes vault placeholders.
        Does NOT check policy: callers must call policy.check() first."""
        raise NotImplementedError

    def screenshot(self) -> bytes:
        """PNG of the current viewport (approval message, receipt)."""
        raise NotImplementedError

    def reload(self) -> Observation:
        """Reload the current page and return a fresh observation (verify.py)."""
        raise NotImplementedError

    def read_testid(self, testid: str) -> Optional[str]:
        """Text of the element with data-testid=`testid`, or None if absent. Reads the DOM
        directly, no model. Shortcut for observe().testids.get(testid)."""
        raise NotImplementedError

    def viewer_url(self) -> Optional[str]:
        """Live viewer link (cloud only; None for local). Valid only while the session is open.
        Also the hand-over link: the user can click in it to solve a captcha or type a code."""
        raise NotImplementedError

    def recording_url(self) -> Optional[str]:
        """Replay video link after close() (cloud only; None for local)."""
        raise NotImplementedError

    @property
    def session_id(self) -> Optional[str]:
        """Notte session id (cloud) for traces and CancelRequest.session_id."""
        raise NotImplementedError

    def close(self) -> None:
        """End the session. Safe to call twice. Always call it (cloud sessions cost money)."""
        raise NotImplementedError

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
