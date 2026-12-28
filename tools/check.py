"""Runs the project's checks, all of them even after one fails, and lists what failed."""

import argparse
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(sys.executable).parent
SCAN_FILES = ["--config", "tools/gitleaks_files.toml", "--no-banner", "--redact"]


@dataclass(frozen=True)
class Check:
    name: str
    command: list[str]
    quick: bool


def tool(name: str, *arguments: str) -> list[str]:
    return [str(TOOLS / name), *arguments]


CHECKS = [
    Check("format", tool("ruff", "format", "--check", "."), quick=True),
    Check("lint", tool("ruff", "check", "."), quick=True),
    Check("types", tool("ty", "check"), quick=True),
    Check("fast tests", tool("pytest", "-m", "not slow"), quick=True),
    Check(
        "all tests and coverage",
        tool("pytest", "--cov", "-n", "auto", "--dist", "worksteal"),
        quick=False,
    ),
    Check("private files", [sys.executable, "tools/private_files.py"], quick=False),
    Check("secrets in files", ["gitleaks", "dir", ".", *SCAN_FILES], quick=False),
    Check("secrets in history", ["gitleaks", "git", ".", "--no-banner", "--redact"], quick=False),
]


def selected(quick: bool, only: str | None) -> list[Check]:
    if only:
        return [check for check in CHECKS if check.name == only]
    if quick:
        return [check for check in CHECKS if check.quick]
    return [check for check in CHECKS if check.name != "fast tests"]


def passes(check: Check) -> bool:
    """Runs one check and prints its whole output at once, so that checks can overlap."""
    try:
        run = subprocess.run(check.command, capture_output=True, text=True, check=False)
        output, passed = run.stdout + run.stderr, run.returncode == 0
    except FileNotFoundError:
        output, passed = f"{check.command[0]} is not installed\n", False
    print(f"\n=== {check.name}\n{output}", end="", flush=True)
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--only", choices=[check.name for check in CHECKS])
    options = parser.parse_args()

    started = time.monotonic()
    checks = selected(options.quick, options.only)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip([check.name for check in checks], pool.map(passes, checks), strict=True))
    print(f"\n=== Summary ({time.monotonic() - started:.1f}s)")
    for name, passed in results.items():
        print(f"{'PASS' if passed else 'FAIL'}  {name}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
