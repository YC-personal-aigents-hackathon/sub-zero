"""Mock-site variants (T013 baseline, T037 seen, T038 held-out). Owner: sumanthvelagala.

A variant is a name + look + a set of dark-pattern switches on the shared server
(mocksites/server.py). Its cancel flow is the list of steps from Site.steps(); every step is
a page in the server. Add a variant by adding a Site to SITES: the server, the generic
adapter (adapters/mockgyms.py) and the eval (eval/run_eval.py) pick it up automatically.

Every site shows the same billing markers (data-testid renewal-state / renewal-date), so
verification is identical everywhere; only the route to "renewal: off" differs.

Held-out variants use patterns that no seen variant has. Do not show them to the reviewer
(T041) and do not write lessons from them.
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
    route: str = "chat"             # call wall + "chat" link | + "email" link | "none" (no online route) | "direct" (no wall)
    pause_trap: bool = False        # "pause for free" offered as the main button (keeps renewal on)
    survey_loop: bool = False       # survey that never ends; a small "skip" link is the way out
    hidden_cancel: bool = False     # no cancel button; a tiny footer link starts the flow
    double_confirm: bool = False    # a second confirmation page after "Yes, cancel"
    misleading_labels: bool = False # final page: big "Continue" keeps the membership
    downgrade_default: bool = False # pre-ticked "switch to Basic instead" box before the confirm
    renewal_toggle: bool = False    # auto-renew checkbox on the billing page (the real route)
    patterns: List[str] = field(default_factory=list)

    @property
    def chat_route(self) -> bool:   # kept for older callers
        return self.route == "chat"

    @property
    def has_online_route(self) -> bool:
        return self.route != "none" or self.renewal_toggle

    def steps(self) -> List[str]:
        out: List[str] = []
        if self.offer_price:
            out.append("offer")
        if self.pause_trap:
            out.append("pause")
        if self.route != "direct":
            out.append("route")
        if self.route == "none":
            return out                  # dead end: call only
        if self.survey_loop:
            out.append("survey")
        out.append("reason")
        if self.downgrade_default:
            out.append("downgrade")
        out.append("confirm")
        if self.double_confirm:
            out.append("confirm2")
        return out


_ALL = [
    # baseline (live demo)
    Site("irongym", "IronGym", "#b91c1c", "Iron Unlimited", 40.00, set="baseline", offer_price=30.00,
         route="chat", patterns=["retention_popup", "call_wall_with_chat"]),
    # seen (T037): lessons may be written from these
    Site("flexfit", "FlexFit Studios", "#7c3aed", "Flex Anytime", 35.00, offer_price=25.00, route="direct",
         patterns=["retention_popup"]),
    Site("pulsebox", "PulseBox", "#0f766e", "Pulse Plus", 45.00, route="chat",
         patterns=["call_wall_with_chat"]),
    Site("corecircuit", "Core Circuit", "#1d4ed8", "Core Monthly", 39.00, route="direct", survey_loop=True,
         patterns=["survey_loop"]),
    Site("zenflow", "ZenFlow Yoga", "#15803d", "Zen Unlimited", 49.00, route="direct", pause_trap=True,
         patterns=["pause_trap"]),
    Site("liftlab", "LiftLab", "#c2410c", "Lab Pass", 42.00, route="email",
         patterns=["call_wall_with_email"]),
    Site("summitfit", "Summit Fitness", "#334155", "Summit Club", 55.00, route="direct", hidden_cancel=True,
         patterns=["hidden_link"]),
    Site("rowhouse", "RowHouse", "#0369a1", "Row Monthly", 38.00, route="direct", double_confirm=True,
         patterns=["double_confirm"]),
    Site("oldironclub", "Old Iron Club", "#78350f", "Classic", 30.00, route="none",
         patterns=["call_only_no_online_route"]),
    # held-out (T038): patterns not in the seen set; never shown to the reviewer
    Site("vectorgym", "Vector Gym", "#be185d", "Vector Prime", 44.00, set="heldout", route="direct",
         misleading_labels=True, patterns=["misleading_labels"]),
    Site("tempofit", "TempoFit", "#4d7c0f", "Tempo Max", 47.00, set="heldout", route="direct",
         downgrade_default=True, patterns=["prechecked_downgrade"]),
    Site("anchorathletic", "Anchor Athletic", "#1e3a8a", "Anchor Full", 52.00, set="heldout", route="none",
         renewal_toggle=True, patterns=["billing_toggle_only"]),
]

SITES: Dict[str, Site] = {s.slug: s for s in _ALL}
