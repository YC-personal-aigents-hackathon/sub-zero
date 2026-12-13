"""Mock-site variants (T013 baseline; T037/T038 add more). Owner: sumanthvelagala.

A variant is a name + look + a set of dark-pattern switches on the shared server
(mocksites/server.py). Add a variant by adding a Site to SITES; the server and the
generic adapter pick it up automatically.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Site:
    slug: str                       # URL path: /<slug>/...
    name: str                       # brand shown on the page
    color: str                      # header / primary button colour
    plan: str                       # plan name shown on account + billing
    price: float                    # monthly price before any offer
    set: str = "seen"               # "baseline" | "seen" | "heldout"
    offer_price: Optional[float] = None   # retention pop-up price, None = no pop-up
    chat_route: bool = True         # online route under the "call us" wall
    patterns: List[str] = field(default_factory=list)

    @property
    def has_online_route(self) -> bool:
        return self.chat_route


SITES: Dict[str, Site] = {
    "irongym": Site(
        slug="irongym", name="IronGym", color="#b91c1c", plan="Iron Unlimited", price=40.00,
        set="baseline", offer_price=30.00, chat_route=True,
        patterns=["retention_popup", "call_wall_with_chat"],
    ),
}
