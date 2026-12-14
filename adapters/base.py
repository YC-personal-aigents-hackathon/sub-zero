"""Site-adapter interface (T010) and the glue agent/loop.py needs (T014). Owner: sumanthvelagala.

One adapter per site (contracts/site-adapter.md). Everything here is code, never the model:
renewal_state() and classify() read page facts (data-testid markers, labels, URLs), so
verification and policy never depend on an LLM.

Pages arrive either as the loop's text (Browser.observe() -> str) or as an Observation
(Browser.observe_page()); every parser here accepts both.

Wiring into agent/loop.py (agent/api.py's dependency_factory):
    from adapters import base, irongym          # importing a module registers its adapter
    a = base.get(subscription["adapter"])       # e.g. "irongym"
    deps = loop.Dependencies(**a.loop_parts(run_id=request["id"]), model=..., record=..., ...)
loop_parts() gives browser_factory (logged in through vault placeholders), resolve, restore,
start_url, billing_url, renewal_is_off and has_online_route. For verify.verify_cancellation pass
renewal_state=a.renewal_facts.
"""

import os
import re
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, Literal, Optional, Union
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from agent.browser import Browser, Element, Observation

ElementKind = Literal["offer", "accept_offer", "cancel", "confirm_cancel", "pay", "other"]
Page = Union[str, "Observation"]


@dataclass
class RenewalState:
    off: bool                          # True only when the site says renewal is off / cancelled
    renewal_date: Optional[str]        # next renewal date if one is shown, else None
    evidence: str                      # the exact text the decision was based on (goes in the receipt)


def _markers(page: Page) -> Dict[str, str]:
    from agent.browser import markers_from_text
    return markers_from_text(page) if isinstance(page, str) else dict(page.testids)


def _price(text: Optional[str]) -> Optional[float]:
    m = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)", text or "")
    return float(m.group(1)) if m else None


class SiteAdapter:
    """Base class. Subclasses set the class attributes; the defaults read the standard
    data-testid markers our mock sites use (renewal-state, renewal-date, offer-price, ...)."""

    name: str = ""                     # adapter name stored on Subscription.adapter, e.g. "irongym"
    domain: str = ""                   # host for policy P4, e.g. "localhost" or the tunnel host
    start_url: str = ""                # where the cancel flow begins (usually the account page)
    billing_url: str = ""              # page verify.py reloads
    login_url: str = ""
    confirm_url: str = ""              # final-confirm page (fallback for restore())
    has_online_route: bool = True      # False for "call us only" variants -> run ends stopped_safely
    route_url: str = ""                # page that lists how to cancel (phone, chat, email), if any

    def __init__(self) -> None:
        self._proposed_at: Dict[str, str] = {}   # instruction -> URL it was proposed on (for restore)

    # ------------------------------------------------------------------ contract

    def login(self, browser: "Browser", vault_ref: str = "default") -> bool:
        """Sign in with vault placeholders only ({{vault:email}} / {{vault:password}}).
        Returns True when the login page is left behind."""
        obs = browser.open(self.login_url)
        email = next((e for e in obs.elements if e.role == "input" and "mail" in e.text.lower()), None)
        pw = next((e for e in obs.elements if e.role == "input" and "password" in e.text.lower()), None)
        submit = next((e for e in obs.elements if e.role == "button" and "log in" in e.text.lower()), None)
        if not (email and pw and submit):
            return False
        from agent.browser import Action
        for a in (Action("fill", email.id, "{{vault:email}}"), Action("fill", pw.id, "{{vault:password}}"),
                  Action("click", submit.id)):
            if not browser.act_action(a).ok:
                return False
        url = browser.current_url() or ""
        return "/login" not in url

    def renewal_state(self, page: Page) -> RenewalState:
        """Pure: read the billing page's markers. Off only when renewal-state says off AND no
        renewal date is shown. No browser, no model."""
        m = _markers(page)
        state = (m.get("renewal-state") or "").strip().lower()
        date = m.get("renewal-date") or None
        off = state in ("renewal: off", "off", "cancelled") and date is None
        evidence = "; ".join(f"{k} = {v}" for k, v in m.items() if k.startswith(("renewal", "access", "plan")))
        return RenewalState(off=off, renewal_date=date, evidence=evidence or "no renewal markers on page")

    def offer_price(self, page: Page) -> Optional[float]:
        """Pure: monthly price of a retention offer on this page ("$30.00/mo" -> 30.0), else None."""
        return _price(_markers(page).get("offer-price"))

    def classify(self, element: "Element") -> ElementKind:
        """What clicking this element would do, from data-testid first, then label."""
        t, label = (element.testid or "").lower(), (element.text or "").lower()
        if t == "confirm-cancel":
            return "confirm_cancel"
        if t == "offer-accept":
            return "accept_offer"
        if t == "offer-decline":
            return "other"
        if re.search(r"\b(pay|purchase|buy|checkout)\b", label):
            return "pay"
        if re.search(r"\baccept\b", label):
            return "accept_offer"
        return "other"

    # ------------------------------------------------------------------ glue for agent/loop.py

    def renewal_facts(self, page_text: str) -> dict:
        """For verify.verify_cancellation(renewal_state=...)."""
        r = self.renewal_state(page_text)
        return {"off": r.off, "renewal_date": r.renewal_date, "evidence": r.evidence}

    def renewal_is_off(self, page_text: str) -> bool:
        """For loop.Dependencies.renewal_is_off."""
        return self.renewal_state(page_text).off

    def resolve(self, observation: str, proposal: dict, run_id: str = ""):
        """For loop.Dependencies.resolve: turn the model's instruction into a policy.Action
        using only page facts (the element's real label, href, testid and the page's
        offer-price marker). Nothing the model says about kind or price is trusted."""
        from agent import policy
        from agent.browser import elements_from_text, parse_instruction, url_from_text
        instruction = str((proposal or {}).get("instruction", ""))
        self._proposed_at[instruction] = url_from_text(observation)
        action = parse_instruction(instruction)
        if action is None:
            return policy.Action(kind="invalid", note="unparseable instruction")
        if action.type == "goto":
            return policy.Action(kind="navigate", target_url=action.value or "")
        els = elements_from_text(observation)
        if (action.target or "").startswith("label:"):
            from agent.browser import find_by_label
            hit = find_by_label(els.values(), action.target[6:])
            action.target = hit.id if hit else None
        el = els.get(action.target or "")
        if el is None:
            return policy.Action(kind=action.type, note="element id not on page")
        kind = self.classify(el)
        price_text = _markers(observation).get("offer-price") if kind in ("accept_offer", "offer", "pay") else None
        offer_id = self.offer_id(run_id, url_from_text(observation), price_text) if price_text else None
        price = _price(price_text) if price_text else None
        return policy.Action(
            kind=kind if kind != "other" else action.type,
            amount=price if price_text else 0.0,           # the page's own price (P1 checks it too)
            element_text=el.text, target_url=el.href or "", price_text=price_text, offer_id=offer_id,
        )

    def offer_id(self, run_id: str, page_url: str, price_text: str) -> str:
        """Stable UUID for one offer in one run: the same offer seen again in the fresh browser
        after approval gets the same id, so an approval bound to `offer:<id>` still matches.
        A different price or page gives a different id (stale approvals never carry over)."""
        page = urlsplit(page_url).path if page_url else ""
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"subzero:{run_id}:{self.name}:{page}:{price_text.strip()}"))

    def restore(self, browser: "Browser", start_url: str, proposal: dict) -> None:
        """For loop.Dependencies.restore: put a fresh (logged-in) browser back on the page
        where the approved instruction was proposed. The loop then compares the page with the
        pre-approval observation and stops safely if anything changed."""
        instruction = str((proposal or {}).get("instruction", ""))
        browser.open(self._proposed_at.get(instruction) or self.confirm_url or start_url)

    def browser_factory(self, run_id: str = "default", backend: Optional[str] = None, *, require_login=False, **kw):
        """A new Browser, logged in through vault placeholders (VAULT_EMAIL / VAULT_PASSWORD)."""
        from agent.browser import Browser
        from agent.vault import LoginRequired

        b = Browser(backend=backend or os.getenv("BROWSER_BACKEND", "local"), **kw)
        try:
            if require_login and not b.has_login_for(self.login_url):
                raise LoginRequired()
            if not self.login_with_run(b, run_id) and require_login:
                raise LoginRequired()
        except Exception:
            b.close()
            raise
        return b

    def login_with_run(self, browser: "Browser", run_id: str) -> bool:
        sep = "&" if "?" in self.login_url else "?"
        browser.open(f"{self.login_url}{sep}run={run_id}")     # mock sites: pick the account
        return self.login(browser)

    @staticmethod
    def phone_from(obs) -> Optional[str]:
        """Pure: the phone number a page lists, from a tel: link first, else a phone-shaped text."""
        for e in obs.elements:
            if (e.href or "").lower().startswith("tel:"):
                digits = re.sub(r"\D", "", e.href[4:])
                if 7 <= len(digits) <= 15:
                    return e.text.strip() if re.search(r"\d", e.text) else digits
        m = re.search(r"(?:\+?1[ -.]?)?\(?\b\d{3}\)?[ -.]\d{3}[ -.]\d{4}\b|\b1-\d{3}-\d{3}-\d{4}\b", obs.text or "")
        return m.group(0) if m else None

    def phone_finder(self, run_id: str, backend: Optional[str], **kw):
        """A zero-argument callable for loop.Dependencies.find_phone. Opens one logged-in
        (vault placeholder) browser on the route page, reads the number by code, closes it."""
        def find() -> Optional[str]:
            if not self.route_url:
                return None
            b = self.browser_factory(run_id, backend, **kw)
            try:
                return self.phone_from(b.open(self.route_url))
            finally:
                b.close()
        return find

    def loop_parts(self, run_id: str = "default", backend: Optional[str] = None, **browser_kw) -> dict:
        """The site-specific half of loop.Dependencies."""
        return dict(
            browser_factory=lambda: self.browser_factory(run_id, backend, **browser_kw),
            resolve=lambda observation, proposal: self.resolve(observation, proposal, run_id=run_id),
            restore=self.restore,
            start_url=self.start_url, billing_url=self.billing_url,
            renewal_is_off=self.renewal_is_off, has_online_route=self.has_online_route,
            find_phone=None if self.has_online_route else self.phone_finder(run_id, backend, **browser_kw),
        )


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


# Registry: adapter name -> instance. adapters/irongym.py etc. register themselves here.
REGISTRY: dict = {}


def register(adapter: SiteAdapter) -> SiteAdapter:
    REGISTRY[adapter.name] = adapter
    return adapter


def _key(name: str) -> str:
    """Same normalisation as agent/track.py adapter_for(): lowercase, letters and digits only."""
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def alias(name: str, adapter: SiteAdapter) -> None:
    """Also find `adapter` under another name, e.g. the brand "FlexFit Studios" -> flexfit."""
    REGISTRY.setdefault(_key(name), adapter)


def get(name: str) -> SiteAdapter:
    """Adapter by name. Accepts the slug ("zenflow") or the brand as a user types it
    ("ZenFlow Yoga" -> "zenflowyoga"). Loads the mock-gym adapters on first miss, so callers
    that only imported one adapter module (agent/runtime.py) still find every site."""
    for key in (name, _key(name)):
        if key in REGISTRY:
            return REGISTRY[key]
    import adapters.mockgyms  # noqa: F401  (registers every mock gym + brand aliases)
    for key in (name, _key(name)):
        if key in REGISTRY:
            return REGISTRY[key]
    raise KeyError(f"no site adapter for {name!r}")
