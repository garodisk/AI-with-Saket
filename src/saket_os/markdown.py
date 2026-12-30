"""Our own Markdown files as HTML. It knows only what our files use, and escapes the rest."""

import re
from collections.abc import Callable
from html import escape

LINK = re.compile(r"(!?)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\((https://[^)\s]+|[A-Za-z0-9][\w./-]*)\)")
STYLES = (
    (re.compile(r"\*\*(.+?)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])"), r"<em>\1</em>"),
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
)
HEADING = re.compile(r"(#{1,6}) +(.+)")
NUMBERED = re.compile(r"\d+\. +")
Address = Callable[[str], str]


def inline(text: str, picture: Address = lambda path: path) -> str:
    """Links, bold, italic and code. Only https links and our own pictures become real ones."""
    result, end = "", 0
    for link in LINK.finditer(text):
        before, (mark, label, target) = text[end : link.start()], link.groups()
        web = target.startswith("https://")
        result += _styled(before)
        if mark and not web:
            result += f'<img src="{escape(picture(target))}" alt="{escape(label)}">'
        elif web and not mark:
            result += f'<a href="{escape(target)}">{_styled(label)}</a>'
        else:  # a picture from the web would load from a stranger's computer
            result += _styled(link[0])
        end = link.end()
    return result + _styled(text[end:])


def _styled(text: str) -> str:
    text = escape(text)
    for pattern, tag in STYLES:
        text = pattern.sub(tag, text)
    return text


def as_html(
    markdown: str,
    picture: Address = lambda path: path,
    line: Callable[[str], str] = lambda text: text,
    deeper: int = 0,
) -> str:
    """Every block of the text. `line` may change a finished line, `deeper` lowers headings."""

    def one(text: str) -> str:
        return line(inline(text, picture))

    parts = []
    for block in _blocks(markdown):
        first = block[0]
        if heading := HEADING.fullmatch(first):
            level = min(6, len(heading[1]) + deeper)
            parts.append(f"<h{level}>{one(heading[2])}</h{level}>")
        elif first.startswith("- "):
            items = "".join(f"<li>{one(row[2:])}</li>" for row in block)
            parts.append(f"<ul>{items}</ul>")
        elif NUMBERED.match(first):
            items = "".join(f"<li>{one(NUMBERED.sub('', row, count=1))}</li>" for row in block)
            parts.append(f"<ol>{items}</ol>")
        elif first.startswith("> "):
            parts.append(f"<blockquote>{'<br>'.join(one(r[2:]) for r in block)}</blockquote>")
        elif first.startswith("|"):
            parts.append(_table(block, one))
        elif re.fullmatch(r"-{3,}", first):
            parts.append("<hr>")
        elif re.fullmatch(r"!\[[^\n]*\]\([^\n]*\)", first) and len(block) == 1:
            parts.append(f"<figure>{one(first)}</figure>")
        else:
            parts.append(f"<p>{'<br>'.join(one(row) for row in block)}</p>")
    return "\n".join(parts)


def _kind(row: str) -> str:
    if HEADING.fullmatch(row):
        return "heading"
    if NUMBERED.match(row):
        return "numbered"
    return {"- ": "list", "> ": "quote"}.get(row[:2], "table" if row.startswith("|") else "text")


def _blocks(markdown: str) -> list[list[str]]:
    """Lines that belong together: until an empty line, or until the kind of line changes."""
    blocks: list[list[str]] = []
    before = ""
    for row in (row.rstrip() for row in markdown.splitlines()):
        kind = _kind(row) if row.strip() else ""
        if kind and kind == before and kind != "heading":
            blocks[-1].append(row)
        elif kind:
            blocks.append([row])
        before = kind
    return blocks


def _table(rows: list[str], one: Callable[[str], str]) -> str:
    cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in rows]
    head, body = cells[0], [row for row in cells[1:] if not re.fullmatch(r"[-: ]*", "".join(row))]
    top = "".join(f"<th>{one(cell)}</th>" for cell in head)
    lines = "".join(f"<tr>{''.join(f'<td>{one(c)}</td>' for c in row)}</tr>" for row in body)
    return f"<table><thead><tr>{top}</tr></thead><tbody>{lines}</tbody></table>"
