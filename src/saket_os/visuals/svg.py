"""Draws pages as SVG. Every text is measured first, so nothing runs out of its place."""

import base64
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cache
from html import escape
from pathlib import Path

from PIL import ImageFont

from saket_os.visuals.plan import Arrow, Item, Layout, Page, Visual
from saket_os.visuals.settings import Colours, VisualSettings

FONTS = Path(__file__).parent / "fonts"
LATIN, HINDI = "IBMPlexSans", "IBMPlexSansDevanagari"
STYLES = {"regular": "Regular", "semibold": "SemiBold", "bold": "Bold"}
WEIGHTS = {"regular": 400, "semibold": 600, "bold": 700}
DEVANAGARI = re.compile(r"[\u0900-\u097f]")
FAMILY = "'IBM Plex Sans', 'IBM Plex Sans Devanagari', Arial, sans-serif"
LINE = 1.28  # the height of a line, for each unit of size
MARGIN = 84
FOOT = 132  # kept free at the bottom for the line, the name and the source
HEAD = 150
BAR = 24  # a thicker bar says nothing more
DARK = {Layout.COVER, Layout.CLOSING}


@cache
def _measure(family: str, font: str) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"{family}-{STYLES[font]}.ttf"), 100)


def width_of(text: str, font: str, size: float) -> float:
    family = HINDI if DEVANAGARI.search(text) else LATIN
    return _measure(family, font).getlength(text) * size / 100


def wrapped(text: str, font: str, size: float, width: float) -> list[str]:
    lines = []
    for paragraph in text.strip().splitlines():
        line = ""
        for word in paragraph.split():
            longer = f"{line} {word}".strip()
            if line and width_of(longer, font, size) > width:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return lines


def balanced(lines: list[str], font: str, size: float, width: float) -> list[str]:
    """The same words in as many lines, but without one short word left alone at the end."""
    text, best = " ".join(lines), lines
    while len(best) > 1:
        width *= 0.97
        tighter = wrapped(text, font, size, width)
        if len(tighter) > len(lines) or any(width_of(x, font, size) > width for x in tighter):
            break
        best = tighter
    return best


@dataclass
class Canvas:
    width: int
    height: int
    colours: Colours
    parts: list[str] = field(default_factory=list)
    crowded: list[str] = field(default_factory=list)  # texts that don't fit, even when small
    smallest: float = 0  # no text is made smaller than this
    places: list[tuple[float, float, float, float, str]] = field(default_factory=list)

    def rect(
        self, x: float, y: float, w: float, h: float, fill: str, r: float = 0, stroke: str = ""
    ) -> None:
        edge = f' stroke="{stroke}" stroke-width="2"' if stroke else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
            f'fill="{fill}"{edge}/>'
        )

    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: str, w: float = 2) -> None:
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" '
            f'stroke-width="{w}" stroke-linecap="round"/>'
        )

    def dot(self, x: float, y: float, r: float, fill: str, ring: str = "") -> None:
        edge = f' stroke="{ring}" stroke-width="3"' if ring else ""
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}"{edge}/>')

    def path(self, d: str, stroke: str, arrow: bool = False) -> None:
        end = ' marker-end="url(#arrow)"' if arrow else ""
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="3" '
            f'stroke-linejoin="round"{end}/>'
        )

    def taken(self, x: float, y: float, w: float, h: float, text: str) -> None:
        self.places.append((x, y, x + w, y + h, text))

    def misplaced(self) -> list[str]:
        """Texts that leave the page or stand on each other."""
        found = [
            f"{text[:40]!r} leaves the page"
            for x, y, right, below, text in self.places
            if x < 0 or y < 0 or right > self.width + 1 or below > self.height + 1
        ]
        for n, one in enumerate(self.places):
            for other in self.places[n + 1 :]:
                wide = min(one[2], other[2]) - max(one[0], other[0])
                tall = min(one[3], other[3]) - max(one[1], other[1])
                if wide > 2 and tall > 2:
                    found.append(f"{one[4][:30]!r} and {other[4][:30]!r} stand on each other")
        return found

    def lines(
        self,
        x: float,
        top: float,
        lines: Sequence[str],
        font: str,
        size: float,
        fill: str,
        anchor: str = "start",
    ) -> float:
        """Writes the lines and gives the place below them."""
        spans = "".join(
            f'<tspan x="{x:.1f}" y="{top + size * (LINE * n + 0.96):.1f}">{escape(line)}</tspan>'
            for n, line in enumerate(lines)
        )
        for n, line in enumerate(lines):
            wide = width_of(line, font, size)
            left = x - {"start": 0, "middle": wide / 2, "end": wide}[anchor]
            self.taken(left, top + size * (LINE * n + 0.22), wide, size * 0.98, line)
        self.parts.append(
            f'<text font-family="{FAMILY}" font-weight="{WEIGHTS[font]}" '
            f'font-size="{size:.1f}" fill="{fill}" text-anchor="{anchor}">{spans}</text>'
        )
        return top + size * LINE * len(lines)

    def tag(self, x: float, y: float, label: str, turned: bool) -> None:
        """A small label on a line, with the line hidden behind it."""
        half = width_of(label, "regular", 23) / 2 + 8
        x = x if turned else min(x, self.width - half - 12)
        if turned:
            self.parts.append(f'<g transform="rotate(90 {x:.1f} {y:.1f})">')
        self.rect(x - half, y - 17, 2 * half, 34, self.colours.page, 6)
        self.lines(x, y - 15, [label], "regular", 23, self.colours.soft, "middle")
        if turned:
            self.places.pop()  # it was noted as if it weren't turned
            self.parts.append("</g>")

    def fit(
        self,
        text: str,
        font: str,
        width: float,
        height: float,
        size: float,
        least: float,
        line: float = LINE,
    ) -> tuple[float, list[str]]:
        """The largest size up to `size` at which the text fits in its place."""
        least = min(size, max(least, self.smallest))
        while True:
            lines = wrapped(text, font, size, width)
            wide = max((width_of(line, font, size) for line in lines), default=0)
            if wide <= width and len(lines) * size * line <= height:
                return size, lines
            if size <= least:
                self.crowded.append(text[:60])
                return size, lines
            size = max(least, size * 0.95)

    def write(
        self,
        text: str,
        x: float,
        top: float,
        width: float,
        height: float,
        font: str,
        size: float,
        least: float,
        fill: str,
    ) -> float:
        """Fits and writes a text, and gives the place below it."""
        if not text.strip():
            return top
        size, lines = self.fit(text, font, width, height, size, least)
        return self.lines(x, top, lines, font, size, fill)


@dataclass(frozen=True)
class Drawn:
    svgs: list[str]
    crowded: dict[int, list[str]]  # by page, from 1


def draw(visual: Visual, settings: VisualSettings, picture: bytes | None = None) -> Drawn:
    svgs, crowded = [], {}
    for number, page in enumerate(visual.pages, start=1):
        colours = settings.dark if page.layout in DARK else settings.light
        canvas = Canvas(*settings.sizes[visual.size], colours)
        credit = visual.credits[number - 1] if number <= len(visual.credits) else ""
        OrdinaryPage(canvas, page, visual, settings, number, credit, picture).draw()
        svgs.append(whole(canvas, page))
        if canvas.crowded:
            crowded[number] = canvas.crowded
    return Drawn(svgs, crowded)


def whole(canvas: Canvas, page: Page) -> str:
    c, w, h = canvas.colours, canvas.width, canvas.height
    marker = (
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" '
        f'markerHeight="5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c.soft}"/>'
        "</marker></defs>"
    )
    body = "\n".join(canvas.parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img"><title>{escape(page.heading)}</title><desc>{escape(page.alt_text)}</desc>\n'
        f'{marker}<rect width="{w}" height="{h}" fill="{c.page}"/>\n{body}\n</svg>\n'
    )


@dataclass
class OrdinaryPage:
    canvas: Canvas
    page: Page
    visual: Visual
    settings: VisualSettings
    number: int
    credit: str
    picture: bytes | None

    @property
    def inner(self) -> float:
        return self.canvas.width - 2 * MARGIN

    @property
    def bottom(self) -> float:
        return self.canvas.height - FOOT

    def draw(self) -> None:
        layouts = {
            Layout.COVER: self.cover,
            Layout.POINTS: self.points,
            Layout.STEPS: self.steps,
            Layout.COMPARE: self.compare,
            Layout.CHART: self.chart,
            Layout.DIAGRAM: self.diagram,
            Layout.STATEMENT: self.statement,
            Layout.CLOSING: self.closing,
        }
        layouts.get(self.page.layout, self.statement)()
        self.foot()

    def foot(self) -> None:
        """One line runs through all pages. A dot for each page shows how far the reader is."""
        canvas, c = self.canvas, self.canvas.colours
        y, pages = canvas.height - 92, len(self.visual.pages)
        if pages > 1:
            start = 0 if self.number > 1 else MARGIN
            end = canvas.width if self.number < pages else canvas.width - MARGIN
            canvas.line(start, y, end, y, c.line, 3)
            gap = self.inner / (pages - 1)
            for n in range(pages):
                here = n + 1 == self.number
                fill = c.accent if n < self.number else c.line
                canvas.dot(MARGIN + n * gap, y, 11 if here else 6, fill, c.page if here else "")
        else:
            canvas.line(MARGIN, y, canvas.width - MARGIN, y, c.line, 3)
        name = self.settings.name
        canvas.lines(MARGIN, y + 22, [name], "semibold", 26, c.ink)
        if self.credit:
            room = self.inner - width_of(name, "semibold", 26) - 40
            text = self.credit
            while width_of(text, "regular", 22) > room and len(text) > 12:
                text = f"{text[:-2].rstrip(' ,…')}…"
            canvas.lines(canvas.width - MARGIN, y + 25, [text], "regular", 22, c.soft, "end")

    def size(self, size: float) -> float:
        """Larger on an upright page: it has more room, and is read on a phone."""
        return size * 1.22 if self.canvas.height > self.canvas.width else size

    def title(self, size: float = 62) -> float:
        """The heading and the line under it. Gives where the content starts."""
        canvas, c = self.canvas, self.canvas.colours
        room = canvas.height * 0.24
        below = canvas.write(
            self.page.heading, MARGIN, MARGIN, self.inner, room, "bold", size, 40, c.ink
        )
        if self.page.body.strip():
            below = canvas.write(
                self.page.body,
                MARGIN,
                below + 14,
                self.inner,
                room * 0.6,
                "regular",
                34,
                25,
                c.soft,
            )
        return below + 44

    def cover(self) -> None:
        canvas, c, upright = self.canvas, self.canvas.colours, self.canvas.height > 1000
        top, wide = float(HEAD), self.inner
        if self.picture and upright:
            self.place_picture(0, 0, canvas.width, canvas.height * 0.46)
            top = canvas.height * 0.46 + 64
        elif self.picture:
            wide = canvas.width * 0.5 - MARGIN
            self.place_picture(canvas.width * 0.56, 0, canvas.width * 0.44, canvas.height)
        room = self.bottom - top
        size, lines = canvas.fit(
            self.page.heading, "bold", wide, room * 0.7, 112 if upright else 96, 48
        )
        body = canvas.fit(self.page.body, "regular", wide, room * 0.26, 40, 28)
        tall = size * LINE * len(lines) + 36 + body[0] * LINE * len(body[1])
        start = top + max(0, (room - tall) * (0.2 if self.picture else 0.42))
        below = canvas.lines(MARGIN, start, lines, "bold", size, c.ink)
        if self.page.body.strip():
            canvas.lines(MARGIN, below + 36, body[1], "regular", body[0], c.soft)

    def place_picture(self, x: float, y: float, w: float, h: float) -> None:
        picture = self.picture or b""
        kind = "png" if picture.startswith(b"\x89PNG") else "jpeg"
        data = base64.b64encode(picture).decode()
        self.canvas.parts.append(
            f'<image x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" '
            f'preserveAspectRatio="xMidYMid slice" href="data:image/{kind};base64,{data}"/>'
        )

    def points(self) -> None:
        canvas, c, top = self.canvas, self.canvas.colours, self.title()
        items = self.page.items or [empty_item()]
        each = (self.bottom - 30 - top) / len(items)
        for n, item in enumerate(items):
            y = top + n * each
            canvas.line(MARGIN, y, canvas.width - MARGIN, y, c.line)
            fill = c.accent if item.important else c.ink
            room = each - 44
            below = canvas.write(
                item.name,
                MARGIN,
                y + 22,
                self.inner,
                room * 0.45,
                "semibold",
                self.size(40),
                28,
                fill,
            )
            left = y + 22 + room - below - 8
            canvas.write(
                item.text, MARGIN, below + 8, self.inner, left, "regular", self.size(33), 24, c.ink
            )

    def steps(self) -> None:
        canvas, c, top = self.canvas, self.canvas.colours, self.title()
        items = self.page.items or [empty_item()]
        each, x = (self.bottom - 20 - top) / len(items), MARGIN + 34
        canvas.line(x, top + 34, x, top + each * (len(items) - 1) + 34, c.line, 3)
        for n, item in enumerate(items):
            y = top + n * each
            fill = c.accent if item.important else c.ink
            canvas.dot(x, y + 34, 34, fill, c.page)
            canvas.lines(x, y + 13, [str(n + 1)], "semibold", 32, c.panel, "middle")
            left, wide, room = MARGIN + 104, self.inner - 104, each - 30
            below = canvas.write(
                item.name, left, y + 6, wide, room * 0.45, "semibold", self.size(38), 27, c.ink
            )
            rest = y + 6 + room - below - 6
            canvas.write(
                item.text, left, below + 6, wide, rest, "regular", self.size(31), 23, c.soft
            )

    def compare(self) -> None:
        canvas, c, top = self.canvas, self.canvas.colours, self.title()
        columns, items = self.page.columns or [""], self.page.items or [empty_item()]
        first = self.inner * (0.3 if len(columns) < 3 else 0.25)
        wide = (self.inner - first) / len(columns)
        for n, name in enumerate(columns):
            x = MARGIN + first + n * wide + 20
            canvas.write(name, x, top, wide - 30, 80, "semibold", 32, 22, c.accent)
        top += 84
        each = min((self.bottom - 20 - top) / len(items), 230)
        for n, item in enumerate(items):
            y = top + n * each
            if item.important:
                canvas.rect(MARGIN - 20, y, self.inner + 40, each, c.panel, 14)
            canvas.line(MARGIN, y, canvas.width - MARGIN, y, c.line)
            room = each - 36
            canvas.write(
                item.name, MARGIN, y + 18, first - 20, room, "semibold", self.size(30), 22, c.ink
            )
            for column, cell in enumerate(item.cells[: len(columns)]):
                x = MARGIN + first + column * wide + 20
                canvas.write(cell, x, y + 18, wide - 30, room, "regular", self.size(30), 21, c.ink)

    def chart(self) -> None:
        """Bars from zero, each with its own number. One colour says which one matters."""
        canvas, c, top = self.canvas, self.canvas.colours, self.title()
        items = self.page.items or [empty_item()]
        most = max((item.value for item in items), default=0) or 1
        each = min((self.bottom - 20 - top) / len(items), 170)
        marked = any(item.important for item in items)
        room = self.inner - max(width_of(item.text, "semibold", 30) for item in items) - 24
        for n, item in enumerate(items):
            y = top + n * each
            canvas.write(item.name, MARGIN, y, self.inner, 48, "regular", 34, 22, c.ink)
            long = max(4.0, room * max(item.value, 0) / most)
            fill = c.accent if item.important or not marked else c.quiet
            self.bar(MARGIN, y + 52, long, fill)
            canvas.lines(MARGIN + long + 16, y + 44, [item.text], "semibold", 30, c.ink)

    def bar(self, x: float, y: float, long: float, fill: str) -> None:
        r = min(4.0, long / 2)
        self.canvas.parts.append(
            f'<path d="M{x:.1f} {y:.1f}h{long - r:.1f}a{r} {r} 0 0 1 {r} {r}v{BAR - 2 * r:.1f}'
            f'a{r} {r} 0 0 1 -{r} {r}h-{long - r:.1f}z" fill="{fill}"/>'
        )

    def statement(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        room = self.bottom - MARGIN
        size, lines = canvas.fit(self.page.heading, "semibold", self.inner, room * 0.62, 84, 44)
        body = canvas.fit(self.page.body, "regular", self.inner, room * 0.3, 38, 26)
        tall = size * LINE * len(lines) + 40 + body[0] * LINE * len(body[1])
        start = MARGIN + max(0, (room - tall) * 0.4)
        below = canvas.lines(MARGIN, start, lines, "semibold", size, c.ink)
        if self.page.body.strip():
            canvas.lines(MARGIN, below + 40, body[1], "regular", body[0], c.soft)

    def closing(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        below = canvas.write(
            self.page.heading, MARGIN, HEAD, self.inner, 480, "bold", 84, 46, c.ink
        )
        below = canvas.write(
            self.page.body, MARGIN, below + 36, self.inner, 320, "regular", 40, 28, c.soft
        )
        canvas.write(
            self.settings.ending, MARGIN, max(below + 60, self.bottom - 150), self.inner, 110,
            "semibold", 38, 28, c.accent,
        )  # fmt: skip

    # Boxes and arrows. "Along" is the way the arrows run: down on an upright page, and to the
    # right on a wide one. "Across" is the other way.

    def diagram(self) -> None:
        canvas, c, top = self.canvas, self.canvas.colours, self.title()
        rows: dict[int, list[Item]] = defaultdict(list)
        for item in self.page.items or [empty_item()]:
            rows[item.row].append(item)
        order = sorted(rows)
        steps = {item.name: n for n, row in enumerate(order) for item in rows[row]}
        lanes = [a for a in self.page.arrows if _needs_lane(a, steps)]
        ends = [{row[0].name for row in rows.values()}, {row[-1].name for row in rows.values()}]
        # On the first side only if both boxes are at that edge, and not both at the other.
        early = [
            a
            for a in lanes
            if {a.from_name, a.to_name} <= ends[0] and not {a.from_name, a.to_name} <= ends[1]
        ]
        lanes = [a for a in lanes if a not in early]
        tag = max([_tag(a) for a in self.page.arrows], default=0)
        flow = _Flow(canvas.width > canvas.height)
        if flow.sideways:
            start, long, first, room = MARGIN, self.inner, top, self.bottom - 24 - top
            gap, thick = max(80.0, tag + 60), 230.0
        else:
            start, long, first, room = top, self.bottom - 24 - top, MARGIN, self.inner
            gap, thick = min(110.0, long / len(order) * 0.33), room
        before_all = 46 * len(early) + (12 if early else 0)
        first += before_all
        room -= before_all + 46 * len(lanes) + (12 if lanes else 0)
        size = (long - gap * (len(order) - 1)) / len(order)
        size = size if flow.sideways else min(size, 220)
        boxes: dict[str, _Box] = {}
        for n, row in enumerate(order):
            items = rows[row]
            names = {item.name for item in items}
            level = [_tag(a) for a in self.page.arrows if {a.from_name, a.to_name} <= names]
            beside = 36.0
            if any(level):
                beside = 90.0 if flow.sideways else max(level) + 52
            each = min((room - beside * (len(items) - 1)) / len(items), thick)
            before = (room - each * len(items) - beside * (len(items) - 1)) / 2
            for k, item in enumerate(items):
                across = first + before + k * (each + beside)
                boxes[item.name] = _Box(start + n * (size + gap), across, size, each)
        labels = []
        for arrow in self.page.arrows:
            if arrow.from_name in boxes and arrow.to_name in boxes:
                one, other = boxes[arrow.from_name], boxes[arrow.to_name]
                if arrow in early:
                    lane = first - 12 - 46 * early.index(arrow) - 23
                    a, b = one.along + one.long * 0.65, other.along + other.long * 0.35
                    points = [(a, one.across), (a, lane), (b, lane), (b, other.across - 4)]
                    place = ((a + b) / 2, lane)
                elif arrow in lanes:
                    lane = first + room + 12 + 46 * lanes.index(arrow) + 23
                    points, place = _beside(one, other, lane, gap, list(boxes.values()))
                else:
                    points, place = _route(one, other)
                canvas.path("M" + "L".join(flow.at(*point) for point in points), c.soft, arrow=True)
                label = re.sub(r"\s+", " ", arrow.label).strip()
                # Along a line at the side, so that it takes no room from the boxes.
                turned = arrow in [*lanes, *early] and not flow.sideways
                labels.append((*flow.place(*place), label, turned))
        for item in self.page.items:
            self.box(item, *flow.rect(boxes[item.name]))
        for x, y, label, turned in labels:  # last, so that no box or line covers them
            if label:
                canvas.tag(x, y, label, turned)

    def box(self, item: Item, x: float, y: float, w: float, h: float) -> None:
        canvas, c, room = self.canvas, self.canvas.colours, h - 24
        canvas.rect(x, y, w, h, c.panel, 16, c.accent if item.important else c.line)
        share = 0.53 if item.text.strip() else 1
        name = canvas.fit(item.name, "semibold", w - 44, room * share, 38, 22)
        text = canvas.fit(item.text, "regular", w - 44, room * 0.47, 30, 20)
        if not item.text.strip():
            text = (0.0, [])
        tall = LINE * (name[0] * len(name[1]) + text[0] * len(text[1]))
        below = canvas.lines(x + 22, y + (h - tall) / 2, name[1], "semibold", name[0], c.ink)
        if text[1]:
            canvas.lines(x + 22, below, text[1], "regular", text[0], c.soft)


@dataclass(frozen=True)
class _Box:
    along: float
    across: float
    long: float
    wide: float


@dataclass(frozen=True)
class _Flow:
    sideways: bool

    def place(self, along: float, across: float) -> tuple[float, float]:
        return (along, across) if self.sideways else (across, along)

    def at(self, along: float, across: float) -> str:
        x, y = self.place(along, across)
        return f"{x:.1f} {y:.1f}"

    def rect(self, box: _Box) -> tuple[float, float, float, float]:
        return (*self.place(box.along, box.across), *self.place(box.long, box.wide))


def _needs_lane(arrow: Arrow, steps: dict[str, int]) -> bool:
    """Whether it goes back, or past a row. It then runs beside the boxes, not behind them."""
    one, other = steps.get(arrow.from_name), steps.get(arrow.to_name)
    return one is not None and other is not None and other - one not in (0, 1)


def _tag(arrow: Arrow) -> float:
    return width_of(arrow.label, "regular", 23) if arrow.label.strip() else 0


def _beside(
    one: _Box, other: _Box, lane: float, gap: float, boxes: Sequence[_Box]
) -> tuple[list[tuple[float, float]], tuple[float, float]]:
    """The way along the edge. A box with neighbours on that side is left through the space
    between two rows, so that the line never runs behind another box."""
    back = other.along < one.along

    def outermost(box: _Box) -> bool:
        return all(b.along != box.along or b.across <= box.across for b in boxes)

    if outermost(one):
        a = one.along + one.long * 0.65
        start = [(a, one.across + one.wide), (a, lane)]
    else:
        edge, a = (
            (one.along, one.along - gap * 0.3)
            if back
            else (one.along + one.long, one.along + one.long + gap * 0.3)
        )
        middle = one.across + one.wide * 0.75
        start = [(edge, middle), (a, middle), (a, lane)]
    if outermost(other):
        b = other.along + other.long * 0.35
        end = [(b, lane), (b, other.across + other.wide + 4)]
    else:
        edge, b = (
            (other.along + other.long + 4, other.along + other.long + gap * 0.3)
            if back
            else (other.along - 4, other.along - gap * 0.3)
        )
        middle = other.across + other.wide * 0.25
        end = [(b, lane), (b, middle), (edge, middle)]
    return [*start, *end], ((a + b) / 2, lane)


def _route(one: _Box, other: _Box) -> tuple[list[tuple[float, float]], tuple[float, float]]:
    """The corners of the arrow, and the place of its label."""
    if one.along == other.along:
        middle = one.along + one.long / 2
        after = other.across > one.across
        start = one.across + one.wide if after else one.across
        end = other.across - 4 if after else other.across + other.wide + 4
        return [(middle, start), (middle, end)], (middle, (start + end) / 2)
    a, b = one.across + one.wide / 2, other.across + other.wide / 2
    start, end = one.along + one.long, other.along - 4
    middle = (start + end) / 2
    if abs(a - b) < 1:
        return [(start, a), (end, b)], (middle, a)
    return [(start, a), (middle, a), (middle, b), (end, b)], (middle, (a + b) / 2)


def empty_item() -> Item:
    return Item(name="", text="", cells=[], value=0, row=1, important=False)
