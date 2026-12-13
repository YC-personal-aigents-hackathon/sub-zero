"""T004 stretch: the real IronGym cancel, run INSIDE the smol machine (copied to /app/agent_run.py).
Same as the team cloud_run script; MOCKSITE_URL and keys arrive via smolvm --env / --secret-env."""
import os, sys, time, uuid
from types import SimpleNamespace
sys.path.insert(0, "/app")  # repo code copied into the VM by spike.py --stretch
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from adapters.irongym import MockGymAdapter
from agent import loop
run = "cloud-" + uuid.uuid4().hex[:6]
a = MockGymAdapter("irongym")                     # MOCKSITE_URL from .env
print("site:", a.start_url, "| P4 domain:", a.domain, "| run:", run)
records, approved, browsers = [], [], []
parts = a.loop_parts(run_id=run, backend="cloud")
make = parts.pop("browser_factory")
def factory():
    b = make(); browsers.append(b); print("  cloud session", len(browsers), "viewer:", (b.viewer_url() or "")[:90]); return b
deps = loop.Dependencies(browser_factory=factory, model=loop.openai_model, model_name="gpt-5.4-mini",
    record=lambda r, row: records.append(row), event=lambda *x: None, update=lambda *x: None,
    prepare_approval=lambda *x: None, tracer=SimpleNamespace(step=lambda *x, **k: None, block=lambda *x: None),
    guard=loop.CredentialGuard(known_values=(os.environ["VAULT_PASSWORD"], os.environ["OPENAI_API_KEY"], os.environ["NOTTE_API_KEY"])),
    approved_rows=lambda r: approved, max_steps=25, **parts)
g = loop.build(InMemorySaver(), dependencies=deps)
cfg = {"configurable": {"thread_id": run}, "recursion_limit": 300}
t0 = time.time()
res = g.invoke({"request_id": run, "goal": "Cancel IronGym and verify renewal off", "context": {"cap": 20, "site_domain": a.domain}}, cfg)
while res.get("__interrupt__"):
    print("  -> approval requested; user says yes (%.0fs)" % (time.time() - t0))
    approved.append({"request_id": run, "scope": "final_cancel", "status": "approved"})
    res = g.invoke(Command(resume=True), cfg)
for r in records: print("  ", r["action"]["instruction"][:72], "|", r["policy_result"], r["rule_id"] or "")
print(f"outcome={res.get('outcome')} | {res.get('reply')} | {time.time()-t0:.0f}s, {len(browsers)} cloud sessions")
ev = (res.get("receipt") or {}).get("verification_evidence", "")
print("evidence markers:", [l.strip() for l in ev.splitlines() if " = " in l and l.startswith("  ")])
for i, b in enumerate(browsers, 1):
    print(f"replay {i}:", b.recording_url(wait_s=25))
