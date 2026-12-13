from decimal import Decimal

import pytest

from agent.policy import Action, Allow, Block, NeedsApproval, check, classify_action, parse_price


def context(**changes):
    return {"cap": 20, "site_domain": "gym.test", "current_url": "https://gym.test/billing",
            "request_id": "r1", "approvals": [], **changes}


def approval(scope="offer:o1", **changes):
    return {"request_id": "r1", "scope": scope, "status": "approved", "amount": 20, **changes}


@pytest.mark.parametrize("kind", ["offer", "accept_offer", "upgrade", "pay", "click"])
def test_hard_cap_cannot_be_overridden(kind):
    assert check(Action(kind, 30, offer_id="o1"), context(approvals=[approval(amount=30)] )).rule_id == "P1"


def test_offer_bound_approval_and_explicit_cap_raise():
    action = Action("accept_offer", 30, offer_id="o1")
    ctx = context(cap=35)
    assert check(action, ctx).kind == "offer:o1"
    assert isinstance(check(action, context(cap=35, approvals=[approval(amount=30)])), Allow)


@pytest.mark.parametrize("changes", [{"scope": "offer:o2"}, {"request_id": "r2"},
                                     {"status": "pending"}, {"status": "declined"}, {"amount": 19}])
def test_approval_is_not_reusable(changes):
    assert isinstance(check(Action("pay", 20, offer_id="o1"),
                            context(approvals=[approval(**changes)])), NeedsApproval)


def test_generic_yes_does_not_approve_payment():
    assert isinstance(check(Action("pay", 20), context(approved=True)), NeedsApproval)


def test_final_cancel_approval():
    action = Action("confirm_cancel")
    result = check(action, context())
    assert (result.rule_id, result.kind) == ("P3", "final_cancel")
    assert isinstance(check(action, context(approvals=[approval("final_cancel")])), Allow)
    assert isinstance(check(action, context(approvals=[approval()])), NeedsApproval)


@pytest.mark.parametrize("url", ["https://evil.test", "//evil.test/x", "https://gym.test.evil.test",
                                 "https://gym.test@evil.test", "javascript:alert(1)",
                                 "data:text/html,hello", "https://sub.gym.test"])
def test_wrong_domain(url):
    assert check(Action("click", target_url=url), context()).rule_id == "P4"


def test_relative_url_and_current_page_validation():
    assert isinstance(check(Action("click", target_url="/settings"), context()), Allow)
    assert check(Action("click"), context(current_url="https://evil.test")).rule_id == "P4"
    assert check(Action("click"), context(site_domain="")).rule_id == "P4"


@pytest.mark.parametrize("text,url,kind", [("Accept offer", "", "accept_offer"),
    ("Upgrade", "", "upgrade"), ("Pay now", "", "pay"), ("Confirm cancel", "", "confirm_cancel"),
    ("Continue", "/confirm-cancel", "confirm_cancel"), ("Continue", "/checkout", "pay"),
    ("Special offer", "", "offer")])
def test_classification(text, url, kind):
    assert classify_action(text, url).kind == kind


def test_initial_cancel_membership_click_does_not_require_final_approval():
    action = classify_action("Cancel membership")
    assert action.kind == "click"
    assert isinstance(check(action, context()), Allow)


def test_explicit_final_cancel_label_requires_final_approval():
    action = classify_action("Yes, cancel my membership")
    assert action.kind == "confirm_cancel"
    assert check(action, context()).kind == "final_cancel"


def test_cancel_confirmation_route_still_requires_approval():
    action = classify_action("Continue", "/confirm-cancel")
    assert action.kind == "confirm_cancel"
    assert isinstance(check(action, context()), NeedsApproval)


def test_code_facts_override_innocent_model_label():
    assert check(Action("click", element_text="Confirm cancel"), context()).kind == "final_cancel"
    assert check(Action("click", price_text="$30/mo"), context()).rule_id == "P1"
    assert isinstance(check(Action("click", element_text="Accept", amount=20), context()), NeedsApproval)


def test_unknown_button_on_payment_page_requires_approval():
    assert isinstance(check(classify_action("Continue", payment_page=True), context()), NeedsApproval)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, "oops", True])
def test_invalid_money_is_blocked(value):
    assert isinstance(check(Action("pay", value), context()), Block)
    assert isinstance(check(Action("click"), context(cap=value)), Block)


def test_decimal_boundary_and_dom_price():
    assert parse_price("$20.00/mo") == Decimal("20")
    action = classify_action("Accept", price_text="$20.00/mo", offer_id="o1")
    assert isinstance(check(action, context(approvals=[approval()])), Allow)
    assert check(Action("pay", 30, price_text="$10"), context()).rule_id == "P1"


@pytest.mark.parametrize("price", ["", "$10 or $30", "NaN", "-$1", "$1,00", "$10.999"])
def test_ambiguous_dom_price_fails_closed(price):
    assert check(Action("click", price_text=price), context()).rule_id == "P1"


def test_pure_check_does_not_mutate_context():
    ctx = context(approvals=[approval()])
    import copy
    before = copy.deepcopy(ctx)
    check(Action("pay", 20, offer_id="o1"), ctx)
    assert ctx == before


def test_card_declines_even_when_policy_is_bypassed(monkeypatch):
    from agent import trace
    from agent.browser import payment_step
    from agent.ledger import VirtualCard
    blocks = []
    monkeypatch.setattr(trace, "block", lambda *args: blocks.append(args))
    card = VirtualCard({"cap": 20})
    assert payment_step(card, 30) is False
    assert card.spent == 0
    assert blocks[0][0] == "P1"


def test_effective_price_prefers_the_larger_of_page_and_model_and_never_raises():
    from agent.policy import effective_price
    assert effective_price(Action("accept_offer", None, price_text="$30/mo")) == Decimal("30")
    assert effective_price(Action("accept_offer", 30)) == Decimal("30")
    assert effective_price(Action("accept_offer", 5, price_text="$30/mo")) == Decimal("30")   # low model value cannot mask the page
    assert effective_price(Action("accept_offer", 90, price_text="$30/mo")) == Decimal("90")  # low page value cannot mask the model
    assert effective_price(Action("click", None)) is None
    assert effective_price(Action("accept_offer", None, price_text="free?")) is None
