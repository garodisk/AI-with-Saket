"""Fails if a file that .gitignore keeps out is in Git, now or anywhere in this branch's history.

A file that was added by force and deleted later is still public once it is pushed.
"""

import subprocess
import sys


def git(*arguments: str, given: str | None = None) -> str:
    run = subprocess.run(["git", *arguments], input=given, capture_output=True, text=True)
    if run.returncode not in (0, 1):  # check-ignore exits with 1 when nothing matches
        raise SystemExit(f"git {arguments[0]} failed: {run.stderr}")
    return run.stdout


def main() -> int:
    has_history = bool(git("rev-parse", "--verify", "--quiet", "HEAD"))
    past = (
        git("log", "--format=", "--name-only", "--diff-merges=separate", "-z", "HEAD")
        if has_history
        else ""
    )
    names = {name.strip() for name in (git("ls-files", "-z") + past).split("\0")} - {""}
    ignored = git("check-ignore", "--no-index", "-z", "--stdin", given="\0".join(sorted(names)))
    private = [name for name in ignored.split("\0") if name]
    for name in private:
        print(f"Private file in Git or its history: {name}. Take it out before pushing")
    return 1 if private else 0


if __name__ == "__main__":
    sys.exit(main())
