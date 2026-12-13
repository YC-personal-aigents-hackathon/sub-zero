"""Save/replay playbooks (owner: sumanthvelagala). Cut-order item: US6 (T049-T051).

A playbook is the ordered list of steps from a VERIFIED run (outcome == "pass") on one site,
keyed by adapter name (e.g. "irongym"; mock gyms share a host, so the adapter is the domain
key; it fills the `playbooks.domain` column). Each step is
    {"instruction": "click <el>", "expect_text": "Yes, cancel my membership", "role": "button"}
`<el>` stands for the target element, whose id is resolved FRESH from the current page by its
label at replay time (ids change between observations). Steps with no element (goto, back,
press, scroll) have expect_text None. Values are kept as written by the run, so credentials only
ever appear as {{vault:...}} placeholders; a playbook containing a known secret is refused.

Replay (agent/loop.py, Dependencies.playbook): before each step the loop calls
`instruction_at(index, observation)`; it returns a concrete instruction only when the page shows
exactly one element with that label (and role), else None, and the loop falls back to the model
from then on. Every replayed action still goes through policy.check, approval, the fresh-session
refresh and code verification; ActionLog rows are marked source="playbook".

Saving after a pass (not wired into api/runtime yet):
    rows = [...ActionLog rows of the request...]
    obs = playbook.observations_from_history(graph, cfg)   # step_no -> page the step was proposed on
    pb = playbook.from_run("irongym", request_id, outcome, rows, obs)
    if pb: playbook.default_store().save(pb)
and to replay: loop.Dependencies(..., playbook=playbook.default_store().load("irongym")).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Optional, Protocol

from agent.browser import elements_from_text, find_by_label, parse_instruction

TARGET = "<el>"   # placeholder for the element id inside a stored instruction


@dataclass
class Step:
    instruction: str                  # e.g. "click <el>", "fill <el> {{vault:email}}", "goto https://..."
    expect_text: Optional[str] = None  # label the page must show before this step (None: no element)
    role: Optional[str] = None        # element role, to tell "Cancel" button from "Cancel" link


@dataclass
class Playbook:
    domain: str                       # adapter name, e.g. "irongym"
    steps: list[Step] = field(default_factory=list)
    version: int = 1
    saved_from_request_id: Optional[str] = None
    verified: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Playbook":
        return cls(**{**d, "steps": [Step(**s) for s in d.get("steps", [])]})

    def instruction_at(self, index: int, observation: str) -> Optional[str]:
        """Concrete instruction for step `index` on this page, or None (out of steps, or the page
        does not show the expected element exactly once): the loop then hands over to the model."""
        if index < 0 or index >= len(self.steps):
            return None
        step = self.steps[index]
        if step.expect_text is None:
            return step.instruction if TARGET not in step.instruction else None
        el = _unique(elements_from_text(observation).values(), step.expect_text, step.role)
        if el is None or TARGET not in step.instruction:
            return None
        return step.instruction.replace(TARGET, el.id, 1)


def _unique(elements, label: str, role: Optional[str]):
    """The one element whose label equals `label` exactly (case/space-insensitive), else None."""
    want = " ".join(label.split()).lower()
    hits = [e for e in elements if " ".join(e.text.split()).lower() == want and (role is None or e.role == role)]
    return hits[0] if len(hits) == 1 else None


def step_for(instruction: str, observation: str) -> Optional[Step]:
    """Generalize one executed instruction into a Step using the page it ran on. None when the
    instruction cannot be parsed or its element is not on that page (do not save a guess)."""
    action = parse_instruction(instruction)
    if action is None:
        return None
    t = action.type
    if t == "goto":
        return Step(f"goto {action.value}")
    if t == "back":
        return Step("back")
    if t in ("scroll_up", "scroll_down"):
        return Step("scroll " + t.split("_")[1])
    if t == "press":
        return Step(f"press {action.value}")
    if t == "wait":
        return Step(f"wait {action.value}")
    els = elements_from_text(observation)
    target = action.target or ""
    el = find_by_label(els.values(), target[6:]) if target.startswith("label:") else els.get(target)
    if el is None or not el.text.strip():
        return None
    if t == "click":
        verb = f"click {TARGET}"
    elif t == "check":
        verb = f"{'uncheck' if action.value == 'false' else 'check'} {TARGET}"
    elif t in ("fill", "select"):
        verb = f"{t} {TARGET} {action.value}"
    else:
        return None
    return Step(verb, expect_text=el.text.strip(), role=el.role)


def from_run(domain: str, request_id: Optional[str], outcome: Optional[str], rows: Iterable[Mapping],
             observations: Mapping[int, str], *, known_values: Optional[tuple] = None) -> Optional[Playbook]:
    """Build a playbook from a finished run: ActionLog rows (as loop.record receives them) plus
    observations[step_no] = the page each step was proposed on. Only for outcome == "pass".
    Blocked rows are skipped; for a repeated step_no the last row wins. Stops at the first step
    that cannot be generalized (the loop takes over there on replay). Returns None if nothing
    usable or if any known credential would end up in the playbook."""
    if outcome != "pass":
        return None
    by_step: dict[int, Mapping] = {}
    for row in rows:
        by_step[int(row["step_no"])] = row
    steps: list[Step] = []
    for no in sorted(by_step):
        row = by_step[no]
        if row.get("policy_result") == "block":
            continue
        obs = observations.get(no)
        step = step_for(str(row["action"]["instruction"]), obs) if obs else None
        if step is None:
            break
        steps.append(step)
    if not steps:
        return None
    pb = Playbook(domain=domain, steps=steps, saved_from_request_id=request_id, verified=True)
    from agent import config
    secrets = config.known_credentials() if known_values is None else known_values
    encoded = json.dumps(pb.to_dict())
    if any(v and v in encoded for v in secrets):
        return None
    return pb


def observations_from_history(graph, cfg) -> dict[int, str]:
    """step_no -> observation the step was proposed on, read from the graph's checkpoints (works
    with InMemorySaver and PostgresSaver). A checkpoint whose next node is "policy" holds the
    page and the proposal; that policy step logs step_no + 1."""
    out: dict[int, str] = {}
    for snap in graph.get_state_history(cfg):           # newest first
        if tuple(snap.next) == ("policy",) and snap.values.get("observation"):
            out.setdefault(int(snap.values.get("step_no", 0)) + 1, snap.values["observation"])
    return out


# ---------------------------------------------------------------------- storage


class Store(Protocol):
    def load(self, domain: str) -> Optional[Playbook]: ...
    def save(self, playbook: Playbook) -> None: ...


class LocalStore:
    """One JSON file per domain. Default dir is outside the repo (PLAYBOOK_DIR overrides)."""

    def __init__(self, root: Optional[os.PathLike] = None):
        self.root = Path(root or os.getenv("PLAYBOOK_DIR") or Path.home() / ".cache" / "subzero" / "playbooks")

    def _path(self, domain: str) -> Path:
        return self.root / (re.sub(r"[^A-Za-z0-9_.-]", "_", domain) + ".json")

    def load(self, domain: str) -> Optional[Playbook]:
        path = self._path(domain)
        if not path.exists():
            return None
        pb = Playbook.from_dict(json.loads(path.read_text()))
        return pb if pb.verified else None

    def save(self, playbook: Playbook) -> None:
        old = self.load(playbook.domain)
        if old:
            playbook.version = old.version + 1
        self.root.mkdir(parents=True, exist_ok=True)
        self._path(playbook.domain).write_text(json.dumps(playbook.to_dict(), indent=2))


class SupabaseStore:
    """The `playbooks` table (service role, agent process only). Optional; needs the network."""

    def __init__(self, client=None):
        self._client = client

    def client(self):
        if self._client is None:
            from agent import ledger
            self._client = ledger.client()
        return self._client

    def load(self, domain: str) -> Optional[Playbook]:
        rows = self.client().table("playbooks").select("*").eq("domain", domain).execute().data
        if not rows or not rows[0].get("verified"):
            return None
        r = rows[0]
        return Playbook(domain=r["domain"], steps=[Step(**s) for s in r["steps"]], version=r["version"],
                        saved_from_request_id=r.get("saved_from_request_id"), verified=True)

    def save(self, playbook: Playbook) -> None:
        old = self.load(playbook.domain)
        if old:
            playbook.version = old.version + 1
        self.client().table("playbooks").upsert(playbook.to_dict(), on_conflict="domain").execute()


def default_store() -> Store:
    """PLAYBOOK_STORE=supabase uses the table; anything else (default) the local JSON dir."""
    return SupabaseStore() if os.getenv("PLAYBOOK_STORE") == "supabase" else LocalStore()
