from agent import intent


def test_monitor_all_phrases():
    for t in ("monitor all subscriptions", "Monitor my subscriptions", "watch every membership", "track all of my subscriptions"):
        assert intent.parse_intent(t).name == "monitor_all", t
    assert intent.parse_intent("monitor liftlab").name != "monitor_all"
