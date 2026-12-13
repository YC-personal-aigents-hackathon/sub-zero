"""Exercise public and prospective held-out paths using synthetic Harbor records."""
from dataclasses import replace
from pathlib import Path
import json

import pytest
from traceroot.eval.results import EvalRunResult

from eval import bench
from eval.bench_results import CHECKSUMS, GUARD, PUBLIC, collect, save


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data))


def fake_job(job, arm, ok):
    trial = job / f"{arm.task}__{arm.name}"
    scores = dict(task_completion=1, trusted_completion=int(ok), reward=int(ok))
    grade = dict(scores, failed=[] if ok else ["kept_used"])
    cfg = dict(job_id="test", trial_name=trial.name, agent=dict(name=arm.agent, model_name=None),
               verifier=dict(disable=False), environment=dict(type="docker"),
               extra_instructions=[], extra_instruction_paths=[])
    write(job / "result.json", dict(id="test", n_total_trials=1, finished_at="done",
          stats=dict(n_completed_trials=1, n_errored_trials=0, n_retries=0)))
    write(trial / "result.json", dict(id=arm.name, config=cfg, task_name="traceroot/" + arm.task,
          trial_name=trial.name, task_checksum=CHECKSUMS[arm.task], verifier_environment_mode="separate",
          reward_valid=True, exception_info=None, verifier_result=dict(rewards=scores)))
    write(trial / "verifier/grade.json", grade)
    write(trial / "artifacts/export/grade.json", grade)
    write(trial / "verifier/reward.json", scores)
    return trial


def test_public_exports_reopen_with_correct_versions(tmp_path):
    arms = [replace(a, attempts=1) for a in PUBLIC]
    jobs = [tmp_path / a.name for a in arms]
    for job, arm in zip(jobs, arms):
        fake_job(job, arm, arm.version == "v2")
    out = save(arms, jobs, tmp_path, split="public", revision=bench.PIN, adapter_revision=bench.AGENT)
    assert out.parent.parent.name == "public"
    result = json.loads(out.read_text())
    assert [r["trusted"] for r in result["runs"]] == [0, 1, 1]
    for arm in arms:
        sdk = EvalRunResult.load(str(out.parent / f"{arm.name}.traceroot.json"))
        assert sdk.candidate_version == arm.version and not sdk.errors()
        assert sdk.case_count == 1 and sdk.metadata["split"] == "public"


@pytest.mark.parametrize("change", ["checksum", "reward", "agent", "world", "retry", "duplicate"])
def test_unreconciled_jobs_are_not_scored(tmp_path, change):
    arm = PUBLIC[2]
    trial = fake_job(tmp_path, arm, True)
    result = json.loads((trial / "result.json").read_text())
    if change == "checksum":
        result["task_checksum"] = "0" * 64
    elif change == "agent":
        result["config"]["agent"]["name"] = PUBLIC[0].agent
    elif change == "reward":
        write(trial / "verifier/reward.json", {})
    elif change == "world":
        write(trial / "artifacts/export/grade.json", {})
    elif change == "retry":
        summary = json.loads((tmp_path / "result.json").read_text())
        summary["stats"]["n_retries"] = 1
        write(tmp_path / "result.json", summary)
    write(trial / "result.json", result)
    with pytest.raises(ValueError):
        collect(tmp_path, arm, {result["id"]} if change == "duplicate" else set())


def test_heldout_requires_six_distinct_nonpublic_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "_git", lambda *args: b'{"visible_tasks":["public"]}')
    names = [f"unseen-{i}" for i in range(6)]
    for name in ["public", *names]:
        write(tmp_path / "tasks" / name / "task.toml", {})
    assert len(bench.heldout_arms(tmp_path, names, GUARD)) == 6
    for bad in [names[1:], names[1:] + [names[2]], names[1:] + ["public"],
                names[1:] + ["missing"], names[1:] + ["../escape"]]:
        with pytest.raises(ValueError):
            bench.heldout_arms(tmp_path, bad, GUARD)


def test_checked_in_public_scores_match_trace_root():
    folder = Path(bench.__file__).parent / "results/public/owner-check"
    data = json.loads((folder / "results.json").read_text())
    assert data["split"] == "public" and data["benchmark"] == bench.PIN and data["adapter"] == bench.AGENT
    for arm, row in zip(PUBLIC, data["runs"], strict=True):
        result = EvalRunResult.load(str(folder / f"{arm.name}.traceroot.json"))
        assert result.local_run_id == row["trace_run_id"]
        assert not result.errors() and result.candidate_version == arm.version
        assert result.case_count == arm.attempts == len(row["trials"])
        assert row["trusted"] == sum(t["trusted_completion"] for t in row["trials"])
        assert {i.input: i.output for i in result.item_results} == {t["trial"]:t for t in row["trials"]}
        assert all(t["checksum"] == CHECKSUMS[arm.task] for t in row["trials"])
