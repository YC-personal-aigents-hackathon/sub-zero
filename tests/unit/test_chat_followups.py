from types import SimpleNamespace

from agent import api, intent


def test_bare_numbers_answer_the_pending_track_question():
    svc = SimpleNamespace()
    api._remember_pending_track(svc, "u", intent.Intent("track", service="Core Circuit"))
    got = api._answer_pending_track(svc, "u", "50")
    assert (got.service, got.monthly_price, got.cap) == ("Core Circuit", 50.0, None)
    api._remember_pending_track(svc, "u", got)
    got2 = api._answer_pending_track(svc, "u", "$20")
    assert (got2.monthly_price, got2.cap) == (50.0, 20.0)


def test_two_numbers_and_unrelated_text():
    svc = SimpleNamespace()
    api._remember_pending_track(svc, "u", intent.Intent("track", service="Netflix"))
    got = api._answer_pending_track(svc, "u", "15 a month, cap 10")
    assert (got.monthly_price, got.cap) == (15.0, 10.0)
    api._remember_pending_track(svc, "u", intent.Intent("track", service="Netflix"))
    assert api._answer_pending_track(svc, "u", "cancel it") is None
    assert api._answer_pending_track(svc, "u", "50") is None  # cleared once the user moved on
