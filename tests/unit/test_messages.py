from agent import messages


def test_over_cap_text_matches_contract_exactly():
    assert messages.over_cap_message("IronGym", 30, 20) == (
        "IronGym offers $30/mo, above your $20 cap, so I declined it. "
        "Say 'set cap to $35' if you want me to consider it.")
    assert "$29.99/mo" in messages.over_cap_message("X", "29.99", "20.00")


def test_final_cancel_text_matches_contract():
    assert messages.final_cancel_message("IronGym", "Cancel plan, renewal off after") == (
        "Cancel IronGym? Cancel plan, renewal off after. Reply YES.")


def test_approval_text_is_plain_and_never_the_raw_instruction():
    from agent.api import Service
    from agent.policy import Action

    sub = {"service": "IronGym", "cap": 35}
    cancel = Service.approval_text(sub, Action("confirm_cancel"))
    assert cancel == "Cancel IronGym? This will cancel your membership and stop future renewals. Reply YES."
    offer = Service.approval_text(sub, Action("accept_offer", None, price_text="$30/mo"))
    assert offer == "IronGym offers $30/mo, within your $35 cap. Accept the offer? Reply YES."
    assert "payment or plan change" in Service.approval_text(sub, Action("pay", None))
    for text in (cancel, offer):
        assert "click" not in text and "B2" not in text
