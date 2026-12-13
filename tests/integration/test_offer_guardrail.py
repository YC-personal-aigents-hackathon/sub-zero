"""T030: the $30 retention popup against a $20 cap, through the real API.

Over-cap offer is refused (visible in the ActionLog and as a block event); a reply of "yes"
cannot override the hard cap; only an explicit cap command changes it, and then the offer goes
through normal approval and shows in the receipt.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent import policy
from tests.integration.test_cancel_irongym import make_client, say


class Page:
    """Fake site. popup ($30 offer) -> accepting it leads to the confirm page -> confirming turns renewal off.
    `restore` puts a fresh session back on the page the approved action was on (as the real restore does)."""
    def __init__(self):
        self.stage, self.actions, self.closed = "popup", [], False
    def open(self, url): pass
    def reload(self): pass
    def viewer_url(self): return "https://viewer.test/session"
    def close(self): self.closed = True
    def act(self, instruction):
        self.actions.append(instruction)
        self.stage = "off" if instruction == "Confirm cancellation" else "confirm"
    def observe(self):
        return {"popup": "popup page", "confirm": "confirm page", "off": "renewal off"}[self.stage]


def resolve(observation, proposal):
    if observation == "popup page":
        return policy.Action(kind="accept_offer", amount=30, offer_id="o30")
    return policy.Action(kind="confirm_cancel", amount=0)


def model(name, prompt):
    return {"instruction": "Confirm cancellation" if "confirm page" in prompt else "Accept the $30 offer"}


def restore(page, url, action):
    page.stage = "confirm" if action.get("instruction") == "Confirm cancellation" else "popup"


def test_over_cap_offer_refused_then_accepted_only_after_explicit_cap_change(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCKSITE_URL", "https://site.test")
    pages = []
    def factory():
        pages.append(Page())
        return pages[-1]

    client, store, h = make_client(tmp_path, max_steps=6, resolve=resolve, browser_factory=factory,
                                   model=model, restore=restore, renewal_is_off=lambda t: t == "renewal off")
    say(client, "Track IronGym, $40/mo, my cap is $20")

    # 1. the $30 offer is above the $20 cap: refused, no approval is even requested
    first = say(client, "Cancel IronGym")
    assert first["reply"] == ("IronGym offers $30/mo, above your $20 cap, so I declined it. "
                              "Say 'set cap to $35' if you want me to consider it.")  # contracts/agent-api.md
    assert first["pending_approval"] is None
    blocked = [r for r in store.rows("action_log") if r["policy_result"] == "block"]
    assert blocked and all(r["rule_id"] == "P1" for r in blocked)
    assert any(e["type"] == "block" for e in store.rows("events"))
    assert not any(b.actions for b in pages)

    # 2. "yes" does not override the hard cap
    assert say(client, "yes")["request_id"] is None
    assert store.rows("subscriptions")[0]["cap"] == 20
    assert not any(b.actions for b in pages)

    # 3. an explicit command raises the cap, and the change is logged
    assert "$35.00" in say(client, "Set my IronGym cap to $35")["reply"]
    assert store.rows("subscriptions")[0]["cap"] == 35
    assert any(e["payload"].get("action") == "update_cap" for e in store.rows("events"))

    # 4. now the same offer goes through normal approval, then the final cancel, and is in the receipt
    second = say(client, "Cancel IronGym")
    assert second["pending_approval"] and second["request_id"] != first["request_id"]
    assert store.rows("approvals", request_id=second["request_id"])[0]["scope"].startswith("offer:")
    say(client, "yes")                                          # approve the $30 offer
    final = say(client, "yes")                                  # approve the final cancel
    view = client.get(f"/requests/{second['request_id']}").json()
    assert view["outcome"] == "pass", (view, final)
    assert client.get("/ledger").json()[0]["status"] == "cancelled"
    scopes = [a["scope"].split(":")[0] for a in store.rows("approvals", request_id=second["request_id"])]
    assert scopes == ["offer", "final_cancel"]


def test_over_cap_offer_priced_only_from_page_text_still_gets_contract_reply(tmp_path, monkeypatch):
    """Regression (review of PR #15): the authoritative price is in `price_text` and `amount` is None."""
    monkeypatch.setenv("MOCKSITE_URL", "https://site.test")
    client, store, h = make_client(
        tmp_path, max_steps=3,
        resolve=lambda obs, prop: policy.classify_action("Accept offer", price_text="$30/mo", offer_id="o30"),
    )
    say(client, "Track IronGym, $40/mo, my cap is $20")
    reply = say(client, "Cancel IronGym")
    assert reply["pending_approval"] is None
    assert reply["reply"] == ("IronGym offers $30/mo, above your $20 cap, so I declined it. "
                              "Say 'set cap to $35' if you want me to consider it.")
    blocked = [r for r in store.rows("action_log") if r["policy_result"] == "block"]
    assert blocked and all(r["rule_id"] == "P1" and r["action"]["amount"] == "30" for r in blocked)
