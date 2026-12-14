from agent import api

ROWS = [{"service": "PulseBox"}, {"service": "Core Circuit"}, {"service": "IronGym"}]


def test_typos_and_spacing_match_the_right_service():
    assert api._match_service(ROWS, "puslsebox")[0]["service"] == "PulseBox"
    assert api._match_service(ROWS, "core-circuit")[0]["service"] == "Core Circuit"
    assert api._match_service(ROWS, "irongym")[0]["service"] == "IronGym"


def test_unknown_names_match_nothing():
    assert api._match_service(ROWS, "Netflix") == []
    assert api._match_service(ROWS, "") == []
