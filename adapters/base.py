"""Site-adapter interface (T010). Owner: sumanthvelagala.

STUB: the interface is what loop.py, verify.py and policy.py code against
(contracts/site-adapter.md). One adapter per domain; real sites can be added later by
writing another subclass.

Everything here is code, not model: renewal_state() and classify() parse page facts
(data-testid markers, labels, URLs) so verification and policy never depend on an LLM.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Optional

if TYPE_CHECKING:
    from agent.browser import Browser, Element

ElementKind = Literal["offer", "accept_offer", "cancel", "confirm_cancel", "pay", "other"]


@dataclass
class RenewalState:
    off: bool                          # True only when the site says renewal is off / cancelled
    renewal_date: Optional[str]        # next renewal date if one is shown, else None
    evidence: str                      # the exact text the decision was based on (goes in the receipt)


class SiteAdapter:
    """Base class. Subclasses set the class attributes and override the methods."""

    name: str = ""                     # adapter name stored on Subscription.adapter, e.g. "irongym"
    domain: str = ""                   # registered domain for policy P4, e.g. "irongym.example"
    start_url: str = ""                # where the cancel flow begins (usually the account page)
    billing_url: str = ""              # page verify.py reloads
    has_online_route: bool = True      # False for "call us only" variants -> run ends stopped_safely

    def login(self, browser: "Browser", vault_ref: str) -> bool:
        """Sign in using vault placeholders only, e.g. fill "{{vault:email}}" / "{{vault:password}}".
        Returns True when the account page is reached."""
        raise NotImplementedError

    def renewal_state(self, browser: "Browser") -> RenewalState:
        """Read the renewal state from the billing page's data-testid markers
        ("renewal-state", "renewal-date"). No model. verify.py passes only if off and no date."""
        raise NotImplementedError

    def offer_price(self, browser: "Browser") -> Optional[float]:
        """Monthly price of a retention offer currently shown (data-testid "offer-price"), else None.
        policy.py compares it to the cap (P1)."""
        raise NotImplementedError

    def classify(self, element: "Element") -> ElementKind:
        """Optional hint for policy.py: what clicking this element would do, from its
        data-testid / label / href. Default: "other"."""
        return "other"


# Registry: adapter name -> instance. adapters/irongym.py etc. register themselves here.
REGISTRY: dict = {}


def register(adapter: SiteAdapter) -> SiteAdapter:
    REGISTRY[adapter.name] = adapter
    return adapter


def get(name: str) -> SiteAdapter:
    return REGISTRY[name]
