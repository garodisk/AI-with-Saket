"""Makes everything a place needs from the master: text, pages, numbered pictures, instructions."""

import base64
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape

from saket_os.drafts.book import Kind
from saket_os.drafts.writing import PLACEHOLDER
from saket_os.errors import OwnerError
from saket_os.markdown import as_html
from saket_os.newsletter.master import EMAIL, PICTURE, TITLE, for_place, heading_of, line_of
from saket_os.publishing.by_hand import as_page
from saket_os.settings import CONFIG
from saket_os.store import Store
from saket_os.visuals.book import Made, load_shelf, version_place
from saket_os.visuals.page import colours, with_fonts
from saket_os.visuals.plan import Visual
from saket_os.visuals.settings import VisualSettings

STYLE = CONFIG / "newsletter.css"
PLACES = {Kind.SUBSTACK: "substack", Kind.LINKEDIN_NEWSLETTER: "linkedin"}


@dataclass(frozen=True)
class Shown:
    """One numbered picture of the issue."""

    name: str  # of the visual
    file: str
    alt: str
    after: str  # the heading it stands under
    content: bytes
    made: Made


def pictures(store: Store, batch: str, parts: Mapping[str, str]) -> dict[str, Shown]:
    """The newest version of each visual that the master names, numbered in reading order."""
    shelf, found = load_shelf(store, batch), {}
    for part, text in parts.items():
        for alt, name in PICTURE.findall(text):
            if name in found:
                continue
            made = shelf.find(name)
            place = version_place(batch, name, made.latest.number)
            visual = Visual.model_validate_json(store.read(f"{place}/visual.json") or b"")
            content = store.read(f"{place}/page-1.png")
            if len(visual.pages) != 1 or content is None:
                raise OwnerError(f"{name} can't stand in a newsletter. Use a visual of one page")
            found[name] = Shown(
                name=name,
                file=f"images/{len(found) + 1}-{name}.png",
                alt=" ".join(re.sub(r"[\[\]]", " ", alt or visual.pages[0].alt_text).split()),
                after="" if part == TITLE else heading_of(text),
                content=content,
                made=made,
            )
    return found


def place_text(parts: Mapping[str, str], shown: Mapping[str, Shown], linkedin: bool) -> str:
    """Markdown for one place, with its pictures under their numbered names."""

    def numbered(found: re.Match[str]) -> str:
        picture = shown[found[2]]
        return f"![{picture.alt}]({picture.file})"

    text = "\n\n".join(for_place(parts, linkedin).values())
    return f"{PICTURE.sub(numbered, text)}\n"


def files_for(
    parts: Mapping[str, str], shown: Mapping[str, Shown], look: VisualSettings
) -> dict[str, bytes]:
    """Every file of the package except the master itself."""
    title, email = heading_of(parts.get(TITLE, "")), parts.get(EMAIL, "")
    if not title:
        raise OwnerError("The newsletter has no title. Put a line such as `# The title` back")
    files = {picture.file: picture.content for picture in shown.values()}
    texts = {}
    for kind, name in PLACES.items():
        texts[kind] = place_text(parts, shown, kind is Kind.LINKEDIN_NEWSLETTER)
        body = re.sub(r"\A# .+\n+", "", texts[kind])
        files[f"{name}.md"] = texts[kind].encode()
        files[f"{name}-paste.html"] = as_page(title, body).encode()
        preview = _preview(title, body, email if kind is Kind.SUBSTACK else "", shown, look)
        files[f"{name}-preview.html"] = preview.encode()
    files["email.md"] = f"# For the email\n\n{email}\n".encode()
    files["how-to-publish.md"] = how_to(title, email, texts, list(shown.values())).encode()
    return files


def _preview(
    title: str, body: str, email: str, shown: Mapping[str, Shown], look: VisualSettings
) -> str:
    """The issue as a reader sees it, in one file with its pictures and font inside."""
    data = {
        picture.file: f"data:image/png;base64,{base64.b64encode(picture.content).decode()}"
        for picture in shown.values()
    }

    def marked(line: str) -> str:
        return PLACEHOLDER.sub(lambda found: f"<mark>{found[0]}</mark>", line)

    head = ""
    if email:
        subject, preview = escape(line_of(email, "Subject")), escape(line_of(email, "Preview"))
        head = f"<aside><p><b>{subject}</b> <span>{preview}</span></p></aside>"
    text = as_html(body, lambda path: data.get(path, path), marked)
    page = f"{head}<main><h1>{escape(title)}</h1>{text}</main>"
    return with_fonts(page, title, f"{colours(look)}{STYLE.read_text()}")


def how_to(title: str, email: str, texts: Mapping[Kind, str], shown: Sequence[Shown]) -> str:
    """Steps for a person who puts the issue in place by hand."""
    waiting = any(PLACEHOLDER.search(text) for text in texts.values())
    parts = [f"# How to publish: {title}"]
    if waiting:
        parts.append(
            "**Not ready yet:** a place for your own words is still open. Tell the program what "
            "you think, or remove that part."
        )
    listed = []
    for number, picture in enumerate(shown, start=1):
        where = f'under "{picture.after}"' if picture.after else "at the top"
        listed.append(f"{number}. `{picture.file}`, {where}. Alt text: {picture.alt}")
    parts.append(
        "Nothing is sent by the program. Publishing is your step, after you approved the text."
    )
    for kind, name, where, steps in (
        (
            Kind.SUBSTACK,
            "substack",
            "Substack",
            [
                "On substack.com, choose Create, then Text post.",
                f"Title: {title}",
                f"Email subject, in the post's settings: {line_of(email, 'Subject')}",
                f"Subtitle, which is also the preview: {line_of(email, 'Preview')}",
            ],
        ),
        (
            Kind.LINKEDIN_NEWSLETTER,
            "linkedin",
            "LinkedIn",
            [
                "On linkedin.com, choose Write article, and your newsletter at the top.",
                f"Title: {title}",
            ],
        ),
    ):
        used = [picture for picture in shown if picture.file in texts[kind]]
        steps = [
            *steps,
            f"Open `{name}-paste.html` in a browser, select all, copy, and paste it as the text.",
        ]
        if used:
            steps += [
                "Where the text says [Picture 1 here], put that picture and delete the line. "
                "Paste its alt text from the list below.",
            ]
        steps.append(f"Compare it with `{name}-preview.html`. Then publish it yourself.")
        numbered = "\n".join(f"{n}. {step}" for n, step in enumerate(steps, start=1))
        parts.append(f"## {where}\n\n{numbered}")
    if shown:
        parts.append("## The pictures\n\n" + "\n".join(listed))
    return "\n\n".join(parts) + "\n"
