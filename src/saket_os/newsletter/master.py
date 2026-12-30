"""The two files the owner may edit: newsletter.md and my-take.md. Marks divide them into parts."""

import re
from collections.abc import Mapping, Sequence

from saket_os.errors import OwnerError

MARK = re.compile(r"^<!-- ([a-z0-9-]+)(?::[^\n]*)? -->[ \t]*$", re.MULTILINE)
PICTURE = re.compile(r"^!\[([^\]\n]*)\]\(([a-z]+-\d+)\)[ \t]*$", re.MULTILINE)
QUESTION = "Question:"
MY_TAKE = "**My take:** "
FOR_LINKEDIN = "-linkedin"

EMAIL, TITLE, OPENING, DEEP_DIVE = "email", "title", "opening", "deep-dive"
PERSPECTIVE, RECOMMENDED, CLOSING = "perspective", "recommended", "closing"
NOTES = {
    EMAIL: "for the email only",
    OPENING: "for Substack",
    f"{OPENING}{FOR_LINKEDIN}": "for LinkedIn",
    CLOSING: "for Substack",
    f"{CLOSING}{FOR_LINKEDIN}": "for LinkedIn",
}


def read_parts(content: str) -> dict[str, str]:
    """Each part's text, in order. What stands before the first mark is only a note."""
    pieces = MARK.split(content)
    names = pieces[1::2]
    if not names:
        raise OwnerError("The file has lost its marks, such as <!-- story-1 -->. Put them back")
    if len(set(names)) != len(names):
        raise OwnerError("Two parts of the file have the same mark. Give each its own")
    return {name: text.strip() for name, text in zip(names, pieces[2::2], strict=True)}


def as_file(parts: Mapping[str, str], before: str = "") -> str:
    marked = []
    for name, text in parts.items():
        note = f": {NOTES[name]}" if name in NOTES else ""
        marked.append(f"<!-- {name}{note} -->\n{text}".strip())
    return "\n\n".join(filter(None, [before, *marked])) + "\n"


def headed(heading: str, paragraphs: Sequence[str]) -> str:
    return "\n\n".join([f"## {heading}", *paragraphs])


def heading_of(text: str) -> str:
    found = re.search(r"^#{1,2} (.+)$", text, re.MULTILINE)
    return found[1].strip() if found else ""


def without_pictures(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", PICTURE.sub("", text)).strip()


def with_picture(text: str, visual: str) -> str:
    """After the first paragraph, or under the title. It replaces the part's own picture."""
    blocks = without_pictures(text).split("\n\n")
    at = 2 if blocks[0].startswith("## ") else 1
    return "\n\n".join([*blocks[:at], f"![]({visual})", *blocks[at:]])


def pictures_in(text: str) -> list[str]:
    return [found[2] for found in PICTURE.finditer(text)]


def line_of(text: str, label: str) -> str:
    found = re.search(rf"^{label}:[ \t]*(.*)$", text, re.MULTILINE)
    return found[1].strip() if found else ""


def for_place(parts: Mapping[str, str], linkedin: bool) -> dict[str, str]:
    """The parts one place gets, without the email and what is written for the other place."""
    chosen = {}
    for name, text in parts.items():
        other = f"{name}{FOR_LINKEDIN}" in parts if linkedin else name.endswith(FOR_LINKEDIN)
        if name != EMAIL and not other and text:
            chosen[name] = text
    return chosen


# What the owner thinks


def own_words(text: str) -> str:
    """Their words alone, without the heading and the questions that were there to help."""
    kept = [row for row in text.splitlines() if not row.startswith(("## ", QUESTION))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def paragraphs_of(words: str) -> list[tuple[str, bool]]:
    """Each paragraph, and whether it must stay word for word."""
    found = []
    for block in re.split(r"\n\s*\n", words):
        if block.strip():
            exact = all(row.startswith(">") for row in block.strip().splitlines())
            rows = [re.sub(r"^> ?", "", row) if exact else row for row in block.splitlines()]
            found.append(("\n".join(rows).strip(), exact))
    return found
