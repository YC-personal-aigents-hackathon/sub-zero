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
