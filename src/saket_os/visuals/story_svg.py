"""Draws the pages of a storytelling carousel: large words, full pictures and changing layouts.

A phone shows a page about 7 cm wide, so nothing that is meant to be read is small. Every text is
measured first, as in svg.py, which also draws the diagrams and charts.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape

from saket_os.visuals.plan import Draws, Figure, Layout, Shape, Visual
from saket_os.visuals.settings import Marks, VisualSettings
from saket_os.visuals.svg import (
    FAMILY,
    FOOT,
    LINE,
    WEIGHTS,
    Canvas,
    Drawn,
    OrdinaryPage,
    balanced,
    empty_item,
    whole,
    width_of,
)

MARGIN = 84
TIGHT = 1.14  # lines of a headline stand closer than those of a text
SMALLEST_HEAD, SMALLEST_TEXT, SMALLEST_LABEL = 62, 42, 28
# Of a page 1080 wide and 1350 tall. The prompts tell the model about the same places.
SPLIT = 0.5  # the picture's share of the page
WORDS_ON_FULL = 0.4  # the share for words on a full picture
FADE = 150
LONELY = 0.25  # a last line shorter than this share of the width looks forgotten


def picture_place(layout: Layout, width: int, height: int) -> tuple[int, int]:
    """The size of a page's illustration, which is also the grid that it is composed on."""
    if layout is Layout.FULL:
        return width, height
    return width, round(height * SPLIT)


@dataclass
class StoryPage(OrdinaryPage):
    marks: Marks = Marks.COLOUR
    grid: bool = False
    cast: Sequence[Figure] = ()
    paints: dict[str, str] | None = None

    def draw(self) -> None:
        self.canvas.smallest = SMALLEST_LABEL
        if self.grid:
            self.draw_grid()
        layouts = {
            Layout.FULL: self.full,
            Layout.SPLIT: self.split,
            Layout.TYPE: self.type,
            Layout.FIGURE: self.figure,
            Layout.CHAT: self.chat,
            Layout.VERSUS: self.versus,
            Layout.LIST: self.list,
            Layout.CLOSING: self.ending,
        }
        if draw := layouts.get(self.page.layout):
            draw()
            self.foot()
        else:
            super().draw()

    # Words

    def headline(
        self, top: float, height: float, size: float, middle: bool = False, x: float = MARGIN,
        width: float | None = None,
    ) -> float:  # fmt: skip
        """The heading, with the words that stand out. Gives the place below it."""
        canvas, c, wide = self.canvas, self.canvas.colours, width or self.inner
        size, lines = canvas.fit(
            self.page.heading, "bold", wide, height, size, SMALLEST_HEAD, line=TIGHT
        )
        lines = balanced(lines, "bold", size, wide)
        tall = size * TIGHT * len(lines)
        top += max(0.0, (height - tall) / 2) if middle else 0
        marked = _marked_words(lines, self.page.marked)
        for n, line in enumerate(lines):
            base = top + size * (TIGHT * n + 0.9)
            canvas.taken(x, base - size * 0.74, width_of(line, "bold", size), size * 0.98, line)
            parts, at = [], x
            for run, stands_out in _runs(line, marked[n]):
                long = width_of(run, "bold", size)
                if stands_out and self.marks is Marks.MARKER:
                    seen = width_of(run.strip(), "bold", size)
                    canvas.rect(at - 6, base - size * 0.3, seen + 12, size * 0.36, self.marker, 4)
                colour = c.accent if stands_out and self.marks is Marks.COLOUR else c.ink
                parts.append(f'<tspan fill="{colour}">{escape(run)}</tspan>')
                at += long
            canvas.parts.append(
                f'<text x="{x:.1f}" y="{base:.1f}" xml:space="preserve" '
                f'font-family="{FAMILY}" font-weight="{WEIGHTS["bold"]}" '
                f'font-size="{size:.1f}">{"".join(parts)}</text>'
            )
        return top + tall

    @property
    def marker(self) -> str:
        """The marker's colour: strong enough to see, light enough to read the words on it."""
        light = self.canvas.colours.ink.upper() < "#808080"
        return "#9BE8DC" if light else "#0F766E"

    def text(
        self, text: str, top: float, height: float, size: float = 50, x: float = MARGIN,
        width: float | None = None, colour: str = "", font: str = "regular",
    ) -> float:  # fmt: skip
        if not text.strip():
            return top
        canvas, wide = self.canvas, width or self.inner
        size, lines = canvas.fit(text, font, wide, height, size, SMALLEST_TEXT)
        if "\n" not in text.strip() and width_of(lines[-1], font, size) < wide * LONELY:
            lines = balanced(lines, font, size, wide)
        return canvas.lines(x, top, lines, font, size, colour or canvas.colours.soft)

    # Pages

    def full(self) -> None:
        """The words stand on the page's own colour, which the picture fades into."""
        canvas, height = self.canvas, float(self.canvas.height)
        self.illustration(0, 0, canvas.width, canvas.height)
        room = height * WORDS_ON_FULL
        if self.number == 1:  # the opening: words at the bottom, where the thumb is
            self.fade(height - FOOT - room, height, down=True)
            top = height - FOOT - room + 40
            words = bool(self.page.body.strip())
            below = self.headline(top, room * (0.66 if words else 0.86), 112)
            self.text(self.page.body, below + 18, self.bottom - below - 26, 46)
            return
        self.fade(0, room, down=False)
        self.fade(height - FOOT - 10, height, down=True)
        below = self.headline(MARGIN, room * 0.58, 84)
        self.text(self.page.body, below + 20, room - below - 20, 48)

    def fade(self, top: float, end: float, down: bool) -> None:
        colour, name = self.canvas.colours.page, f"fade{len(self.canvas.parts)}"
        a, b = (0, 1) if down else (1, 0)
        y = top - FADE if down else end
        self.canvas.parts.append(
            f'<defs><linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{colour}" stop-opacity="{a}"/>'
            f'<stop offset="1" stop-color="{colour}" stop-opacity="{b}"/></linearGradient></defs>'
            f'<rect x="0" y="{y:.0f}" width="{self.canvas.width}" height="{FADE + 1}" '
            f'fill="url(#{name})"/>'
        )
        self.canvas.rect(0, top, self.canvas.width, end - top, colour)

    def split(self) -> None:
        """The picture is above on one page and below on the next, so the eye keeps moving."""
        canvas = self.canvas
        tall = canvas.height * SPLIT
        if self.number % 2:
            self.illustration(0, 0, canvas.width, tall)
            top, end = tall + 52, self.bottom - 10
        else:
            self.illustration(0, self.bottom - tall + 20, canvas.width, tall)
            top, end = float(MARGIN), self.bottom - tall - 20
        room = end - top
        words = bool(self.page.body.strip())
        below = self.headline(top, room * (0.52 if words else 0.9), 78)
        self.text(self.page.body, below + 22, end - below - 22)

    def type(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        canvas.dot(canvas.width - 40, 60, 250, c.panel)
        canvas.rect(MARGIN, MARGIN + 60, 96, 12, c.accent, 6)
        room = self.bottom - MARGIN - 130
        below = self.headline(MARGIN + 130, room * 0.6, 104)
        self.text(self.page.body, below + 40, self.bottom - below - 60, 54)

    def figure(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        item = self.page.items[0] if self.page.items else empty_item()
        size, lines = canvas.fit(item.name, "bold", self.inner, 420, 380, 120, line=1)
        top = MARGIN + 30.0
        canvas.lines(MARGIN - size * 0.04, top, lines, "bold", size, c.accent)
        top += size * LINE + 10
        top = self.text(item.text, top, 190, 52, colour=c.ink, font="semibold") + 30
        canvas.rect(MARGIN, top, 96, 12, c.accent, 6)
        below = self.headline(top + 50, 270, 76)
        self.text(self.page.body, below + 26, self.bottom - below - 40)

    def chat(self) -> None:
        """A conversation. Row 2 speaks from the right, in the colour of what matters."""
        canvas, c = self.canvas, self.canvas.colours
        items = self.page.items or [empty_item()]
        top = self.headline(MARGIN, 250, 72) + 50
        rest = self.page.body.strip()
        end = self.bottom - (150 if rest else 20)
        each, wide = (end - top) / len(items), self.inner * 0.84
        for item in items:
            right = item.row == 2
            size, lines = canvas.fit(
                item.text, "regular", wide - 80, each - 110, 46, SMALLEST_TEXT - 2
            )
            long = max((width_of(line, "regular", size) for line in lines), default=0) + 80
            tall = len(lines) * size * LINE + 52
            x = canvas.width - MARGIN - long if right else MARGIN
            anchor = "end" if right else "start"
            edge = canvas.width - MARGIN - 8 if right else MARGIN + 8
            canvas.lines(edge, top, [item.name], "semibold", 30, c.soft, anchor)
            canvas.rect(x, top + 46, long, tall, c.accent if right else c.panel, 34)
            ink = c.page if right else c.ink
            canvas.lines(x + 40, top + 46 + 24, lines, "regular", size, ink)
            top += tall + 46 + 40
        if rest:
            self.text(rest, end + 10, 130, 44)

    def versus(self) -> None:
        """Two halves in two colours, with what matters in the second."""
        canvas, c = self.canvas, self.canvas.colours
        items = [*self.page.items, empty_item(), empty_item()][:2]
        below = self.headline(MARGIN, 230, 72)
        if self.page.body.strip():
            below = self.text(self.page.body, below + 14, 130, 44)
        below += 36
        each = (self.bottom - 10 - below - 24) / 2
        for n, item in enumerate(items):
            y, ink = below + n * (each + 24), c.page if n else c.ink
            canvas.rect(MARGIN - 30, y, self.inner + 60, each, c.accent if n else c.panel, 32)
            canvas.lines(MARGIN + 20, y + 34, [item.name], "semibold", 36, ink if n else c.soft)
            size, lines = canvas.fit(
                item.text, "semibold", self.inner - 40, each - 130, 60, SMALLEST_TEXT
            )
            canvas.lines(MARGIN + 20, y + 96, lines, "semibold", size, ink)

    def list(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        below = self.headline(MARGIN, 270, 76)
        below = self.text(self.page.body, below + 14, 130, 44) + 40
        items = self.page.items or [empty_item()]
        each = min((self.bottom - 20 - below) / len(items), 330)
        for n, item in enumerate(items):
            y = below + n * each
            canvas.line(MARGIN, y, canvas.width - MARGIN, y, c.line, 3)
            fill = c.accent if item.important or len(items) < 3 else c.ink
            canvas.lines(MARGIN, y + 16, [str(n + 1)], "bold", 72, fill)
            x, wide, end = MARGIN + 110, self.inner - 110, y + each - 18
            under = canvas.write(
                item.name, x, y + 24, wide, (end - y) * 0.5, "semibold", 48, SMALLEST_TEXT, c.ink
            )
            self.text(item.text, under + 4, end - under - 4, 42, x, wide)

    def ending(self) -> None:
        canvas, c = self.canvas, self.canvas.colours
        drawn = self.page.art or self.page.picture
        top = float(MARGIN + 40)
        if drawn:
            tall = canvas.height * SPLIT * 0.84
            self.illustration(0, 0, canvas.width, tall, canvas.height * SPLIT)
            top = tall + 50
        last = self.bottom - 90
        room = last - top
        words = bool(self.page.body.strip())
        size = 104 if not drawn else 78 if words else 96
        below = self.headline(top, room * (0.6 if words else 0.9), size, middle=not words)
        self.text(self.page.body, below + 26, last - below - 40)
        canvas.lines(MARGIN, last + 4, [self.settings.ending], "semibold", 36, c.accent)

    # Pictures

    def draw_grid(self) -> None:
        c, step = self.canvas.colours, 54
        wide, tall = self.canvas.width, self.canvas.height
        lines = "".join(f"M{x} 0V{tall}" for x in range(step, wide, step))
        lines += "".join(f"M0 {y}H{wide}" for y in range(step, tall, step))
        self.canvas.parts.append(f'<path d="{lines}" stroke="{c.line}" opacity="0.35"/>')

    def illustration(self, x: float, y: float, w: float, h: float, drawn_tall: float = 0) -> None:
        """A photo, or the page's shapes, inside this place and never outside it."""
        if self.picture:
            self.place_picture(x, y, w, h)
            return
        art, name = self.page.art, f"place{len(self.canvas.parts)}"
        if art is None:
            self.canvas.rect(x, y, w, h, self.canvas.colours.panel)
            return
        cast = {figure.name: figure for figure in self.cast}
        inside = [self.shape(shape) for shape in art.shapes]
        for placed in art.figures:
            if figure := cast.get(placed.figure):
                turn = f" translate({figure.width:.1f} 0) scale(-1 1)" if placed.mirrored else ""
                shapes = "".join(self.shape(shape) for shape in figure.shapes)
                inside.append(
                    f'<g transform="translate({placed.x:.1f} {placed.y:.1f}) '
                    f'scale({placed.scale:.3f}){turn}">{shapes}</g>'
                )
        inside += [self.shape(shape) for shape in art.front]
        ground = self.paint(art.background) or self.canvas.colours.panel
        lift = max(0.0, (drawn_tall - h)) if drawn_tall else 0  # keeps the foot of the scene
        self.canvas.parts.append(
            f'<defs><clipPath id="{name}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" '
            f'height="{h:.1f}"/></clipPath></defs><g clip-path="url(#{name})">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{ground}"/>'
            f'<g transform="translate({x:.1f} {y - lift:.1f})">{"".join(inside)}</g></g>'
        )

    def paint(self, name: str) -> str:
        return (self.paints or {}).get(name, "")

    def shape(self, shape: Shape) -> str:
        line = self.paint(shape.line)
        look = f'fill="{self.paint(shape.fill) or "none"}"'
        if line:
            look += (
                f' stroke="{line}" stroke-width="{shape.line_width:.1f}" '
                'stroke-linecap="round" stroke-linejoin="round"'
            )
        if shape.opacity < 1:
            look += f' opacity="{shape.opacity:.2f}"'
        x, y, w, h = shape.x, shape.y, max(shape.width, 0), max(shape.height, 0)
        match shape.draws:
            case Draws.RECT:
                return (
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'rx="{max(shape.round, 0):.1f}" {look}/>'
                )
            case Draws.ELLIPSE:
                return (
                    f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" rx="{w / 2:.1f}" '
                    f'ry="{h / 2:.1f}" {look}/>'
                )
            case Draws.PATH:
                return f'<path transform="translate({x:.1f} {y:.1f})" d="{shape.path}" {look}/>'


def draw_story(
    visual: Visual, settings: VisualSettings, photos: Mapping[str, bytes] | None = None
) -> Drawn:
    """Every page in its tone. A text that doesn't fit or covers another one is reported."""
    if (story := visual.story) is None:
        raise ValueError("only a story is drawn like this")
    look, svgs, crowded = settings.looks[story.look], [], {}
    for number, page in enumerate(visual.pages, start=1):
        tone = page.tone or settings.tone(story.look, number, len(visual.pages))
        canvas = Canvas(*settings.sizes[visual.size], settings.tones[tone])
        credit = visual.credits[number - 1] if number <= len(visual.credits) else ""
        photo = (photos or {}).get(page.picture.file) if page.picture else None
        StoryPage(
            canvas, page, visual, settings, number, credit, photo,
            look.marks, look.grid, story.cast, settings.paints,
        ).draw()  # fmt: skip
        svgs.append(whole(canvas, page))
        if wrong := [*canvas.crowded, *canvas.misplaced()]:
            crowded[number] = wrong
    return Drawn(svgs, crowded)


def _marked_words(lines: Sequence[str], marked: str) -> list[list[bool]]:
    """For each line, which of its words are marked. The marked words can cross a line's end."""
    words = [word for line in lines for word in line.split()]
    plain = [_plain(word) for word in words]
    wanted = [_plain(word) for word in marked.split()]
    on = [False] * len(words)
    for start in range(len(words) - len(wanted) + 1) if wanted else []:
        if plain[start : start + len(wanted)] == wanted:
            on[start : start + len(wanted)] = [True] * len(wanted)
            break
    result, done = [], 0
    for line in lines:
        count = len(line.split())
        result.append(on[done : done + count])
        done += count
    return result


def _plain(word: str) -> str:
    return word.casefold().strip(".,:;!?\"'()\u201c\u201d\u2018\u2019\u2014\u0964")


def _runs(line: str, marked: Sequence[bool]) -> list[tuple[str, bool]]:
    """The line in pieces that look the same. The spaces go with the piece before them."""
    runs: list[tuple[str, bool]] = []
    words = line.split()
    for n, (word, on) in enumerate(zip(words, marked, strict=True)):
        space = " " if n + 1 < len(words) else ""
        if runs and runs[-1][1] == on:
            runs[-1] = (runs[-1][0] + word + space, on)
        else:
            runs.append((word + space, on))
    return runs


def is_marked(heading: str, marked: str) -> bool:
    """Whether the words to mark are really in the heading."""
    return not marked.strip() or any(any(on) for on in _marked_words([heading], marked))


def contrast(one: str, other: str) -> float:
    """WCAG's measure, from 1 to 21. Words need 4.5, and large ones 3."""

    def light(colour: str) -> float:
        parts = [int(colour[n : n + 2], 16) / 255 for n in (1, 3, 5)]
        r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    a, b = sorted((light(one), light(other)), reverse=True)
    return (a + 0.05) / (b + 0.05)
