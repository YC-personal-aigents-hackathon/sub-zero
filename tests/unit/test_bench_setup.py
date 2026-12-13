"""Public benchmark setup tests. No network, Docker, or writes to the source."""

from pathlib import Path
import subprocess

import pytest

from eval import bench


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                                        "-c", "commit.gpgsign=false", *args], cwd=root, text=True).strip()

    git("init", "-q")
    (root / "README.md").write_text("public")
    (root / ".gitignore").write_text(".venv/\njobs/\n")
    git("add", ".")
    git("commit", "-qm", "fixture base")
    monkeypatch.setattr(bench, "PIN", git("rev-parse", "HEAD"))
    for name in ("harbor_ext/adapters/subscriptions/adapter.py", "harbor_ext/adapters/booking/session.py",
                 "tests/test_subscription_portal.py"):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("class ActivityOnly(Guard): pass\n")
    git("add", ".")
    git("commit", "-qm", "fixture agent")
    monkeypatch.setattr(bench, "AGENT", git("rev-parse", "HEAD"))
    return root


@pytest.fixture
def checkout(tmp_path, source):
    return bench.setup(source, target=tmp_path / "benchmark")


def test_verified_setup_is_repeatable_without_source(checkout):
    assert (checkout / ".git/HEAD").read_text().strip() == bench.PIN
    agent = checkout / "harbor_ext/adapters/subscriptions/adapter.py"
    assert "class ActivityOnly(Guard)" in agent.read_text()
    assert (checkout / "harbor_ext/adapters/booking/session.py").is_file()
    assert (checkout / "tests/test_subscription_portal.py").is_file()
    original = agent.stat()
    trace = checkout / ".venv/previous-run"
    trace.parent.mkdir()
    trace.write_text("keep me")
    assert bench.setup(target=checkout) == checkout
    assert agent.stat().st_mtime_ns == original.st_mtime_ns
    assert trace.read_text() == "keep me"


@pytest.mark.parametrize("name", [
    "harbor_ext/adapters/subscriptions/adapter.py", "README.md", "unexpected.py",
])
def test_local_changes_are_rejected_and_preserved(checkout, name):
    path = checkout / name
    path.write_bytes(b"my edits")
    with pytest.raises(bench.SetupError):
        bench.setup(target=checkout)
    assert path.read_bytes() == b"my edits"


def test_missing_adapter_is_not_restored_silently(checkout):
    path = checkout / "tests/test_subscription_portal.py"
    path.unlink()
    with pytest.raises(bench.SetupError, match="Missing"):
        bench.setup(target=checkout)
    assert not path.exists()


def test_wrong_pin_does_not_publish_or_repair_checkout(checkout, tmp_path, monkeypatch):
    head = (checkout / ".git/HEAD").read_bytes()
    monkeypatch.setattr(bench, "PIN", "0" * 40)
    with pytest.raises(bench.SetupError, match="Wrong benchmark revision"):
        bench.setup(target=checkout)
    assert (checkout / ".git/HEAD").read_bytes() == head
    target = tmp_path / "invalid"
    with pytest.raises(bench.SetupError, match="checkout"):
        bench.setup(checkout, target)
    assert not target.exists()


def test_absent_agent_commit_does_not_publish_checkout(source, tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "AGENT", "1" * 40)
    with pytest.raises(bench.SetupError, match="diff"):
        bench.setup(source, target=tmp_path / "bench")
    assert not (tmp_path / "bench").exists()


def test_refuse_unrelated_destination_and_symlinks(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "mine").write_bytes(b"preserve")
    link = tmp_path / "link"
    link.symlink_to(other, target_is_directory=True)
    for target in [other, link]:
        with pytest.raises(bench.SetupError, match="standalone"):
            bench.setup(target=target)
    assert link.is_symlink()
    assert (other / "mine").read_bytes() == b"preserve"


def test_public_harbor_arms_have_unique_output_paths():
    commands = bench.harbor_commands()
    names = [cmd[cmd.index("--job-name") + 1] for cmd in commands + bench.harbor_commands()]
    assert len(set(names)) == 6
    assert [
        (cmd[cmd.index("-i") + 1], cmd[cmd.index("-a") + 1].split(":")[-1],
         cmd[cmd.index("-k") + 1]) for cmd in commands
    ] == [
        ("cancel-unused-subscriptions", "ActivityOnly", "5"),
        ("cancel-unused-subscriptions", "Guard", "5"),
        ("cancel-dog-food-subscription", "Guard", "1"),
    ]


def test_commands_mode_never_runs_harbor(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bench, "setup", lambda source: tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected command"))
    bench.main(["--commands"])
    assert capsys.readouterr().out.count("harbor run") == 3


def test_execution_stops_at_failed_job(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "setup", lambda source: tmp_path)
    invocations = []

    def fail(command, cwd, env):
        assert cwd == tmp_path and env["PYTHONPATH"] == str(tmp_path)
        invocations.append(command)
        return subprocess.CompletedProcess(command, returncode=1)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(SystemExit) as error:
        bench.main(["--run"])
    assert error.value.code != 0
    assert len(invocations) == 1
