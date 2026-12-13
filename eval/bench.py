"""Prepare a pinned Personal Agent Bench checkout and optionally run public trials.

From sub-zero, use `python -m eval.bench --source ../personal-agent-bench` for
offline setup. Omit --source to clone from TraceRoot. No Docker work by default.
"""

import argparse
import hashlib
import json
import re
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import uuid

from eval.bench_results import Arm, PUBLIC, require, save


UPSTREAM = "https://github.com/traceroot-ai/personal-agent-bench.git"
PIN = "bc9c84b33321985b94bbaec29bdab6544c9f7ae3"
AGENT = "e0b240ca11fef90be078e9ffd8ae5a00246dc57a"  # TraceRoot PR 5, before documentation-only commit
CHECKOUT = Path(__file__).resolve().parents[1] / ".bench/public"
SCOPES = ("harbor_ext/adapters/booking", "harbor_ext/adapters/subscriptions",
          "tests/test_booking_agent.py", "tests/test_subscription_agent.py", "tests/test_subscription_portal.py")


class SetupError(RuntimeError):
    """The local checkout or its inputs cannot be verified."""


def _git(repo, *args, data=None, **overrides):
    # Never inherit a caller's worktree/index override or echo credential-bearing
    # Git diagnostics. No hooks are needed to prepare a detached checkout.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1", **overrides)
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false", *args],
        cwd=repo, env=env, input=data, capture_output=True,
    )
    if result.returncode:
        raise SetupError(f"git {args[0]} failed. Check the source and pinned revision.")
    return result.stdout


def _agent_patch(repo):
    return _git(repo, "diff", "--no-ext-diff", "--no-textconv", "--full-index", PIN, AGENT, "--", *SCOPES)


def _verify(repo: Path, revision):
    git_dir = repo / ".git"
    if repo.is_symlink() or git_dir.is_symlink() or not git_dir.is_dir():
        raise SetupError("Expected a standalone benchmark checkout. Existing path left alone.")
    if _git(repo, "rev-parse", "HEAD").decode().strip() != revision:
        raise SetupError(f"Wrong benchmark revision. Expected {revision}.")
    if _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() != b"HEAD":
        raise SetupError("Expected a detached benchmark checkout.")
    if _git(repo, "diff", "--cached", "--name-only", "HEAD"):
        raise SetupError("Benchmark has staged changes.")

    patch = _agent_patch(repo)
    # Assemble the expected tree in a throwaway Git index. No resets, checkouts,
    # or attempts to reapply the patch in an existing user's working directory.
    with tempfile.TemporaryDirectory() as scratch:
        env = dict(GIT_INDEX_FILE=f"{scratch}/index", GIT_OBJECT_DIRECTORY=scratch,
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=str(git_dir / "objects"))
        _git(repo, "read-tree", revision, **env)
        _git(repo, "apply", "--cached", "-", data=patch, **env)
        if _git(repo, "ls-files", "--others", "--exclude-standard", "-z", **env):
            raise SetupError("Unexpected files in the benchmark checkout.")
        entries = _git(repo, "ls-files", "--stage", **env).decode().splitlines()
    # Check exact bytes, including files hidden by assume-unchanged or a filter.
    for entry in entries:
        mode, oid, _, name = entry.split(maxsplit=3)
        path = repo / name
        if path.resolve() != path or not path.is_file():
            raise SetupError(f"Missing or linked benchmark file {name}.")
        data = path.read_bytes()
        digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if digest != oid or bool(path.stat().st_mode & 0o100) != (mode == "100755"):
            raise SetupError(f"Benchmark file differs from expected bytes or mode: {name}.")


def setup(source: Path | None = None, target: Path = CHECKOUT, revision: str | None = None) -> Path:
    """Publish only a complete verified clone. Existing checkouts are read-only."""
    revision = PIN if revision is None else revision
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise SetupError("Expected a full upstream commit ID.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target = target.parent.resolve() / target.name
    if target.exists() or target.is_symlink():
        _verify(target, revision)
        return target
    if source is not None and not source.is_dir():
        raise SetupError("--source must be a local Git directory.")
    origin = str(source.resolve()) if source is not None else UPSTREAM
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        clone = Path(temp) / "bench"
        _git(temp, "clone", "--no-hardlinks", "--no-checkout", "--", origin, str(clone))
        _git(clone, "checkout", "--detach", revision)
        if source is None:
            _git(clone, "fetch", "--no-tags", "origin", "refs/pull/5/head")
        patch = _agent_patch(clone)
        _git(clone, "apply", "--check", "-", data=patch)
        _git(clone, "apply", "-", data=patch)
        _verify(clone, revision)
        if target.exists() or target.is_symlink():
            raise SetupError("Benchmark destination appeared during setup.")
        clone.rename(target)
    return target


def heldout_arms(repo, names, agent):
    """The original 14 visible tasks must never count toward the six new ones."""
    original = json.loads(_git(repo, "show", PIN + ":results/runs.json"))["visible_tasks"]
    require(len(set(names)) == len(names) == 6, "Expected six different organizer tasks")
    require(re.fullmatch(r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", agent),
            "Provide a reviewed Harbor module:Class for held-out tasks")
    for name in names:
        require(re.fullmatch("[a-z0-9][a-z0-9-]+", name) and name not in original
                and (repo / "tasks" / name / "task.toml").is_file(), "Missing or public task")
    return [Arm(name, name, agent, 1, "v2") for name in names]


def harbor_commands(arms=PUBLIC, harbor=None):
    batch = uuid.uuid4().hex[:12]
    command = [str(harbor.resolve())] if harbor else [
        "uv", "run", "--frozen", "--with", "harbor==0.27.0", "--with", "playwright==1.66.0", "harbor"]
    return [
        [*command, "run", "-p", "tasks", "-i", arm.task, "-a", arm.agent,
         "-k", str(arm.attempts), "-n", str(min(3, arm.attempts)), "-o", "jobs",
         "--job-name", f"subzero-{batch}-{arm.name}"]
        for arm in arms
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local Git repository containing both pinned revisions")
    parser.add_argument("--harbor", type=Path, help="Existing Harbor 0.27.0 executable")
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "results/harbor")
    parser.add_argument("--heldout", nargs=6, metavar="SLUG")
    parser.add_argument("--release", help="Full organizer commit SHA for the six held-out tasks")
    parser.add_argument("--agent", help="Held-out v2 Harbor adapter module:Class")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--commands", action="store_true", help="Print fresh Harbor commands")
    mode.add_argument("--run", action="store_true", help="Run jobs with Docker and record verified grades")
    mode.add_argument("--import-jobs", nargs="+", help="Reconcile completed job names inside this checkout")
    args = parser.parse_args(argv)
    try:
        if args.heldout:
            require(args.release and args.agent and args.release != PIN and
                    re.fullmatch("[a-f0-9]{40}", args.release), "Specify --release and --agent")
            revision, split = args.release, "heldout"
            repo = setup(args.source, CHECKOUT.parent / ("heldout-" + revision), revision)
            arms = heldout_arms(repo, args.heldout, args.agent)
        else:
            require(not args.release and not args.agent, "Public comparison uses fixed adapters")
            repo, arms, revision, split = setup(args.source), PUBLIC, PIN, "public"
        print(f"# Verified {repo.name} at {revision} with adapters from {AGENT}")
        if args.commands or args.run or args.import_jobs:
            require(not (repo / "jobs").is_symlink(), "Refusing a linked jobs directory")
            commands = harbor_commands(arms, args.harbor)
            names = args.import_jobs or [c[-1] for c in commands]
            require(len(names) == len(arms) and all(re.fullmatch(r"[a-zA-Z0-9][\w-]*", n) for n in names),
                    "Provide one job name per arm in order")
            jobs = [repo / "jobs" / name for name in names]
            if not args.import_jobs:
                print(f"cd {shlex.quote(str(repo))}")
                print('export PYTHONPATH="$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True')
                for job, command in zip(jobs, commands):
                    require(not job.exists() and not job.is_symlink(), "Job already exists")
                    print(shlex.join(command), flush=True)
                    if args.run:
                        env = dict(os.environ, PYTHONPATH=str(repo), LITELLM_LOCAL_MODEL_COST_MAP="True")
                        if subprocess.run(command, cwd=repo, env=env).returncode:
                            raise SetupError(f"Harbor failed for {job.name}. Inspect jobs/ for partial output.")
            if args.run or args.import_jobs:
                _verify(repo, revision)
                print(save(arms, jobs, args.output, split=split, revision=revision, adapter_revision=AGENT))
    except (OSError, SetupError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
