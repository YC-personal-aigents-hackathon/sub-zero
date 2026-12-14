"""Live end-to-end over all 12 hosted mock sites through POST /chat. Cost: one Notte session + OpenAI per site."""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
API = "http://localhost:8010"
SITES = ["IronGym","FlexFit Studios","PulseBox","Core Circuit","ZenFlow Yoga","LiftLab","Summit Fitness",
         "RowHouse","Old Iron Club","Vector Gym","TempoFit","Anchor Athletic"]
def chat(user, text, timeout=300):
    req = urllib.request.Request(API + "/chat", json.dumps({"channel": "web", "user_id": user, "text": text}).encode(),
                                 {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.load(r)
    except Exception as e: return {"reply": f"ERROR {type(e).__name__}: {e}", "pending_approval": None}
def run(name):
    user = "bench-" + name.lower().replace(" ", "")
    t0 = time.time(); out = {"site": name}
    chat(user, f"Track {name}, $40/mo, my cap is $20")
    r = chat(user, f"Cancel {name}")
    out["first"] = r["reply"][:160]
    if r.get("pending_approval"):
        out["asked"] = (r["pending_approval"].get("summary") or "")[:140]
        r = chat(user, "YES")
        out["final"] = r["reply"][:160]
    else:
        out["final"] = out["first"]
    out["secs"] = round(time.time() - t0)
    return out
with ThreadPoolExecutor(3) as ex:
    for o in ex.map(run, SITES):
        print(json.dumps(o), flush=True)
