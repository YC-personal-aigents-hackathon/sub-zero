from agent import intent


def test_known_services_reach_a_classifier_that_accepts_them():
    seen = {}
    def clf(text, known=None):
        seen["known"] = known
        return {"intent": "status", "service": "PulseBox"}
    got = intent.parse_intent("how is my gym doing", clf, ["PulseBox", "IronGym"])
    assert got.name == "status" and got.service == "PulseBox" and seen["known"] == ["PulseBox", "IronGym"]


def test_one_argument_classifiers_still_work_and_unknown_stays_unknown():
    assert intent.parse_intent("blah", lambda text: {"intent": "unknown"}, ["PulseBox"]).name == "unknown"
    assert intent.parse_intent("how is my gym doing", lambda text: {"intent": "status", "service": "X"}, ["A"]).service == "X"
