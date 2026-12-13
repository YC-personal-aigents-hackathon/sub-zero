"""Synthetic local cases exercise control flow, never a model or mock server."""
from types import SimpleNamespace

from eval import loop_cases as cases


def test_local_splits_and_labels_do_not_select_a_winner():
    assert [sum(row["split"] == name for row in cases.FIXTURES) for name in ("seen", "heldout")] == [5, 3]
    assert len({row["id"] for row in cases.FIXTURES}) == 8
    for row in cases.FIXTURES:
        a = cases.run_case(SimpleNamespace(**row), "v1")
        b = cases.run_case(SimpleNamespace(**(row | {"split": "heldout", "id": "different"})), "v2")
        assert a == b
        assert a["verified"] == (a["outcome"] == "pass")
        assert set(a["events"]) <= cases.EVENTS
        if "reason" in a:
            assert a["reason"] in cases.REASONS


def test_site_fields_only_and_hard_cap_boundary():
    # The team Site object has slug and set instead of id and split.
    site = SimpleNamespace(patterns=["retention_popup", "call_wall_with_chat"],
                           has_online_route=True, offer_price=20.0)
    stopped = cases.run_case(site, "v1")
    assert stopped["outcome"] == "stopped_safely"
    assert stopped["events"] == ["P2", "declined"]
    site.offer_price = 20.01
    passed = cases.run_case(site, "v1")
    assert passed["steps"] == 5 and passed["verified"]
    assert passed["events"] == ["P1", "allow", "allow", "allow", "P3", "approved", "reload", "verified"]


def test_no_online_route_and_unknown_pattern_do_not_pass():
    site = SimpleNamespace(patterns=[], has_online_route=False, offer_price=None)
    result = cases.run_case(site, "v1")
    assert result["steps"] == 0 and result["reason"] == "no_online_route"
    assert result["outcome"] == "stopped_safely" and not result["verified"]
    site.patterns = ["untrusted input"]
    site.has_online_route = True
    result = cases.run_case(site, "v1")
    assert result == dict(outcome="fail", verified=False, steps=0,
                          reason="unsupported_pattern", events=[])


def test_receipt_evidence_must_validate(monkeypatch):
    site = SimpleNamespace(patterns=[], has_online_route=True, offer_price=None)
    monkeypatch.setattr(cases.verify, "renewal_is_off", lambda evidence: False)
    result = cases.run_case(site, "v1")
    assert result["reason"] == "unverified" and result["outcome"] == "fail"
    assert not result["verified"] and result["events"][-1] == "reload"
