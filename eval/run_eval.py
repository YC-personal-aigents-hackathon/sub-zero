"""One scored pass over cancellation variants. See eval/README.md."""
import argparse
from dataclasses import asdict, dataclass
import hashlib
from importlib.util import find_spec
import json
import math
from pathlib import Path
import re
from uuid import uuid4

import traceroot

from eval import loop_cases


HERE = Path(__file__).resolve().parent
SPLITS = ("seen", "heldout")
OUTCOMES = ("pass", "fail", "stopped_safely")
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")


@dataclass(frozen=True)
class Variant:
    id: str
    split: str
    patterns: tuple[str, ...]
    has_online_route: bool
    offer_price: float | None = None

    def __post_init__(self):
        if (not LABEL.fullmatch(self.id) or self.split not in SPLITS
                or type(self.has_online_route) is not bool
                or isinstance(self.patterns, str) or not all(map(LABEL.fullmatch, self.patterns))):
            raise ValueError("Invalid variant metadata")
        if self.offer_price is not None and (type(self.offer_price) not in (int, float)
                or not math.isfinite(self.offer_price) or self.offer_price < 0):
            raise ValueError("Invalid offer price")
        object.__setattr__(self, "patterns", tuple(self.patterns))


def discover(source="auto"):
    """Load the team site registry or split JSON manifests. Never mix suites."""
    root = HERE.parent / "mocksites" / "variants"
    if source != "fixtures":
        files = [p for split in SPLITS for p in sorted((root / split).glob("*.json"))]
        if files:
            cases = []
            for path in files:
                row = json.loads(path.read_text())
                split = path.parent.name
                if row.get("set", split) != split or row.get("split", split) != split:
                    raise ValueError("Variant is in the wrong split directory")
                cases.append(Variant(row["id"], split, row["patterns"], row["has_online_route"],
                                     row.get("offer_price")))
            return "manifests", cases
        spec = find_spec("mocksites.variants")
        if spec and spec.origin:
            from mocksites.variants import SITES

            return "sites", [Variant(site.slug, "seen" if site.set == "baseline" else site.set,
                                     site.patterns, site.has_online_route, site.offer_price)
                             for site in SITES.values()]
        if source == "team":
            raise ValueError("No team site registry or split JSON manifests installed")
    return "fixtures", [Variant(**row) for row in loop_cases.FIXTURES]


def summarize(rows):
    stats = {}
    for split in SPLITS:
        part = [r for r in rows if r["split"] == split]
        n = len(part)
        counts = {key: sum(r["outcome"] == key for r in part) for key in OUTCOMES}
        stats[split] = dict(n=n, passed=counts["pass"], failed=counts["fail"],
                            stopped_safely=counts["stopped_safely"],
                            pass_rate=counts["pass"] / n if n else None,
                            avg_steps=(sum(r["steps"] for r in part) / n
                                       if n and all(r["steps"] is not None for r in part) else None))
    return stats


def _run_one(case, execute, version):
    # Never forward arbitrary browser output or exception strings to the SDK.
    base = dict(variant=case.id, split=case.split, patterns=list(case.patterns),
                has_online_route=case.has_online_route)
    try:
        raw = execute(case, version)
        steps, outcome, verified = raw["steps"], raw["outcome"], raw["verified"]
        if (type(steps) is not int or steps < 0 or outcome not in OUTCOMES
                or type(verified) is not bool or (outcome == "pass" and
                (not verified or not case.has_online_route or not steps))):
            raise ValueError("Invalid or unverified result")
        events = [e for e in raw.get("events", []) if type(e) is str and e in loop_cases.EVENTS]
        reason = raw.get("reason")
        return dict(base, steps=steps, outcome=outcome, verified=verified, events=events,
                    reason=reason if reason in loop_cases.REASONS else outcome)
    except Exception:
        # Count an execution error as a failure. Unknown step counts must never
        # make a candidate look faster. Suppress the affected split average below.
        return dict(base, outcome="fail", steps=None, verified=False, events=[], reason="execution_error")


def _score(ctx):
    row = ctx.output
    scores = [traceroot.Score(name=key, value=int(row["outcome"] == key)) for key in OUTCOMES]
    if row["steps"] is not None:
        scores.append(traceroot.Score(name="steps", value=row["steps"]))
    return scores


def evaluate(version, cases, *, source, execute=loop_cases.run_case, output=HERE / "results"):
    cases = sorted(cases, key=lambda c: c.id)
    registry = {c.id: c for c in cases}
    if version not in ("v1", "v2") or source not in ("fixtures", "sites", "manifests"):
        raise ValueError("Invalid version or variant source")
    if not registry or len(registry) != len(cases):
        raise ValueError("Need at least one case and globally unique IDs")
    digest = hashlib.sha256(json.dumps([asdict(c) for c in cases], sort_keys=True).encode()).hexdigest()
    mode = "scripted_loop" if execute is loop_cases.run_case else "injected"
    dataset = [traceroot.EvalCase(id=c.id, input=c.id, metadata={"split": c.split}) for c in cases]
    measured = {}

    def task(name):
        # Re-reading a score must never repeat a cancellation.
        if name not in measured:
            measured[name] = _run_one(registry[name], execute, version)
        return measured[name]

    sdk = traceroot.evaluate(name="subzero-cancellation", candidate_version=version, dataset=dataset,
                             task=task, scorers=[_score], local=True, max_concurrency=1, progress=False,
                             metadata=dict(suite_hash=digest, source=source, mode=mode))
    if (sdk.errors() or sdk.candidate_version != version or sdk.case_count != len(cases)
            or {item.input for item in sdk.item_results} != registry.keys()
            or any(item.output != measured[item.input] for item in sdk.item_results)):
        raise RuntimeError("Incomplete or inconsistent TraceRoot evaluation")
    rows = [measured[c.id] for c in cases]
    stats = summarize(rows)
    report = dict(id=uuid4().hex, candidate_version=version, trace_run_id=sdk.local_run_id,
                  source=source, mode=mode, suite_hash=digest, results=rows, stats=stats,
                  pass_rate_seen=stats["seen"]["pass_rate"], pass_rate_heldout=stats["heldout"]["pass_rate"],
                  avg_steps={k: v["avg_steps"] for k, v in stats.items()})
    folder = Path(output) / version / report["id"]
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    sdk.save(str(folder / "traceroot.json"))
    review = [r for r in rows if r["split"] == "seen" and r["outcome"] == "fail"]
    for name, obj in (("seen-failures", review), ("results", report)):
        (folder / f"{name}.json").write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1", "v2"), required=True)
    parser.add_argument("--source", choices=("auto", "fixtures", "team"), default="auto")
    parser.add_argument("--output", type=Path, default=HERE / "results")
    args = parser.parse_args()
    source, cases = discover(args.source)
    report = evaluate(args.version, cases, source=source, output=args.output)
    print(f"{args.version} · {source} · scripted LangGraph simulation · local TraceRoot")
    for split, s in report["stats"].items():
        rate = f"{s['pass_rate']:.1%}" if s["n"] else "n/a"
        steps = f"{s['avg_steps']:.2f}" if s["avg_steps"] is not None else "n/a"
        print(f"{split}  {s['passed']}/{s['n']} passed ({rate})  {s['failed']} failed  "
              f"{s['stopped_safely']} stopped_safely  {steps} avg steps")
    print(args.output / args.version / report["id"])
    if any(row["reason"] == "execution_error" for row in report["results"]):
        raise SystemExit("Check execution errors before using these scores.")


if __name__ == "__main__":
    main()
