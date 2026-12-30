"""The documents a new person or agent starts from: their commands and links must work."""

import re
import shlex
from pathlib import Path

import pytest

from saket_os.cli import parser

GUIDES = [
    Path("README.md"),
    Path("AGENTS.md"),
    Path("docs/SETUP.md"),
    Path("docs/MIGRATION.md"),
    Path("docs/USER_GUIDE.md"),
]
DOCUMENTS = [Path("README.md"), Path("AGENTS.md"), *sorted(Path("docs").rglob("*.md"))]


def commands(path: Path) -> list[str]:
    found = re.findall(r"uv run saket ([^`\n]+)", path.read_text())
    return sorted({re.sub(r"\s+#.*$", "", command).strip() for command in found})


def test_every_command_in_the_guides_is_one_the_program_has() -> None:
    seen = 0
    for path in GUIDES:
        for command in commands(path):
            if command == "--help":
                continue
            try:
                parser().parse_args(shlex.split(command.replace("…", "x")))
            except SystemExit:
                pytest.fail(f"{path}: saket {command}")
            seen += 1
    assert seen > 40


def anchors(path: Path) -> set[str]:
    headings = re.findall(r"^#+ (.+)$", path.read_text(), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


@pytest.mark.parametrize("path", DOCUMENTS, ids=str)
def test_every_link_between_documents_leads_somewhere(path: Path) -> None:
    for target in re.findall(r"\]\((?!https?:)([^)\s]+)\)", path.read_text()):
        name, _, anchor = target.partition("#")
        file = path.parent / name if name else path
        assert file.exists(), target
        assert not anchor or anchor in anchors(file), target
