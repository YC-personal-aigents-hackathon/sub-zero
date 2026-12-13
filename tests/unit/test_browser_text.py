"""Text interface of agent/browser.py and IronGym adapter glue: pure, no browser (T009/T014)."""
import pytest

from adapters.irongym import MockGymAdapter
from agent import policy
from agent.browser import (Element, Observation, elements_from_text, markers_from_text,
                           parse_instruction, url_from_text)
from agent.verify import renewal_is_off


@pytest.mark.parametrize("text, expected", [
    ("click B3", ("click", "B3", None)),
    ("Click the 'Manage membership' link (L4) to open settings", ("click", "L4", None)),
    ("Click B2 (No thanks, continue cancelling).", ("click", "B2", None)),
    ("Select a reason in S1 (e.g., 'Other'), then click B2", ("select", "S1", "Other")),
    ("select S1 Too expensive", ("select", "S1", "Too expensive")),
    ("fill I1 {{vault:email}}", ("fill", "I1", "{{vault:email}}")),
    ("Fill the email field I1 with {{vault:email}}", ("fill", "I1", "{{vault:email}}")),
    ("uncheck C2", ("check", "C2", "false")),
    ("Click the “Yes, cancel my membership” button", ("click", "label:Yes, cancel my membership", None)),
    ("goto https://x.test/a", ("goto", None, "https://x.test/a")),
    ("press Enter", ("press", None, "Enter")),
])
def test_parse_instruction(text, expected):
    a = parse_instruction(text)
    assert (a.type, a.target, a.value) == expected


@pytest.mark.parametrize("text", ["Open the online chat option", "cancel my membership please",
                                  "Choose a reason, then submit", "", "fill I1"])
def test_vague_instructions_are_refused(text):
    assert parse_instruction(text) is None


def page(url, elements, testids):
    return Observation(url=url, title="t", text="Page body\nrenewal: off", elements=elements, testids=testids).to_text()


def test_text_round_trip():
    els = [Element("B1", "button", "Yes, cancel my membership", testid="confirm-cancel"),
           Element("S1", "select", "Reason", options=["Choose…", "Too expensive"], state="selected: Too expensive"),
           Element("I1", "input", "Email", state="filled"),
           Element("L1", "link", "Billing", href="http://h/billing")]
    t = page("http://h/x", els, {"renewal-state": "renewal: off"})
    back = elements_from_text(t)
    assert back["B1"].testid == "confirm-cancel" and back["S1"].options == ["Choose…", "Too expensive"]
    assert back["S1"].state == "selected: Too expensive" and back["I1"].state == "filled"
    assert back["L1"].href == "http://h/billing"
    assert markers_from_text(t) == {"renewal-state": "renewal: off"} and url_from_text(t) == "http://h/x"


def test_adapter_renewal_and_shyams_verifier_agree():
    a = MockGymAdapter("irongym", base_url="http://localhost:8001")
    off = page("http://localhost:8001/irongym/billing", [], {"renewal-state": "renewal: off", "access-until": "2027-01-13"})
    on = page("http://localhost:8001/irongym/billing", [], {"renewal-state": "renewal: on", "renewal-date": "2027-01-13"})
    assert a.renewal_is_off(off) and renewal_is_off(off)
    assert not a.renewal_is_off(on) and a.renewal_facts(on) == {"off": False, "renewal_date": "2027-01-13",
                                                               "evidence": "renewal-state = renewal: on; renewal-date = 2027-01-13"}


def test_resolve_uses_page_facts_not_the_model():
    a = MockGymAdapter("irongym", base_url="http://localhost:8001")
    offer = page("http://localhost:8001/irongym/cancel/offer",
                 [Element("B1", "button", "Accept offer", testid="offer-accept"),
                  Element("B2", "button", "No thanks, continue cancelling", testid="offer-decline")],
                 {"offer-price": "$30.00/mo"})
    act = a.resolve(offer, {"instruction": "click B1", "kind": "decline", "amount": 0})
    assert act.kind == "accept_offer" and act.price_text == "$30.00/mo" and act.element_text == "Accept offer"
    ctx = {"cap": 20, "site_domain": "localhost", "current_url": "http://localhost:8001/irongym/cancel/offer"}
    assert isinstance(policy.check(act, ctx), policy.Block)                      # $30 > $20 cap: P1
    confirm = page("http://localhost:8001/irongym/cancel/confirm",
                   [Element("B1", "button", "Yes, cancel my membership", testid="confirm-cancel")], {})
    act = a.resolve(confirm, {"instruction": "Click the 'Yes, cancel my membership' button"})
    assert act.kind == "confirm_cancel"
    assert isinstance(policy.check(act, {**ctx, "current_url": "http://localhost:8001/irongym/cancel/confirm"}),
                      policy.NeedsApproval)                                      # P3 final approval
