import pytest

from agent.verify import renewal_is_off, verify_cancellation
from tests.unit.test_approval import FakeBrowser, MemoryLedger


@pytest.mark.parametrize("text,expected", [
    ("renewal: off", True), ("Status: cancelled", True), ("", False),
    ("not cancelled", False), ("Click here to get cancelled", False),
    ("renewal: off\nRenewal date: 2027-01-01", False),
    ("renewal: off\nrenews Jan 1", False), ("renewal: off\nrenewal: on", False),
    ("renewal: off\nrenewal date: none", True),
])
def test_renewal_is_off(text, expected):
    assert renewal_is_off(text) is expected


def run_verification(text="renewal: off", parser=None):
    ledger = MemoryLedger()
    ledger.update("subscriptions", "sub", {"status": "cancel-pending"})
    ledger.upsert("action_log", {"id": "step", "request_id": "req", "step_no": 1,
                                "action": {"kind": "confirm_cancel"}})
    ledger.upsert("approvals", {"id": "approval", "request_id": "req", "scope": "final_cancel",
                               "channel": "web", "status": "approved",
                               "requested_at": "2026-12-13T20:00:00Z", "decided_at": "2026-12-13T20:01:00Z"})
    ledger.upsert("offers", {"id": "offer", "request_id": "req", "price": "30", "decision": "declined"})
    browser = FakeBrowser(text)
    messages = []
    result = verify_cancellation("req", "sub", ledger=ledger, browser=browser,
                                 billing_url="https://mock.test/billing",
                                 renewal_state=parser, send=lambda *args: messages.append(args))
    return result, ledger, browser, messages


def test_verified_receipt_and_code_owned_status():
    result, ledger, browser, messages = run_verification()
    assert result["outcome"] == "pass"
    receipt = result["receipt"]
    assert receipt["service"] == "IronGym" and receipt["completed_at"]
    assert receipt["steps_taken"] == {"count": 1, "list": [{"kind": "confirm_cancel"}]}
    assert receipt["offers_declined"][0]["price"] == "30"
    assert receipt["approval_timestamps"][0]["decided_at"] == "2026-12-13T20:01:00Z"
    assert "renewal: off" in receipt["verification_evidence"]
    assert ledger.get("subscriptions", "sub")["status"] == "cancelled"
    assert ledger.get("receipts", "req") == receipt
    assert browser.calls == [("open", "https://mock.test/billing"), "reload", "observe"]
    assert "verified off" in messages[0][1]


@pytest.mark.parametrize("facts", [
    {"off": False, "renewal_date": None}, {"off": True, "renewal_date": "2027-01-01"},
    {"off": True}, {"off": "true", "renewal_date": None}, {},
])
def test_failed_verification_restores_active_and_tells_user(facts):
    result, ledger, _, messages = run_verification(parser=lambda text: facts)
    assert result == {"outcome": "fail", "receipt": None}
    assert not ledger.tables["receipts"]
    assert ledger.get("subscriptions", "sub")["status"] == "active"
    assert ledger.get("cancel_requests", "req")["outcome"] == "fail"
    assert "could not verify" in messages[0][1]


def test_site_specific_parser_remains_pluggable():
    result, *_ = run_verification("site-specific state", lambda text: {"off": True, "renewal_date": None})
    assert result["outcome"] == "pass"


def test_parser_failure_is_not_success():
    def broken(text):
        raise RuntimeError("parser unavailable")
    result, ledger, _, messages = run_verification(parser=broken)
    assert result["outcome"] == "fail" and messages
    assert ledger.get("subscriptions", "sub")["status"] == "active"


def test_reload_failure_is_not_success(monkeypatch):
    def broken(self):
        raise RuntimeError("browser expired")
    monkeypatch.setattr(FakeBrowser, "reload", broken)
    result, ledger, _, messages = run_verification()
    assert result["outcome"] == "fail" and messages
    assert not ledger.tables["receipts"]
