from agent import api


def test_match_finds_an_existing_row_for_a_bare_service_name():
    rows = [{"service": "LiftLab", "monthly_price": 42, "cap": 45}, {"service": "IronGym", "monthly_price": 40, "cap": 20}]
    assert api._match_service(rows, "liftlab")[0]["cap"] == 45
    assert api._match_service(rows, "Netflix") == []
