"""Copy that is ready to paste, for channels without automatic publishing."""

import itertools
import re
from html import escape

from saket_os.markdown import as_html

PICTURE = re.compile(r"<img [^>]*>")


def as_page(title: str, text: str) -> str:
    """A small web page. Copied from a browser, its headings and links survive the paste.

    A pasted picture may stay behind, so the page says which file belongs in its place.
    """
    title, count = escape(title), itertools.count(1)
    body = PICTURE.sub(
        lambda _found: f"<strong>[Picture {next(count)} here]</strong>", as_html(text)
    )
    return (
        f'<!doctype html>\n<html><head><meta charset="utf-8"><title>{title}</title></head>\n'
        f"<body>\n<h1>{title}</h1>\n{body}\n</body></html>\n"
    )
