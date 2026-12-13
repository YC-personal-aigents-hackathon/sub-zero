import pytest

from agent.intent import CLARIFY, Intent, parse_decision, parse_intent


def test_track():
    i = parse_intent("Track IronGym, $40/mo, my cap is $20")
    assert i == Intent("track", service="IronGym", monthly_price=40.0, cap=20.0)


def test_cancel():
    assert parse_intent("Cancel IronGym") == Intent("cancel", service="IronGym")
    assert parse_intent("please cancel my IronGym membership.").service == "IronGym"


def test_status():
    assert parse_intent("status of IronGym") == Intent("status", service="IronGym")
    assert parse_intent("status").name == "status"


@pytest.mark.parametrize("text", ["my status", "What is my status?", "What's my status?"])
def test_status_shortcuts(text):
    assert parse_intent(text) == Intent("status")


def test_update_cap_explicit():
    i = parse_intent("Set my IronGym cap to $35")
    assert (i.name, i.service, i.cap) == ("update_cap", "IronGym", 35.0)


def test_update_cap_never_from_yes_or_vague():
    assert parse_intent("yes").name == "unknown"
    assert parse_intent("sure, go ahead with the $30 offer").name == "unknown"


def test_unknown_clarifies():
    i = parse_intent("what's the weather")
    assert i.name == "unknown" and i.clarification == CLARIFY
    assert parse_intent("   ").name == "unknown"


def test_llm_fallback_used_only_when_rules_miss():
    calls = []
    def clf(t):
        calls.append(t)
        return {"intent": "cancel", "service": "NetFlix"}
    assert parse_intent("I'm done with NetFlix, get rid of it", clf).service == "NetFlix"
    parse_intent("Cancel IronGym", clf)
    assert len(calls) == 1


def test_llm_cannot_invent_cap_change_or_crash():
    assert parse_intent("hmm maybe more budget", lambda t: {"intent": "update_cap"}).name == "unknown"
    def boom(t): raise RuntimeError("down")
    assert parse_intent("hmm", boom).name == "unknown"
    assert parse_intent("hmm", lambda t: {"intent": "hack"}).name == "unknown"


def test_decision():
    assert parse_decision("YES") == "approved"
    assert parse_decision("no.") == "declined"
    assert parse_decision("yes but cheaper") is None


def test_model_can_never_return_update_cap():
    # Reviewer repro: "yes" + a model that invents a cap increase.
    got = parse_intent("yes", lambda _: {"intent": "update_cap", "service": "IronGym", "cap": 500})
    assert got.name == "unknown"
    assert parse_intent("hmm", lambda _: {"intent": "update_cap", "cap": 50}).name == "unknown"


import pytest

@pytest.mark.parametrize("text", [
    "Do not raise my IronGym cap to $500",
    "don't set my cap to $50",
    "never change my cap to $100",
    "What if I set my IronGym cap to $50?",
    "If you raise my cap to $60 that would be fine",
    'He said "set my IronGym cap to $500"',
    "I did not ask you to set my cap to $90",
    "yes, and set my cap to $500 later maybe",
])
def test_update_cap_rejects_negated_quoted_hypothetical(text):
    assert parse_intent(text).name != "update_cap"


@pytest.mark.parametrize("text,service,cap", [
    ("Set my IronGym cap to $35", "IronGym", 35.0),
    ("please raise my IronGym cap to $35.", "IronGym", 35.0),
    ("Can you set the cap to 40?", None, 40.0),
])
def test_update_cap_still_works_for_explicit_commands(text, service, cap):
    i = parse_intent(text)
    assert (i.name, i.service, i.cap) == ("update_cap", service, cap)


@pytest.mark.parametrize("text,service,price,cap", [
    ("Track IronGym, $40/mo, my cap is $20", "IronGym", 40.0, 20.0),
    ("Track IronGym $40/mo cap $20", "IronGym", 40.0, 20.0),
    ("track IronGym for $40 a month with a $20 cap", "IronGym", 40.0, 20.0),
    ("Track IronGym", "IronGym", None, None),
    ("track IronGym, $40/mo", "IronGym", 40.0, None),
])
def test_track_variants(text, service, price, cap):
    i = parse_intent(text)
    assert (i.name, i.service, i.monthly_price, i.cap) == ("track", service, price, cap)


@pytest.mark.parametrize("text,price,cap", [
    ("Track IronGym, my cap is $20", None, 20.0),                 # reviewer repro: cap must not become the price
    ("Track IronGym with a $20 cap", None, 20.0),
    ("Track IronGym, cap $20, $40/mo", 40.0, 20.0),
    ("Track IronGym $40/mo", 40.0, None),
])
def test_track_cap_and_price_are_never_confused(text, price, cap):
    i = parse_intent(text)
    assert (i.name, i.monthly_price, i.cap) == ("track", price, cap)


def test_scientific_notation_is_not_read_as_a_price():
    p = parse_intent("track IronGym $1e9 cap $20")
    assert p.monthly_price is None          # asked for, never silently $1
    assert parse_intent("set cap to $1e3").name != "update_cap"
