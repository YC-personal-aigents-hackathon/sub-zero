from types import SimpleNamespace

from agent import deals, intent


def test_deal_questions_parse_as_deals_not_cancel():
    assert intent._rule_parse("Any deals for IronGym?").name == "deals"
    marketplace = intent._rule_parse("find me cheaper gym alternatives on groupon")
    assert marketplace.name == "deals" and marketplace.service is None
    assert intent._rule_parse("deals for IronGym on Groupon").service == "IronGym"
    classpass = intent._rule_parse("find me cheaper gym alternatives on ClassPass")
    assert classpass.name == "deals" and classpass.service is None
    assert intent._rule_parse("Any deals for IronGym on ClassPass").service == "IronGym"
    assert intent._rule_parse("Cancel IronGym").name == "cancel"


def test_find_passes_cap_and_returns_text(monkeypatch):
    monkeypatch.setenv("MODEL_LOOP", "m")
    seen = {}
    def create(**kw):
        seen.update(kw); return SimpleNamespace(output_text="Groupon - $17 - groupon.com")
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    assert deals.find("deals?", "IronGym", 40, 20, client=client) == "Groupon - $17 - groupon.com"
    assert seen["tools"] == [{"type": "web_search"}] and "cap: $20" in seen["input"]


def test_find_preserves_a_zero_spending_cap(monkeypatch):
    monkeypatch.setenv("MODEL_LOOP", "m")
    seen = {}
    def create(**kw):
        seen.update(kw); return SimpleNamespace(output_text="No deals found.")
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    deals.find("find deals", service="IronGym", cap=0, client=client)
    assert "User's spending cap: $0/mo" in seen["input"]


def test_find_hides_provider_errors(monkeypatch):
    monkeypatch.setenv("MODEL_LOOP", "m")
    def boom(**kw): raise RuntimeError("sk-secret in header")
    client = SimpleNamespace(responses=SimpleNamespace(create=boom))
    assert "sk-" not in deals.find("deals?", client=client)
