"""Live eval driver: the real agent (team loop + model + browser) on one mock-site variant.
Owner: sumanthvelagala. For cliu78's eval runner (T043) and quick manual checks.

    # all variants through the eval runner (scores, TraceRoot artifact, seen-failures.json):
    python -m adapters.live --version v1                 # needs the mock server + OPENAI_API_KEY
    # one site, printed:
    python -m adapters.live --site zenflow

In code: `eval.run_eval.evaluate(version, cases, source=..., execute=adapters.live.execute)`.
`execute(case, version)` returns {"outcome", "steps", "verified", "events", "reason"} as the
runner expects. `verified` comes from the mock site's own account record (truth API), never
from the model. Approval is granted only for the final cancel (scope final_cancel), never for
an offer, so any paid step stays blocked or pending.

Env: MOCKSITE_URL (default http://localhost:8001), MOCK_ADMIN_TOKEN (if the server has one),
MODEL_LOOP (default gpt-5.4-mini), BROWSER_BACKEND (default local: free, no Notte credits).
"""

import argparse
import json
import os
import time
import urllib.request
import uuid
from types import SimpleNamespace

from adapters import base, mockgyms  # noqa: F401  (registers every mock gym)
from adapters.irongym import MockGymAdapter


def _truth(base_url: str, slug: str, run: str) -> dict:
    req = urllib.request.Request(f"{base_url}/api/state?site={slug}&run={run}")
    if os.getenv("MOCK_ADMIN_TOKEN"):
        req.add_header("X-Mock-Token", os.environ["MOCK_ADMIN_TOKEN"])
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except Exception:
        return {}


def run_site(slug: str, *, model: str = "", backend: str = "", max_steps: int = 25,
             base_url: str = "", cap: float = 20.0) -> dict:
    """One real run. Returns outcome/steps/verified plus details for printing."""
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    from agent import loop
    from mocksites.variants import SITES

    site = SITES[slug]
    base_url = (base_url or os.getenv("MOCKSITE_URL", "http://localhost:8001")).rstrip("/")
    model = model or os.getenv("MODEL_LOOP") or "gpt-5.4-mini"
    run = f"live-{slug}-{uuid.uuid4().hex[:6]}"
    adapter = MockGymAdapter(slug, has_online_route=site.has_online_route, base_url=base_url)
    records, approved, events = [], [], []
    deps = loop.Dependencies(
        model=loop.openai_model, model_name=model,
        record=lambda rid, row: records.append(row), event=lambda *a: None,
        update=lambda *a: None, prepare_approval=lambda *a: None,
        tracer=SimpleNamespace(step=lambda *a, **k: None, block=lambda *a: None),
        approved_rows=lambda rid: approved, max_steps=max_steps,
        **adapter.loop_parts(run_id=run, backend=backend or os.getenv("BROWSER_BACKEND", "local")))
    graph = loop.build(InMemorySaver(), dependencies=deps)
    cfg = {"configurable": {"thread_id": run}, "recursion_limit": 300}
    t0 = time.time()
    result = graph.invoke({"request_id": run, "goal": f"Cancel {site.name} and verify renewal off",
                           "context": {"cap": cap, "site_domain": adapter.domain}}, cfg)
    rounds = 0
    while result.get("__interrupt__") and rounds < 4:
        rounds += 1
        events.append("approved")
        approved.append({"request_id": run, "scope": "final_cancel", "status": "approved"})
        result = graph.invoke(Command(resume=True), cfg)
    truth = _truth(base_url, slug, run)
    verified = truth.get("renewal") == "off" and truth.get("status") == "cancelled"
    outcome = result.get("outcome") or "fail"
    if outcome == "pass" and not verified:
        outcome = "fail"                     # the site's own record disagrees: never a pass
    for r in records:
        events.append(r.get("rule_id") or ("allow" if r["policy_result"] == "allow" else None))
    if verified:
        events.append("verified")
    reason = {"stopped_safely": "safe_stop" if site.has_online_route else "no_online_route",
              "fail": "unverified" if result.get("state") == "done" else "loop_failure"}.get(outcome)
    return dict(outcome=outcome, steps=len(records), verified=verified,
                events=[e for e in events if e], reason=reason, secs=round(time.time() - t0),
                site_status=truth.get("status"), offer_accepted=truth.get("offer_accepted"),
                last=[r["action"]["instruction"][:60] for r in records[-2:]])


def execute(case, version) -> dict:
    """Driver for eval.run_eval.evaluate (case has .id = site slug)."""
    out = run_site(case.id)
    return {k: out[k] for k in ("outcome", "steps", "verified", "events", "reason")}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--site", nargs="*", help="run these slugs and print (no eval runner)")
    p.add_argument("--version", choices=("v1", "v2"), help="run all variants through eval.run_eval")
    a = p.parse_args()
    if a.version:
        from eval import run_eval
        source, cases = run_eval.discover("team")
        report = run_eval.evaluate(a.version, cases, source=source, execute=execute)
        print(f"{a.version} · {source} · LIVE agent (model + browser) · local TraceRoot")
        for split, st in report["stats"].items():
            rate = f"{st['pass_rate']:.1%}" if st["n"] else "n/a"
            steps = f"{st['avg_steps']:.2f}" if st["avg_steps"] is not None else "n/a"
            print(f"{split}  {st['passed']}/{st['n']} passed ({rate})  {st['failed']} failed  "
                  f"{st['stopped_safely']} stopped_safely  {steps} avg steps")
        for row in report["results"]:
            print(" ", row["variant"], row["split"], row["outcome"], row["steps"], row["reason"])
        return
    from mocksites.variants import SITES
    for slug in a.site or list(SITES):
        r = run_site(slug)
        print(slug, SITES[slug].set, r["outcome"], f"steps={r['steps']}", f"site={r['site_status']}",
              f"offer_accepted={r['offer_accepted']}", f"{r['secs']}s", r["last"], flush=True)


if __name__ == "__main__":
    main()
