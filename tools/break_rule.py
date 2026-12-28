"""Breaks one rule in a throwaway copy and says whether the tests notice.

uv run python tools/break_rule.py src/saket_os/x.py "if late:" "if False:" tests/test_x.py
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
NEEDED = ("src", "tests", "config", "docs", ".github", "pyproject.toml", "README.md", "AGENTS.md")


def main() -> int:
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("file", help="the file that holds the rule")
    options.add_argument("old", help="the exact text to replace. It must be there once")
    options.add_argument("new")
    options.add_argument("tests", nargs="+")
    given = options.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for name in NEEDED:
            place = ROOT / name
            (shutil.copytree if place.is_dir() else shutil.copy2)(place, copy / name)
        text = (copy / given.file).read_text()
        if text.count(given.old) != 1:
            print(f"The text is there {text.count(given.old)} times, not once")
            return 2
        (copy / given.file).write_text(text.replace(given.old, given.new))
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-p", "no:cacheprovider", *given.tests],
            cwd=copy,
            env=os.environ | {"PYTHONPATH": str(copy / "src")},
            capture_output=True,
            text=True,
            check=False,
        )
    if run.returncode == 1:  # pytest's code for "some tests failed"
        print("caught")
        return 0
    print("MISSED: the tests pass without this rule" if run.returncode == 0 else run.stdout)
    return 1


if __name__ == "__main__":
    sys.exit(main())
