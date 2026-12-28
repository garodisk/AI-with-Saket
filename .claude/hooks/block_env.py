"""Claude Code hook: the agent never reads or edits .env, where the owner keeps credentials.

Exit code 2 blocks the call and sends the message back to the agent. For shell commands this is
best effort: a script that opens the file itself gets past it.
"""

import json
import re
import shlex
import sys
from pathlib import PurePath

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1(.*?)\n.*?\n\s*\2\s*(?=\n|$)", re.DOTALL)
MENTION = re.compile(r"(?<![\w.])\.env(?!\.example\b)(?![\w-])")


def is_env_file(path: str) -> bool:
    name = PurePath(path).name
    return name == ".env" or (name.startswith(".env.") and name != ".env.example")


def command_touches_env(command: str) -> bool:
    # A heredoc's body is text being written, not a file being opened.
    without_text = HEREDOC.sub(r"\3", command)
    try:
        lexer = shlex.shlex(without_text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        return bool(MENTION.search(without_text))
    # `--file=.env` and `if=.env` name a file after the equals sign.
    return any(is_env_file(word) or is_env_file(word.rpartition("=")[2]) for word in words)


def main() -> int:
    call = json.load(sys.stdin)
    given = call.get("tool_input", {})
    path = given.get("file_path") or given.get("notebook_path") or given.get("path") or ""
    if is_env_file(path) or command_touches_env(given.get("command", "")):
        print(
            "Blocked: .env holds the owner's credentials. Ask them to make the change, and use "
            ".env.example for names.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
