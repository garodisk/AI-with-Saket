"""Claude Code hook: runs `make quick` when a turn ends with uncommitted changes.

A failure is sent back once. Claude Code then sets stop_hook_active, so the next stop is allowed.
"""

import json
import os
import subprocess
import sys

REPORT_CHARACTERS = 8000


def main() -> int:
    call = json.load(sys.stdin)
    if call.get("stop_hook_active"):
        return 0
    project = os.environ.get("CLAUDE_PROJECT_DIR") or call["cwd"]
    changes = subprocess.run(
        ["git", "status", "--porcelain"], cwd=project, capture_output=True, text=True, check=False
    ).stdout
    if not changes.strip():
        return 0
    run = subprocess.run(
        ["make", "quick"], cwd=project, capture_output=True, text=True, check=False
    )
    if run.returncode != 0:
        report = (run.stdout + run.stderr)[-REPORT_CHARACTERS:]
        reason = f"`make quick` failed. Fix what it reports, then finish.\n\n{report}"
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
