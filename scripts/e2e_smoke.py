"""Offline end-to-end smoke (fakes for browser, model, database). No network, no cost.
Run: PYTHONPATH=. TRACEROOT_ENABLED=false uv run python scripts/e2e_smoke.py   (exit 0 = all pass)"""
import os, sys, tempfile
os.environ["TRACEROOT_ENABLED"] = "false"
from pathlib import Path
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from agent.api import Service, create_app
from agent.ledger import VirtualCard
from agent.browser import payment_step
from tests.contract.test_api import Store
from tests.integration.test_loop import harness

ok = True
def check(name, cond, detail=""):
    global ok; ok &= bool(cond); print(("PASS" if cond else "FAIL"), name, detail)

def client(tmp, **o):
    h = harness(Path(tmp), **o); st = Store()
    return TestClient(create_app(Service(st, lambda s, r: h.deps, InMemorySaver()))), st, h
chat = lambda c, t: c.post("/chat", json={"channel": "web", "user_id": "user", "text": t})

with tempfile.TemporaryDirectory() as tmp:
    # 1. happy path: cancel -> pending approval -> yes -> verified receipt
    c, st, h = client(tmp)
    b = chat(c, "Cancel IronGym").json(); rid = b["request_id"]
    check("1a pending approval, ledger cancel-pending", b["pending_approval"] and c.get("/ledger").json()[0]["status"] == "cancel-pending")
    check("1b browser did not click before approval", not any(x.actions for x in h.browsers))
    chat(c, "yes"); v = c.get(f"/requests/{rid}").json()
    check("1c pass + receipt after yes, fresh session", v["outcome"] == "pass" and v["receipt"] and len(h.browsers) == 2)
    check("1d ledger cancelled only after verification", c.get("/ledger").json()[0]["status"] == "cancelled")

with tempfile.TemporaryDirectory() as tmp:
    # 2. $30 offer vs $20 cap: hard block, 'yes' cannot override, no click
    c, st, h = client(tmp, kind="accept_offer", amount=30, max_steps=2)
    b = chat(c, "Cancel IronGym").json()
    log = st.rows("action_log")
    check("2a over-cap offer blocked P1, no approval created", log and not st.rows("approvals") and all(r["rule_id"] == "P1" and r["policy_result"] == "block" for r in log), str([(r["rule_id"], r["policy_result"]) for r in log]))
    chat(c, "yes")
    check("2b 'yes' still refused, nothing clicked", not any(x.actions for x in h.browsers))
    check("2c block visible in events and ends not-pass", any(e["type"] == "block" for e in st.rows("events")) and c.get(f"/requests/{b['request_id']}").json()["outcome"] == "fail")

with tempfile.TemporaryDirectory() as tmp:
    # 3. cap only changes on explicit command; virtual card follows the cap
    c, st, h = client(tmp)
    chat(c, "what if I set my IronGym cap to $100")
    check("3a hypothetical does not change cap", st.rows("subscriptions")[0]["cap"] == 20)
    chat(c, "Set my IronGym cap to $35")
    sub = st.rows("subscriptions")[0]
    check("3b explicit command changes cap and is logged", sub["cap"] == 35 and st.rows("events")[0]["payload"]["action"] == "update_cap")
    card = VirtualCard(sub)
    check("3c card: 30 ok under 35, 40 declined, independent of policy", payment_step(card, 30) is True and payment_step(card, 40) is False)

with tempfile.TemporaryDirectory() as tmp:
    # 4. no online route: stopped_safely, ledger unchanged
    c, st, h = client(tmp, has_online_route=False, phone_number="555-0100")
    before = st.rows("subscriptions"); b = chat(c, "Cancel IronGym").json()
    check("4 phone-only site stops safely, ledger unchanged", c.get(f"/requests/{b['request_id']}").json()["outcome"] == "stopped_safely" and st.rows("subscriptions") == before)

print("\nSMOKE", "OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
