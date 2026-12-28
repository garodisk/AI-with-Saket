"""Fails if Git tracks a file that .gitignore says doesn't belong, such as one added by force."""

import subprocess
import sys


def main() -> int:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--ignored", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    private = [name for name in listed.split("\0") if name]
    for name in private:
        print(f"Private file tracked by Git: {name}. Remove it with: git rm --cached '{name}'")
    return 1 if private else 0


if __name__ == "__main__":
    sys.exit(main())
