import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

HOOKS = Path(__file__).parent.parent / ".claude/hooks"


def run_hook(name: str, call: dict[str, Any], project: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOKS / name)],
        input=json.dumps(call),
        env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(project)},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "given",
    [
        {"file_path": "/project/.env"},
        {"file_path": ".env.local"},
        {"path": ".env"},
        {"pattern": "KEY", "glob": ".env*"},
        {"command": "cat .e*"},
        {"command": "cat .env"},
        {"command": "cat ./.env | head -1"},
        {"command": "echo KEY=1 >> .env"},
        {"command": "echo KEY=1 >.env"},
        {"command": "cp .env.example .env"},
        {"command": "sort --output=.env names"},
        {"command": "cat <<EOF > .env\nKEY=1\nEOF"},
        {"command": "cat '.env"},
        {"command": 'echo "$(cat .env)"'},
        {"command": "bash -c 'cat .env'"},
        {"command": "echo `cat .env`"},
        {"command": "bash <<EOF\ncat .env\nEOF"},
        {"command": "echo ${#x}; cat .env"},
        {"command": "cat .ENV"},
        {"command": 'git commit -m "$(cat .env)"'},
    ],
)
def test_env_is_blocked(given: dict[str, str], tmp_path: Path) -> None:
    run = run_hook("block_env.py", {"tool_input": given}, tmp_path)
    assert run.returncode == 2
    assert ".env.example" in run.stderr


@pytest.mark.parametrize(
    "given",
    [
        {"file_path": "/project/.env.example"},
        {"file_path": "/project/src/environment.py"},
        {"command": "cat .env.example"},
        {"command": "git commit -m 'Block edits to .env files'"},
        {"command": "cat <<'EOF' > notes.md\nNever edit .env here\nEOF"},
        {"command": "make setup"},
        {"command": "ls *"},
        {"command": 'git commit -m "Block .env edits" && git push'},
        {"command": "echo .environment"},
        {"command": "sed 's/.*=//' names"},
        {"command": "find . -not -path '*/.*'"},
        {"pattern": "KEY", "glob": "*.py"},
    ],
)
def test_everything_else_is_allowed(given: dict[str, str], tmp_path: Path) -> None:
    assert run_hook("block_env.py", {"tool_input": given}, tmp_path).returncode == 0


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A repo whose `make quick` always fails."""
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / "Makefile").write_text("quick:\n\t@echo the reason it failed && exit 1\n")
    return tmp_path


def test_a_failure_is_sent_back_once(project: Path) -> None:
    first = run_hook("check_on_stop.py", {"stop_hook_active": False}, project)
    answer = json.loads(first.stdout)
    assert answer["decision"] == "block"
    assert "the reason it failed" in answer["reason"]

    second = run_hook("check_on_stop.py", {"stop_hook_active": True}, project)
    assert (second.returncode, second.stdout) == (0, "")


def test_nothing_runs_without_changes(project: Path) -> None:
    (project / "Makefile").unlink()
    run = run_hook("check_on_stop.py", {"stop_hook_active": False}, project)
    assert (run.returncode, run.stdout) == (0, "")


def test_passing_checks_let_the_turn_end(project: Path) -> None:
    (project / "Makefile").write_text("quick:\n\t@true\n")
    run = run_hook("check_on_stop.py", {"stop_hook_active": False}, project)
    assert (run.returncode, run.stdout) == (0, "")


# What Claude Code asks the owner about. Its rules use `*` for any text.


def is_asked(command: str) -> bool:
    rules = json.loads((HOOKS.parent / "settings.json").read_text())["permissions"]["ask"]
    patterns = [rule.removeprefix("Bash(").removesuffix(")") for rule in rules]
    return any(re.fullmatch(re.escape(p).replace(r"\*", ".*"), command) for p in patterns)


@pytest.mark.parametrize(
    "command",
    [
        "uv run saket video avatar script-1 --approve-credits 15",
        "uv run saket video avatar script-1 --approve-credits 15 --mode dry-run",
        "uv run saket video avatar script-1 --mode production --approve-credits=15",
        "uv run saket video avatar --approve-usd 2 script-1 --mode production",
        "uv run saket publish approve x-1 --code 12345678 --mode production",
        "uv run saket publish send --mode=production x-1",
        "uv run saket cloud start publish send x-1 --code 12345678",
        "uv run saket research refresh x --paid --mode production",
        "uv run saket research x --searches 5 --mode dry-run",
        "uv run saket research to-drive 2026-12-28",
        "uv run saket newsletter to-drive 2026-12-28",
        "git push origin main",
        "git push origin dev:main",
        "git push --force origin HEAD:refs/heads/main",
        "git merge dev",
        "gh pr merge 12",
    ],
)
def test_spending_publishing_and_main_are_asked_about(command: str) -> None:
    assert is_asked(command)


@pytest.mark.parametrize(
    "command",
    [
        "uv run saket video avatar script-1 --mode production",
        "uv run saket video avatar --choices",
        "uv run saket publish list --mode production",
        "uv run saket research refresh x --mode production",
        "uv run saket research x --mode production",
        "uv run saket cloud start newsletter show",
        "git push origin dev",
        "make check",
    ],
)
def test_ordinary_work_is_not_asked_about(command: str) -> None:
    assert not is_asked(command)
