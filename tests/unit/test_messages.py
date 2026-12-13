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

# --- final replies across every mock site pattern (what the user reads when a run ends) ---
import pytest
from mocksites.variants import SITES

LOOP = {
    "pass": ("pass", "Renewal verified off."),
    "no_route": ("stopped_safely", "No online cancellation route is available."),
    "phone": ("stopped_safely", "The site lists 1-800-555-0199. No online cancellation route is available."),
    "declined": ("stopped_safely", "Cancellation declined; subscription unchanged."),
    "changed": ("stopped_safely", "The page changed; start a new request to review it."),
    "blocked": ("stopped_safely", "Action blocked by policy."),
    "limit": ("fail", "Step limit reached; renewal has not been verified off."),
    "unverified": ("fail", "Renewal could not be verified off."),
    "crashed": ("fail", "Run failed safely; renewal has not been verified off."),
}


@pytest.mark.parametrize("slug", sorted(SITES))
@pytest.mark.parametrize("case", sorted(LOOP))
def test_final_message_reads_clearly_for_every_site(slug, case):
    from agent.messages import final_message
    outcome, reply = LOOP[case]
    text = final_message(SITES[slug].name, outcome, reply)
    assert SITES[slug].name in text
    assert "verified off." not in text.replace("renewal is off", "")  # no raw loop status line
    assert len(text) < 320
    if outcome == "pass":
        assert "cancelled" in text
    else:
        assert "Done" not in text           # never claim success without a pass


def test_call_only_site_says_not_cancelled_and_keeps_the_phone():
    from agent.messages import final_message
    text = final_message("Old Iron Club", *LOOP["phone"])
    assert "1-800-555-0199" in text and "not a completed cancellation" in text
    assert "still subscribed" in text
