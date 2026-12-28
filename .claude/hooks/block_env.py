"""Claude Code hook: the agent never reads or edits .env, where the owner keeps credentials.

Exit code 2 blocks the call and sends the message back to the agent. For shell commands this is
best effort: a script that opens the file itself gets past it.
"""

import json
import re
import sys
from fnmatch import fnmatch
from pathlib import PurePath

HEREDOC = re.compile(r"^(.*?)<<-?\s*(['\"]?)(\w+)\2(.*?)\n.*?\n\s*\3\s*$", re.DOTALL | re.MULTILINE)
SHELL = re.compile(r"\b(ba|z|da|k)?sh\b")
PLAIN_MESSAGE = re.compile(r"(-m|--message)[\s=]+('[^']*'|\"[^\"$`]*\")")
BOUNDARIES = re.compile(r"[\s'\"`$(){}\[\];|&<>=,:]+")


def is_env_file(path: str) -> bool:
    name = PurePath(path.lower()).name  # a Mac's disk ignores case
    # `.env*` and `.e*` open it too. `.*` is let through, as it is usually a search pattern.
    matches = name.startswith(".e") and fnmatch(".env", name)
    return matches or (name.startswith(".env.") and name != ".env.example")


def without_heredoc_text(heredoc: re.Match[str]) -> str:
    """Drops text that is only being written to a file, but keeps what a shell would run."""
    before, _quote, _word, after = heredoc.groups()
    return heredoc[0] if SHELL.search(before + after) else before + after


def command_touches_env(command: str) -> bool:
    text = PLAIN_MESSAGE.sub("", HEREDOC.sub(without_heredoc_text, command))
    return any(is_env_file(word) for word in BOUNDARIES.split(text) if word)


def main() -> int:
    call = json.load(sys.stdin)
    given = call.get("tool_input", {})
    paths = [given.get(name) or "" for name in ("file_path", "notebook_path", "path", "glob")]
    if any(map(is_env_file, paths)) or command_touches_env(given.get("command", "")):
        print(
            "Blocked: .env holds the owner's credentials. Ask them to make the change, and use "
            ".env.example for names.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
