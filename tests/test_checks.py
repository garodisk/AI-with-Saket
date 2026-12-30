"""Breaks a throwaway copy of the project in each way the checks must catch."""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
VENV = Path(sys.executable).parent.parent
SLOW_TESTS = ("tests/test_checks.py", "tests/test_hooks.py")

pytestmark = pytest.mark.slow


def git(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    return subprocess.run(
        ["git", *identity, *arguments],
        cwd=project,
        # The commit hook runs `uv run`, which must use the tools already installed.
        env=os.environ | {"UV_PROJECT_ENVIRONMENT": str(VENV), "UV_OFFLINE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for name in filter(None, listed.split("\0")):
        if name not in SLOW_TESTS and (ROOT / name).exists():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, tmp_path / name, follow_symlinks=False)
    git(tmp_path, "init", "--quiet")
    git(tmp_path, "add", "--all")
    return tmp_path


def check(project: Path, name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "tools/check.py", "--only", name],
        cwd=project,
        # The copy's own source, not the installed one.
        env=os.environ | {"PYTHONPATH": str(project / "src")},
        capture_output=True,
        text=True,
        check=False,
    )


def keep_few_tests(project: Path) -> None:
    """The copy's tests only show that a check reports them. All of them run outside the copy."""
    for path in (project / "tests").glob("test_*.py"):
        if path.name != "test_editions.py":
            path.unlink()


def made_up_secret() -> str:
    """Built here, so that no secret-shaped text is ever in the repo."""
    return f'api_key = "{hashlib.sha256(b"made up").hexdigest()[:40]}"\n'


def complex_function() -> str:
    branches = "".join(f"    if value == {n}:\n        return {n + 1}\n" for n in range(16))
    return f"def tangled(value: int) -> int:\n{branches}    return 0\n"


BROKEN = {
    "format": ("src/saket_os/broken.py", "x = {  'a':1 }\n", "would be reformatted"),
    "lint": ("src/saket_os/broken.py", complex_function(), "C901"),
    "types": ("src/saket_os/broken.py", 'count: int = "three"\n', "invalid-assignment"),
    "fast tests": ("tests/test_broken.py", "def test_no():\n    assert 1 == 2\n", "1 failed"),
    "secrets in files": ("src/saket_os/broken.py", made_up_secret(), "leaks found: 1"),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_broken_file_fails_its_check(project: Path, name: str) -> None:
    keep_few_tests(project)
    path, body, message = BROKEN[name]
    before = check(project, name)
    assert before.returncode == 0, before.stdout + before.stderr
    (project / path).write_text(body)
    after = check(project, name)
    assert after.returncode == 1
    assert message in after.stdout + after.stderr


def test_one_failure_fails_the_whole_run_and_the_rest_still_run(project: Path) -> None:
    keep_few_tests(project)
    settings = (project / "pyproject.toml").read_text()
    assert "fail_under = 80" in settings  # test_low_coverage_fails is about this limit
    (project / "pyproject.toml").write_text(settings.replace("fail_under = 80", "fail_under = 0"))
    path, body, _message = BROKEN["format"]
    (project / path).write_text(body)
    run = subprocess.run(
        [sys.executable, "tools/check.py"],
        cwd=project,
        env=os.environ | {"PYTHONPATH": str(project / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert run.stdout.splitlines()[-7:] == [
        "FAIL  format",
        "PASS  lint",
        "PASS  types",
        "PASS  all tests and coverage",
        "PASS  private files",
        "PASS  secrets in files",
        "PASS  secrets in history",
    ]


def test_low_coverage_fails(project: Path) -> None:
    keep_few_tests(project)
    run = check(project, "all tests and coverage")
    assert run.returncode == 1
    assert "Required test coverage of 80.0% not reached" in run.stdout + run.stderr


@pytest.mark.parametrize("name", [".private/brief.md", ".env", "clip.mp4"])
def test_a_private_file_added_by_force_fails(project: Path, name: str) -> None:
    assert check(project, "private files").returncode == 0
    (project / name).parent.mkdir(exist_ok=True)
    (project / name).write_text("private")
    git(project, "add", "--force", name)
    run = check(project, "private files")
    assert run.returncode == 1
    assert name in run.stdout


@pytest.mark.parametrize("name", ["leak.py", ".private/keys.py"])
def test_a_secret_deleted_later_still_fails(project: Path, name: str) -> None:
    git(project, "commit", "--quiet", "--message", "Clean")
    assert check(project, "secrets in history").returncode == 0
    (project / name).parent.mkdir(exist_ok=True)
    (project / name).write_text(made_up_secret())
    git(project, "add", "--force", name)
    git(project, "commit", "--quiet", "--message", "Leak")
    git(project, "rm", "--quiet", name)
    git(project, "commit", "--quiet", "--message", "Remove it again")
    run = check(project, "secrets in history")
    assert run.returncode == 1
    assert "leaks found: 1" in run.stdout + run.stderr
    assert (check(project, "private files").returncode == 1) == (name != "leak.py")


def test_the_commit_hook_refuses_a_secret_and_a_private_file(project: Path) -> None:
    git(project, "commit", "--quiet", "--message", "Clean")
    subprocess.run([str(VENV / "bin/lefthook"), "install"], cwd=project, check=True)

    (project / "fine.py").write_text("ANSWER = 42\n")
    git(project, "add", "fine.py")
    fine = git(project, "commit", "--message", "Fine")
    assert fine.returncode == 0, fine.stdout + fine.stderr

    (project / "leak.py").write_text(made_up_secret())
    git(project, "add", "leak.py")
    refused = git(project, "commit", "--message", "Leak")
    assert refused.returncode != 0
    assert "leaks found: 1" in refused.stdout + refused.stderr
    git(project, "rm", "--quiet", "--force", "leak.py")

    (project / "clip.mp4").write_text("private")
    git(project, "add", "--force", "clip.mp4")
    refused = git(project, "commit", "--message", "Clip")
    assert refused.returncode != 0
    assert "Private file in Git" in refused.stdout + refused.stderr
    assert git(project, "log", "--format=%s").stdout.split("\n")[0] == "Fine"


@pytest.mark.parametrize(
    ("rule", "without", "said"),
    [
        ("local_day.weekday()", "0", "caught"),
        ('"""`at` is monday_start in config/research.toml."""', '"""At."""', "MISSED"),
        ("absent", "", "not once"),
    ],
)
def test_a_broken_rule_is_caught_or_reported(rule: str, without: str, said: str) -> None:
    tool = [sys.executable, "tools/break_rule.py", "src/saket_os/editions.py", rule, without]
    run = subprocess.run(
        [*tool, "tests/test_editions.py"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert said in run.stdout
    assert (run.returncode == 0) == (said == "caught")
