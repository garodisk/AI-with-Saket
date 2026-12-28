"""Copy that is ready to paste, for channels without automatic publishing."""

import re
from html import escape

from saket_os.publishing.posts import Public

LINK = re.compile(r"\[([^\]]+)\]\((https://[^)\s]+)\)")


def as_page(public: Public) -> str:
    """A small web page. Copied from a browser, its headings and links survive the paste."""
    parts = []
    for block in re.split(r"\n{2,}", public.text.strip()):
        heading = re.match(r"(#{1,3}) (.+)", block)
        if heading:
            level = len(heading[1])
            parts.append(f"<h{level}>{_inline(heading[2])}</h{level}>")
        elif all(line.startswith("- ") for line in block.splitlines()):
            items = "".join(f"<li>{_inline(line[2:])}</li>" for line in block.splitlines())
            parts.append(f"<ul>{items}</ul>")
        else:
            parts.append(f"<p>{'<br>'.join(_inline(line) for line in block.splitlines())}</p>")
    title = escape(public.title)
    body = "\n".join(parts)
    return (
        f'<!doctype html>\n<html><head><meta charset="utf-8"><title>{title}</title></head>\n'
        f"<body>\n<h1>{title}</h1>\n{body}\n</body></html>\n"
    )


def _inline(text: str) -> str:
    result, end = "", 0
    for link in LINK.finditer(text):
        result += escape(text[end : link.start()])
        result += f'<a href="{escape(link[2])}">{escape(link[1])}</a>'
        end = link.end()
    return result + escape(text[end:])
