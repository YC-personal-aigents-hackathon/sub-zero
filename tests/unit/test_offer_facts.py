"""Issue #39 (adapter half): an offer's policy.Action carries the page's own price as `amount`
and a stable UUID `offer_id`, so the API can store the offer (offers.id uuid, price NOT NULL)
and bind the approval scope `offer:<id>` that P2 checks."""
import uuid

from adapters.irongym import MockGymAdapter
from agent import policy
from agent.browser import Element, Observation

URL = "https://gym.test/irongym/cancel/offer"


def offer_page(price="$30.00/mo"):
    return Observation(url=URL, title="Offer", text="Stay!", testids={"offer-price": price}, elements=[
        Element("B1", "button", "Accept offer", testid="offer-accept"),
        Element("B2", "button", "No thanks, continue cancelling", testid="offer-decline")]).to_text()


def resolve(run="req-1", price="$30.00/mo"):
    a = MockGymAdapter("irongym", base_url="https://gym.test")
    return a.loop_parts(run_id=run)["resolve"](offer_page(price), {"instruction": "click B1"})


def ctx(cap, approvals=()):
    return {"cap": cap, "site_domain": "gym.test", "current_url": URL, "request_id": "req-1",
            "approvals": list(approvals)}


def test_offer_action_has_page_price_and_uuid():
    act = resolve()
    assert act.kind == "accept_offer" and act.amount == 30.0 and act.price_text == "$30.00/mo"
    assert uuid.UUID(act.offer_id)                                   # valid for offers.id (uuid)


def test_offer_id_is_stable_in_a_run_and_differs_otherwise():
    assert resolve().offer_id == resolve().offer_id                 # fresh browser after approval: same id
    assert resolve(run="req-2").offer_id != resolve().offer_id      # another request
    assert resolve(price="$25.00/mo").offer_id != resolve().offer_id  # changed price: old approval can't match


def test_policy_over_cap_blocks_within_cap_needs_bound_approval():
    act = resolve()
    assert isinstance(policy.check(act, ctx(20)), policy.Block)     # $30 > $20 cap (P1)
    d = policy.check(act, ctx(35))
    assert isinstance(d, policy.NeedsApproval) and d.kind == f"offer:{act.offer_id}"
    ok = {"request_id": "req-1", "scope": f"offer:{act.offer_id}", "status": "approved", "amount": "30.00"}
    assert isinstance(policy.check(act, ctx(35, [ok])), policy.Allow)
    other = dict(ok, scope="offer:" + str(uuid.uuid4()))
    assert isinstance(policy.check(act, ctx(35, [other])), policy.NeedsApproval)   # wrong offer id
