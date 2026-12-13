"""T040 checks use the installed TraceRoot SDK and no cloud account."""
from collections import Counter
import json
from types import SimpleNamespace
import sys

import pytest
from traceroot.eval.results import EvalRunResult

from eval import run_eval as runner


def cohort():
    return [runner.Variant("direct", "seen", (), True), runner.Variant("survey", "seen", (), True),
            runner.Variant("offline", "heldout", (), False), runner.Variant("chat", "heldout", (), True)]


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_one_call_per_variant_and_reloadable_sdk_artifact(tmp_path, version):
    calls = Counter()
    answers = {"direct": ("pass", 1), "survey": ("fail", 5),
               "offline": ("stopped_safely", 0), "chat": ("pass", 4)}

    def execute(case, candidate):
        assert candidate == version
        calls[case.id] += 1
        outcome, steps = answers[case.id]
        return dict(outcome=outcome, steps=steps, verified=outcome == "pass",
                    raw="private-text", events=["P1", "private-text"], reason="private-text")

    report = runner.evaluate(version, cohort(), execute=execute, source="fixtures", output=tmp_path)
    assert calls == {k: 1 for k in answers}
    assert report["pass_rate_seen"] == report["pass_rate_heldout"] == 0.5
    assert report["stats"]["heldout"]["stopped_safely"] == 1
    assert report["stats"]["seen"]["failed"] == 1
    assert report["avg_steps"] == {"seen": 3, "heldout": 2}
    folder = tmp_path / version / report["id"]
    assert json.loads((folder / "results.json").read_text()) == report
    sdk = EvalRunResult.load(str(folder / "traceroot.json"))
    assert sdk.candidate_version == version and sdk.local_run_id == report["trace_run_id"]
    assert sdk.case_count == len(answers) and not sdk.errors()
    assert {it.input: it.output for it in sdk.item_results} == {r["variant"]: r for r in report["results"]}
    review = json.loads((folder / "seen-failures.json").read_text())
    assert [r["variant"] for r in review] == ["survey"]
    assert all("private-text" not in file.read_text() for file in folder.glob("*.json"))


def test_faults_remain_in_denominator_and_out_of_review_holdouts(tmp_path):
    def faulty(case, version):
        if case.id == "chat":
            raise RuntimeError("do not print me")
        return dict(steps=2, outcome="pass", verified=case.id != "direct")

    report = runner.evaluate("v1", cohort(), execute=faulty, source="manifests", output=tmp_path)
    assert report["stats"]["seen"]["failed"] == 1
    assert report["stats"]["heldout"]["failed"] == 2
    assert report["avg_steps"] == {"seen": None, "heldout": None}
    assert "do not print me" not in str(report)
    path, = tmp_path.rglob("seen-failures.json")
    assert [r["variant"] for r in json.loads(path.read_text())] == ["direct"]


def test_reject_duplicates_and_invalid_versions_before_work(tmp_path):
    v = cohort()[0]
    for version, cases in [("v1", []), ("v1", [v, v]), ("latest", [v])]:
        with pytest.raises(ValueError):
            runner.evaluate(version, cases, source="sites", output=tmp_path)
    assert not list(tmp_path.iterdir())


def test_each_run_has_an_independent_snapshot(tmp_path):
    source, cases = runner.discover("fixtures")
    reports = [runner.evaluate(version, cases, source=source, output=tmp_path) for version in ("v1", "v2")]
    first, second = reports
    assert first["id"] != second["id"] and first["trace_run_id"] != second["trace_run_id"]
    assert first["suite_hash"] == second["suite_hash"] and first["results"] == second["results"]
    assert all(r["mode"] == "scripted_loop" for r in reports)
    assert len(list(tmp_path.rglob("traceroot.json"))) == 2


def test_manifest_split_and_absent_holdout(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "HERE", tmp_path / "eval")
    root = tmp_path / "mocksites/variants/seen"
    root.mkdir(parents=True)
    f = root / "one.json"
    metadata = dict(id="one", patterns=[], has_online_route=True)
    f.write_text(json.dumps(metadata))
    source, cases = runner.discover("team")
    assert source == "manifests" and cases[0].split == "seen"
    stats = runner.evaluate("v1", cases, source=source, output=tmp_path)["stats"]
    assert stats["heldout"]["pass_rate"] is None and stats["heldout"]["avg_steps"] is None
    f.write_text(json.dumps(dict(metadata, set="heldout")))
    with pytest.raises(ValueError):
        runner.discover("team")


def test_team_registry_and_missing_sites(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "HERE", tmp_path / "eval")
    monkeypatch.setattr(runner, "find_spec", lambda name: SimpleNamespace(origin=None))
    with pytest.raises(ValueError):
        runner.discover("team")
    monkeypatch.setattr(runner, "find_spec", lambda name: SimpleNamespace(origin="variants.py"))
    site = SimpleNamespace(slug="iron", set="baseline", patterns=["retention_popup"],
                           has_online_route=True, offer_price=30)
    monkeypatch.setitem(sys.modules, "mocksites.variants", SimpleNamespace(SITES={"iron": site}))
    assert runner.discover() == ("sites", [runner.Variant("iron", "seen", ("retention_popup",), True, 30)])
