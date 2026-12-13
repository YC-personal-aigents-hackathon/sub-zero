"""Policy rules P1-P5 as pure functions (owner: shyam-1905). Hard cap: over-cap is Block even if user says yes."""
from dataclasses import dataclass
from typing import Literal, Union


@dataclass(frozen=True)
class Allow: ...


@dataclass(frozen=True)
class Block:
    rule_id: str
    reason: str


@dataclass(frozen=True)
class NeedsApproval:
    rule_id: str
    reason: str


Decision = Union[Allow, Block, NeedsApproval]


@dataclass(frozen=True)
class Action:
    kind: Literal["click", "fill", "submit", "accept_offer", "pay"]
    amount: float = 0.0
    note: str = ""


def check(action: Action, context: dict) -> Decision:
    """context: {'cap': float, ...}. P1: any amount over cap is blocked (hard)."""
    cap = context["cap"]
    if action.amount > cap:
        return Block("P1", f"{action.amount} exceeds cap {cap}")
    return Allow()
