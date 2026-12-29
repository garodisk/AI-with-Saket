"""The private weekly PDF: everything from the edition's files, set for reading.

It reads the delivered files, so it also has what the owner changed in them.
"""

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from html import escape

from saket_os.asking import PROMPTS
from saket_os.editions import NEW_YORK
from saket_os.evidence import Source, SourceKind
from saket_os.markdown import as_html, inline
from saket_os.research.answers import Idea, Ideas
from saket_os.research.reading import Priority, ReadingList, in_order
from saket_os.research.versions import Manifest
from saket_os.research.writing import (
    CAROUSEL_IDEAS,
    COST_HEADING,
    COVERED_HEADING,
    CREATORS_HEADING,
    GAPS_HEADING,
    LIMITS_HEADING,
    Material,
)
from saket_os.visuals.page import colours, with_fonts
from saket_os.visuals.settings import VisualSettings

STYLE = PROMPTS.parent / "weekly-pdf.css"
TITLE = "This Week in AI"
ON_PLATFORMS = ("what people said on x", "posts on x", "how creators present", "more from youtube")
ONE_CITE = r"(?:<a [^>]*>[^<]*</a>|the tool's own notes|the tool&#x27;s own notes)"
CITES = re.compile(rf"\(({ONE_CITE}(?:; {ONE_CITE})*)\)")
CITED = re.compile(r"(<a [^>]*>)([^<]*?), s-[0-9a-f]{6,}((?:, [^<]*)?)</a>")
STORY = re.compile(r"^## \d+\. (.+)$", re.MULTILINE)
READ = {
    Priority.FIRST: "Read these first",
    Priority.NEXT: "Then these",
    Priority.LATER: "When there is time",
}
KINDS = {
    SourceKind.OFFICIAL: "Companies and projects",
    SourceKind.ORIGIN: "First sources that the news links to",
    SourceKind.RESEARCH: "Research",
    SourceKind.REPOSITORY: "Code and releases",
    SourceKind.NEWS: "News",
    SourceKind.COMMUNITY: "Writers and communities",
    SourceKind.WEB: "Found by web search",
    SourceKind.VIDEO: "YouTube",
    SourceKind.X_POST: "X",
    SourceKind.INSTAGRAM: "Instagram",
}


@dataclass(frozen=True)
class Highlight:
    title: str
    point: str  # one sentence, without its links


def pdf_name(edition: str) -> str:
    return f"this-week-in-ai-private-{edition}.pdf"


def in_words(edition: str) -> str:
    """The edition's date as people write it: December 28, 2026."""
    day = date.fromisoformat(edition[:10])
    return f"{day:%B} {day.day}, {day.year}"


def highlights(summary: str) -> list[Highlight]:
    """The numbered stories of the executive summary, with the first sentence of each."""
    parts = STORY.split(summary)[1:]
    found = []
    for title, body in zip(parts[::2], parts[1::2], strict=True):
        first = next((row for row in body.splitlines() if row.strip()), "")
        plain = re.sub(r" ?\((?:\[[^\n]*\]\([^)]*\)(?:; )?)+\)", "", first)
        plain = re.sub(r"^\*\*[^*]*\*\* *", "", plain).replace("**", "")
        sentence = re.match(r".+?[.!?](?=\s+[A-Z\u0900-\u097f]|$)", plain)
        found.append(Highlight(title.strip(), (sentence[0] if sentence else plain).strip()))
    return found


def _parts(report: str) -> list[tuple[str, str]]:
    """Every second-level heading of a file with what is under it."""
    pieces = re.split(r"^## (.+)$", report, flags=re.MULTILINE)
    return [(h.strip(), b.strip()) for h, b in zip(pieces[1::2], pieces[2::2], strict=True)]


def _without(text: str, *headings: str) -> str:
    """A file without its title and these parts, which have their own place in the PDF."""
    unwanted = {heading.removeprefix("## ") for heading in headings}
    kept = [f"## {name}\n\n{body}" for name, body in _parts(text) if name not in unwanted]
    top = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    top = re.sub(r"^# .+$", "", top, count=1, flags=re.MULTILINE).strip()
    return "\n\n".join([top, *kept]).strip()


def _cites(line: str) -> str:
    """Sources in small type, without the IDs that only the program needs."""
    line = CITED.sub(r"\1\2\3</a>", line)
    return CITES.sub(r'<span class="cites">\1</span>', line)


def _typeset(markdown: str, deeper: int = 0) -> str:
    return as_html(markdown, line=_cites, deeper=deeper)


@dataclass
class Weekly:
    """One PDF, as a web page that Chrome prints."""

    manifest: Manifest
    files: Mapping[str, str]
    material: Material  # with what came from the owner's bookmarks: this is private
    reading: ReadingList
    spent: Sequence[str]  # lines about money this month
    look: VisualSettings

    def page(self) -> str:
        parts = [
            ("briefing", "Executive briefing", self.briefing()),
            ("reading", "Your reading list", self.reading_list()),
            ("research", "The week in depth", self.research()),
            ("platforms", "On X, Instagram and YouTube", self.platforms()),
            ("trends", "Trends", _typeset(_without(self.files["trends.md"], GAPS_HEADING))),
            ("experiments", "Experiments to try", _typeset(_without(self.files["experiments.md"]))),
            ("learning", "Worth learning", _typeset(_without(self.files["learning.md"]))),
            ("ideas", "Content opportunities", self.ideas()),
            *self.carousels(),
            ("doubts", "Limits, gaps and cost", self.behind()),
            ("sources", "Every source", self.every_source()),
        ]
        contents = "".join(f'<li><a href="#{i}">{escape(name)}</a></li>' for i, name, _ in parts)
        body = "".join(
            f'<section id="{i}" class="{i}"><h1>{escape(name)}</h1>{html}</section>'
            for i, name, html in parts
        )
        style = colours(self.look) + STYLE.read_text()
        title = f"{TITLE}, {in_words(self.manifest.edition)}"
        return with_fonts(
            f"{self.cover()}<nav><h2>In this edition</h2><ol>{contents}</ol></nav>{body}",
            title,
            style,
        )

    def cover(self) -> str:
        m = self.manifest
        first, last = m.since.astimezone(NEW_YORK), m.until.astimezone(NEW_YORK)
        stories = "".join(
            f"<li><strong>{escape(h.title)}</strong><span>{escape(h.point)}</span></li>"
            for h in highlights(self.files["executive-summary.md"])[:5]
        )
        numbers = [(m.events, "stories"), (m.sources_read, "sources"), (m.claims, "checked claims")]
        counts = "".join(f"<div><b>{number}</b>{name}</div>" for number, name in numbers)
        return (
            '<header class="cover"><p class="who">Private edition</p>'
            f"<h1>{TITLE}</h1><p class='when'>{in_words(m.edition)}</p>"
            f"<p class='span'>{first:%A %B} {first.day} to {last:%A %B} {last.day}</p>"
            f'<ol class="top">{stories}</ol><div class="counts">{counts}</div>'
            f'<p class="version">{escape(self._version())}</p></header>'
        )

    def _version(self) -> str:
        m = self.manifest
        if not m.based_on:
            return f"Edition {m.edition}"
        looked = ", ".join(part.value for part in m.refreshed)
        return f"Edition {m.edition}. From {m.based_on}, with a new look at: {looked}"

    def briefing(self) -> str:
        return _typeset(_without(self.files["executive-summary.md"], GAPS_HEADING))

    def reading_list(self) -> str:
        parts: dict[Priority, list[str]] = defaultdict(list)
        for item in in_order(self.reading):
            source = self.material.sources.get(item.source_id)
            if source:
                parts[item.priority].append(
                    f"<li>{_link(source)}<span class='by'>{escape(source.publisher)}</span>"
                    f"<p>{escape(item.why)}</p></li>"
                )
        return "".join(
            f'<h2>{READ[priority]}</h2><ol class="reading-items">{"".join(items)}</ol>'
            for priority, items in parts.items()
        )

    def research(self) -> str:
        back = {LIMITS_HEADING, COVERED_HEADING, GAPS_HEADING, COST_HEADING}
        named = [f"## {n}" for n, _ in _parts(self.files["research.md"]) if _on_platform(n)]
        return _typeset(_without(self.files["research.md"], *back, *named))

    def platforms(self) -> str:
        parts = [(n, b) for n, b in _parts(self.files["research.md"]) if _on_platform(n)]
        html = "".join(_typeset(f"## {name}\n\n{body}") for name, body in parts)
        if not any("X" in name.split() for name, _ in parts):
            html += self._said(SourceKind.X_POST, "Posts on X that this edition cites")
        if CREATORS_HEADING.removeprefix("## ") not in dict(parts):
            html += "<h2>Instagram</h2><p>No report about Instagram reached this edition.</p>"
        return html + self._said(SourceKind.VIDEO, "YouTube videos that were watched")

    def _said(self, kind: SourceKind, title: str) -> str:
        rows = []
        for source in (s for s in self.material.used if s.kind is kind):
            claims = [c.text for c in self.material.claims.values() if c.source_id == source.id]
            listed = "".join(f"<li>{escape(text)}</li>" for text in claims[:4])
            by = f"<span class='by'>{escape(source.publisher)}</span>"
            rows.append(f"<h3>{_link(source)}{by}</h3><ul>{listed}</ul>")
        return f"<h2>{title}</h2>{''.join(rows) or '<p>None this time.</p>'}"

    def ideas(self) -> str:
        found = Ideas.model_validate_json(self.files["ideas.json"])
        picks = "".join(
            f"<li><strong>{escape(pick.title)}</strong><p>{escape(pick.why)}</p></li>"
            for pick in found.shortlist
        )
        every = "".join(_idea(n, idea) for n, idea in enumerate(found.ideas, start=1))
        best = f'<h2>The strongest</h2><ol class="reading-items">{picks}</ol>' if picks else ""
        why = f"<p>{escape(found.reason_for_shortfall)}</p>" if found.reason_for_shortfall else ""
        return f"{best}<h2>All {len(found.ideas)}, by their number</h2>{why}{every}"

    def carousels(self) -> list[tuple[str, str, str]]:
        """Editions from before there were any have no such part."""
        text = self.files.get(CAROUSEL_IDEAS, "")
        return [("carousels", "Stories for carousels", _typeset(_without(text)))] if text else []

    def behind(self) -> str:
        parts = dict(_parts(self.files["research.md"]))
        html = ""
        for heading in (COST_HEADING, COVERED_HEADING, GAPS_HEADING, LIMITS_HEADING):
            name = heading.removeprefix("## ")
            text = parts.get(name, "")
            if heading == COST_HEADING:
                text += "\n\n" + "\n".join(f"- {line}" for line in self.spent)
            small = ' class="small"' if heading == LIMITS_HEADING else ""
            html += f"<div{small}>{_typeset(f'{heading}\n\n{text.strip()}')}</div>"
        return html

    def every_source(self) -> str:
        groups: dict[SourceKind, list[Source]] = defaultdict(list)
        for source in self.material.used:
            groups[source.kind].append(source)
        html = ""
        for kind, title in KINDS.items():
            rows = "".join(
                f"<li>{_link(s)}<span class='by'>{escape(s.publisher)}</span></li>"
                for s in sorted(groups[kind], key=lambda s: s.publisher.casefold())
            )
            html += f"<h3>{title}</h3><ul>{rows}</ul>" if rows else ""
        return f'<div class="small">{html}</div>'


def _on_platform(heading: str) -> bool:
    return re.sub(r"^Added on [\d-]+: ", "", heading).casefold().startswith(ON_PLATFORMS)


def _link(source: Source) -> str:
    title = " ".join((source.title or source.url or source.publisher).split())
    title = title if len(title) <= 140 else f"{title[:138].rstrip()}…"
    if not source.url.startswith("https://"):
        return escape(title)
    return f'<a href="{escape(source.url)}">{escape(title)}</a>'


def _idea(number: int, idea: Idea) -> str:
    about = (idea.format, idea.audience, idea.language, f"{idea.effort.value} effort")
    tags = " · ".join(str(getattr(value, "value", value)).replace("_", " ") for value in about)
    return (
        f'<article class="idea"><h3><span>{number}</span>{escape(idea.title)}</h3>'
        f"<p class='tags'>{escape(tags)}. {escape(idea.shelf_life)}</p>"
        f"<p>{escape(idea.outcome)}</p><p><b>Angle:</b> {inline(idea.angle)}</p>"
        f"<p><b>Show:</b> {inline(idea.proof)}</p></article>"
    )
