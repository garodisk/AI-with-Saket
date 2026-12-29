"""Copy that is ready to paste, for channels without automatic publishing."""

import itertools
import re
from html import escape

from saket_os.markdown import as_html
from saket_os.publishing.pictures import stored
from saket_os.publishing.posts import Post, approved_files
from saket_os.workspace import Workspace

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


def package(workspace: Workspace, post: Post) -> str:
    """One folder with everything to post by hand, also from a phone. Gives its place."""
    folder, public = f"publishing/{post.id}", post.public
    files = stored(workspace, post.files, approved_files(public))
    names = [name for name, _ in files]
    steps = [
        f"# How to post this on {public.service.value}",
        f"1. Start a post and add {'this document' if public.document_title else 'these pictures'}"
        f", in this order: {', '.join(names)}.",
        "2. Paste the words from `words.txt`.",
    ]
    if public.document_title:
        steps.append(f"3. Give the document this title: {public.document_title}")
    else:
        steps.append("3. Add the description of each picture from `alt-text.txt`.")
    steps.append(
        f"4. Afterwards: `uv run saket publish done {post.id} --url <its address> "
        "--mode production`. Then its results can be entered."
    )
    texts = {"words.txt": public.text, "how-to-post.md": "\n\n".join(steps)}
    if public.pictures:
        texts["alt-text.txt"] = "\n\n".join(
            f"{name}\n{picture.alt_text}"
            for name, picture in zip(names, public.pictures, strict=True)
        )
    for name, content in [*files, *((n, f"{text}\n".encode()) for n, text in texts.items())]:
        workspace.store.write(f"{folder}/{name}", content)
    return folder
