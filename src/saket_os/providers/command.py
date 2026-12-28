"""Runs a provider's own command-line tool in an empty folder, with one credential."""

import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from saket_os.credentials import Credential, child_environment
from saket_os.providers.base import ProviderError, TimedOutError


@dataclass(frozen=True)
class Finished:
    code: int
    output: str


Runner = Callable[[Sequence[str], str, Mapping[str, str], Path, float], Finished]


def run_command(
    command: Sequence[str], given: str, environment: Mapping[str, str], folder: Path, seconds: float
) -> Finished:
    name = command[0]
    try:
        done = subprocess.run(  # noqa: S603 - a fixed tool name, with no shell
            command,
            input=given,
            env=dict(environment),
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
    except FileNotFoundError:
        raise ProviderError(f"The {name} command isn't installed") from None
    except subprocess.TimeoutExpired:
        raise TimedOutError(f"{name} took longer than its time limit") from None
    return Finished(done.returncode, done.stdout)


@dataclass
class Workplace:
    """A throwaway home and working folder for one request."""

    credential: Credential
    environment: Mapping[str, str]
    runner: Runner = run_command

    def run(
        self, build: Callable[[Path], Sequence[str]], given: str, minutes: int
    ) -> tuple[Finished, dict[str, str]]:
        with tempfile.TemporaryDirectory(prefix="saket-") as name:
            home = Path(name)
            work = home / "work"
            work.mkdir()
            command = build(home)
            child = child_environment(self.credential, self.environment, home)
            finished = self.runner(command, given, child, work, minutes * 60)
            answers = {
                item.name: item.read_text() for item in home.glob("answer*") if item.is_file()
            }
            return finished, answers
