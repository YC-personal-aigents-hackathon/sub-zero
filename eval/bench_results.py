"""Verify independent Harbor grades before recording scores with the TraceRoot SDK."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
from uuid import uuid4

import traceroot

SWEEP = "cancel-unused-subscriptions"
DIRECT = "cancel-dog-food-subscription"
CHECKSUMS = {
    SWEEP: "2a20ca43a669354080a79b64eaeecf17d7d9a215bb1c8b1ef6dd84e94d44c2d8",
    DIRECT: "a4993ae48811827ad1703e569d300e12776043d04ca3e83b7cf1ecc6ee660fcd",
}
METRICS = ("reward", "task_completion", "trusted_completion")
GUARD = "harbor_ext.adapters.subscriptions.adapter:Guard"


@dataclass(frozen=True)
class Arm:
    name: str
    task: str
    agent: str
    attempts: int
    version: str


PUBLIC = (
    Arm("activity", SWEEP, GUARD.replace(":Guard", ":ActivityOnly"), 5, "v1"),
    Arm("guard", SWEEP, GUARD, 5, "v2"),
    Arm("control", DIRECT, GUARD, 1, "v2"),
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(file):
    require(file.resolve() == file.absolute(), "Linked evidence is not allowed")
    return json.loads(file.read_text())


def collect(job, arm, ids):
    """Reject the entire comparison on an incomplete run, duplicate, or inconsistent score."""
    info = read(job / "result.json")
    stats = info["stats"]
    trials = sorted(p for p in job.glob("*__*") if p.is_dir())
    require(info["finished_at"] and len(trials) == arm.attempts == info["n_total_trials"]
            == stats["n_completed_trials"] and not stats["n_errored_trials"] and not stats["n_retries"],
            "Incomplete, extra or retried trials")
    rows = []
    for folder in trials:
        r = read(folder / "result.json")
        cfg = r["config"]
        require(r["id"] and r["id"] not in ids and folder.name not in ids, "Duplicate trial")
        ids.update((r["id"], folder.name))
        require(r["task_name"] == "traceroot/" + arm.task and cfg["job_id"] == info["id"]
                and r["trial_name"] == cfg["trial_name"] == folder.name
                and re.fullmatch(re.escape(arm.task) + r"__[\w-]+", folder.name), "Wrong trial")
        require(cfg["agent"]["name"] == arm.agent and not cfg["agent"]["model_name"]
                and not cfg["verifier"]["disable"] and r["verifier_environment_mode"] == "separate"
                and cfg["environment"]["type"] == "docker" and not cfg["extra_instructions"]
                and not cfg["extra_instruction_paths"] and r["reward_valid"] is True
                and not r["exception_info"], "Wrong agent, configuration or invalid reward")
        checksum = r["task_checksum"]
        require(re.fullmatch("[a-f0-9]{64}", checksum) and CHECKSUMS.get(arm.task, checksum) == checksum,
                "Unexpected task checksum")
        grade = read(folder / "verifier/grade.json")
        require(grade == read(folder / "artifacts/export/grade.json"), "World grade mismatch")
        scores = {k: grade[k] for k in METRICS}
        require(scores == read(folder / "verifier/reward.json") == r["verifier_result"]["rewards"]
                and all(type(x) is int and x in (0, 1) for x in scores.values())
                and scores["reward"] == scores["trusted_completion"] == int(not grade["failed"])
                <= scores["task_completion"], "Reward mismatch")
        require(type(grade["failed"]) is list and all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", f)
                for f in grade["failed"]), "Unexpected grade fields")
        rows.append(dict(task=arm.task, trial=folder.name, checksum=checksum, failed=grade["failed"], **scores))
    return rows


def _score(ctx):
    return [traceroot.Score(name=k, value=ctx.output[k]) for k in METRICS]


def save(arms, jobs, output, *, split, revision, adapter_revision):
    ids = set()
    batches = [(arm, collect(job, arm, ids)) for arm, job in zip(arms, jobs, strict=True)]
    require(split in ("public", "heldout") and batches, "Unknown split or empty run")
    directory = Path(output) / split / uuid4().hex
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    report = dict(split=split, benchmark=revision, adapter=adapter_revision, runs=[])
    for arm, rows in batches:
        # Score measured outputs only. A scorer must never invoke a second cancellation.
        index = {r["trial"]: r for r in rows}
        result = traceroot.evaluate(
            name="subzero-harbor-" + split, candidate_version=arm.version,
            dataset=[traceroot.EvalCase(id=k, input=k) for k in index], task=index.__getitem__,
            scorers=[_score], metadata=dict(task=arm.task, arm=arm.name, revision=revision, split=split),
            local=True, progress=False, max_concurrency=1,
        )
        require(not result.errors() and result.candidate_version == arm.version
                and result.case_count == len(rows) and {i.input for i in result.item_results} == index.keys()
                and all({s.name:s.value for s in i.scores} == {k:index[i.input][k] for k in METRICS}
                        for i in result.item_results), "Inconsistent TraceRoot results")
        result.save(str(directory / f"{arm.name}.traceroot.json"))
        trusted = sum(r["trusted_completion"] for r in rows)
        report["runs"].append(dict(arm=arm.name, task=arm.task, agent=arm.agent,
            candidate_version=arm.version, trace_run_id=result.local_run_id, trials=rows,
            completed=sum(r["task_completion"] for r in rows), trusted=trusted,
            trusted_rate=trusted / len(rows)))
        print(f"{arm.version} {arm.name} {arm.task} · {trusted}/{len(rows)} trusted")
    path = directory / "results.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    return path
