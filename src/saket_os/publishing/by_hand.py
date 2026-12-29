"""Copy that is ready to paste, for channels without automatic publishing."""

from html import escape

from saket_os.markdown import as_html
from saket_os.publishing.posts import Public


def as_page(public: Public) -> str:
    """A small web page. Copied from a browser, its headings and links survive the paste."""
    title = escape(public.title)
    return (
        f'<!doctype html>\n<html><head><meta charset="utf-8"><title>{title}</title></head>\n'
        f"<body>\n<h1>{title}</h1>\n{as_html(public.text)}\n</body></html>\n"
    )
