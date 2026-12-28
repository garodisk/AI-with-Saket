"""Draws captions, cards and covers as pictures. FFmpeg puts them over the video."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from saket_os.video.project import Card, Place, Template
from saket_os.video.settings import VideoSettings
from saket_os.video.timing import Caption, two_lines

type Box = tuple[int, int, int, int]  # left, top, width, height
type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont

ENTRANCE_FRAMES = 9
# What to write when the font has no such letter. Any other missing letter is left out.
SIMPLER = {"₹": "Rs ", "€": "EUR ", "£": "GBP ", "–": "-", "—": "-", "•": "-", "→": "->", "×": "x"}  # noqa: RUF001


@cache
def _font(paths: tuple[str, ...], size: int) -> Font:
    for path in paths:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _drawn(font: Font, letter: str) -> bytes:
    image = Image.new("L", (80, 80))
    ImageDraw.Draw(image).text((10, 10), letter, font=font, fill=255)
    return image.tobytes()


@cache
def _can_draw(font: Font, letter: str) -> bool:
    return letter.isspace() or _drawn(font, letter) != _drawn(font, "\uffff")


@dataclass(frozen=True)
class Drawing:
    """Sizes in the settings are for a frame 1080 wide, and scale with it."""

    settings: VideoSettings

    @property
    def size(self) -> tuple[int, int]:
        return self.settings.frame.width, self.settings.frame.height

    def px(self, size: float) -> int:
        return max(1, round(size * self.settings.frame.width / 1080))

    def font(self, size: float) -> Font:
        return _font(self.settings.look.fonts, self.px(size))

    def text(self, text: str) -> str:
        """The text with letters the font can't draw replaced, or left out."""
        font = _font(self.settings.look.fonts, 40)
        return "".join(
            letter if _can_draw(font, letter) else SIMPLER.get(letter, "") for letter in text
        ).strip()

    def colour(self, name: str, alpha: int = 255) -> tuple[int, ...]:
        return (*ImageColor.getrgb(getattr(self.settings.look, name))[:3], alpha)

    def fitted(self, text: str, width: int, size: float, most_lines: int) -> tuple[Font, list[str]]:
        """The largest size at which the text fits, down to a third of what was asked."""
        text = self.text(text)
        least = size / 3
        while True:
            font = self.font(size)
            lines = _wrapped(text, font, width)
            fits = len(lines) <= most_lines and all(font.getlength(x) <= width for x in lines)
            if fits or size <= least:
                return font, lines[:most_lines]
            size *= 0.93

    # Captions

    @property
    def caption_strip(self) -> Box:
        width, height = self.size
        tall = self.px(self.settings.captions.size * 3.2)
        top = round(height * self.settings.captions.center - tall / 2)
        return 0, max(0, min(top, height - tall)), width, tall

    def caption(self, caption: Caption, active: int) -> Image.Image:
        """The caption's words, with the current one in the accent colour."""
        _, _, width, height = self.caption_strip
        image = Image.new("RGBA", (width, height))
        pen = ImageDraw.Draw(image)
        texts = [self.text(word.text) for word in caption.words]
        counts = two_lines(texts, self.settings.captions.line_characters) or [len(texts)]
        rows, start = [], 0
        for count in counts:
            rows.append(range(start, start + count))
            start += count
        size, room = float(self.settings.captions.size), width - self.px(140)
        while True:
            font = self.font(size)
            space = font.getlength(" ")
            widths = [
                sum(font.getlength(texts[i]) for i in row) + space * (len(row) - 1) for row in rows
            ]
            if max(widths) <= room or size < 20:
                break
            size *= 0.93
        tall = self.px(size * 1.25)
        top = (height - tall * len(rows)) // 2
        edge = self.px(28)
        box = max(widths) / 2 + edge
        pen.rounded_rectangle(
            (width / 2 - box, top - edge // 2, width / 2 + box, top + tall * len(rows) + edge // 2),
            radius=self.px(24),
            fill=self.colour("panel", 205),
        )
        for row, wide in zip(rows, widths, strict=True):
            x = (width - wide) / 2
            for index in row:
                colour = self.colour("accent" if index == active else "text")
                pen.text((x, top + tall / 2), texts[index], font=font, fill=colour, anchor="lm")
                x += font.getlength(texts[index]) + space
            top += tall
        return image

    # Cards

    def place(self, place: Place) -> Box:
        width, height = self.size
        if place is Place.FULL:
            return 0, 0, width, height
        margin = self.px(48)
        return margin, round(height * 0.09), width - 2 * margin, round(height * 0.38)

    def card(self, card: Card, place: Place, frames: int) -> Iterator[tuple[int, Image.Image]]:
        """Pictures and how many frames each one stays. The parts slide in one after another."""
        _, _, width, height = self.place(place)
        back = Image.new("RGBA", (width, height))
        radius = 0 if place is Place.FULL else self.px(36)
        ImageDraw.Draw(back).rounded_rectangle(
            (0, 0, width - 1, height - 1), radius, fill=self.colour("background", 245)
        )
        if place is Place.FULL:
            back.putalpha(255)
        if place is Place.FULL:
            # Clear of the app's own buttons above and of the captions below.
            parts = self._parts(card, width, round(height * 0.5))
            parts = [_moved(part, (width, height), round(height * 0.12)) for part in parts]
        else:
            parts = self._parts(card, width, height)
        # The last part is in place by 60 percent of the card's time, so there's time to read it.
        starts = [round(frames * 0.6 * number / len(parts)) for number in range(len(parts))]
        moments = {0} | {start + step for start in starts for step in range(ENTRANCE_FRAMES + 1)}
        order = sorted(moment for moment in moments if moment < frames)
        for moment, following in zip(order, [*order[1:], frames], strict=True):
            image = back.copy()
            for part, start in zip(parts, starts, strict=True):
                done = min(max((moment - start + 1) / ENTRANCE_FRAMES, 0), 1)
                if done > 0:
                    eased = 1 - (1 - done) ** 3
                    _lay(image, part, eased, round((1 - eased) * self.px(46)))
            yield following - moment, image

    def _parts(self, card: Card, width: int, height: int) -> list[Image.Image]:
        margin = self.px(60)
        inner = width - 2 * margin
        layers: list[Image.Image] = []

        def layer() -> ImageDraw.ImageDraw:
            layers.append(Image.new("RGBA", (width, height)))
            return ImageDraw.Draw(layers[-1])

        if card.template is Template.NUMBER:
            font, lines = self.fitted(card.title, inner, 230, 1)
            layer().text(
                (width / 2, height * 0.40),
                lines[0],
                font=font,
                fill=self.colour("accent"),
                anchor="mm",
            )
            font, lines = self.fitted(card.lines[0], inner, 60, 2)
            self._block(layer(), lines, font, (margin, round(height * 0.62), inner, height // 4))
            return layers

        heading = min(round(height * 0.26), self.px(230))
        font, lines = self.fitted(card.title, inner, 66, 2)
        pen = layer()
        self._block(pen, lines, font, (margin, self.px(30), inner, heading - self.px(30)))
        pen.rounded_rectangle(
            (
                width / 2 - self.px(60),
                heading + self.px(4),
                width / 2 + self.px(60),
                heading + self.px(12),
            ),
            self.px(4),
            fill=self.colour("accent"),
        )
        top, room = heading + self.px(40), height - heading - self.px(80)
        if card.template is Template.COMPARE:
            gap = self.px(28)
            wide = (inner - gap) // 2
            for side, line in enumerate(card.lines):
                name, _, rest = line.partition(":")
                left = margin + side * (wide + gap)
                pen = layer()
                pen.rounded_rectangle(
                    (left, top, left + wide, top + room), self.px(24), fill=self.colour("text", 24)
                )
                pad = self.px(22)
                font, lines = self.fitted(name, wide - 2 * pad, 50, 2)
                self._block(
                    pen, lines, font, (left + pad, top + pad, wide - 2 * pad, room // 3), "accent"
                )
                font, lines = self.fitted(rest.strip(), wide - 2 * pad, 44, 4)
                below = (
                    left + pad,
                    top + pad + room // 3,
                    wide - 2 * pad,
                    room - room // 3 - 2 * pad,
                )
                self._block(pen, lines, font, below)
            return layers

        tall = room // len(card.lines)
        for number, line in enumerate(card.lines):
            pen, y = layer(), top + number * tall
            if card.template is Template.FLOW:
                arrow = self.px(34)
                bottom = y + tall - (arrow if number + 1 < len(card.lines) else 0)
                pen.rounded_rectangle(
                    (margin, y, margin + inner, bottom - self.px(6)),
                    self.px(20),
                    fill=self.colour("text", 28),
                )
                if number:
                    middle, tip = width / 2, y - self.px(4)
                    pen.polygon(
                        (
                            (middle - arrow / 2, tip - arrow / 2),
                            (middle + arrow / 2, tip - arrow / 2),
                            (middle, tip),
                        ),
                        fill=self.colour("accent"),
                    )
                font, lines = self.fitted(line, inner - self.px(40), 48, 2)
                self._block(
                    pen,
                    lines,
                    font,
                    (margin + self.px(20), y, inner - self.px(40), bottom - y - self.px(6)),
                )
            else:
                dot, indent = self.px(20), self.px(56)
                pen.rounded_rectangle(
                    (margin, y + tall / 2 - dot / 2, margin + dot, y + tall / 2 + dot / 2),
                    self.px(5),
                    fill=self.colour("accent"),
                )
                font, lines = self.fitted(line, inner - indent, 52, 2)
                self._block(
                    pen, lines, font, (margin + indent, y, inner - indent, tall), anchor="lm"
                )
        return layers

    def _block(
        self,
        pen: ImageDraw.ImageDraw,
        lines: Sequence[str],
        font: Font,
        box: Box,
        colour: str = "text",
        anchor: str = "mm",
    ) -> None:
        """Lines of text in the middle of a box."""
        left, top, width, height = box
        tall = (
            round(sum(font.getmetrics()) * 1.05) if isinstance(font, ImageFont.FreeTypeFont) else 12
        )
        y = top + height / 2 - tall * (len(lines) - 1) / 2
        x = left if anchor == "lm" else left + width / 2
        for line in lines:
            pen.text((x, y), line, font=font, fill=self.colour(colour), anchor=anchor)
            y += tall

    # The cover

    def cover(self, picture: Image.Image, title: str) -> Image.Image:
        image = picture.convert("RGBA")
        if title:
            width, height = image.size
            font, lines = self.fitted(title, width - self.px(200), 104, 3)
            # In the middle, because a profile page shows only the middle of a cover.
            box = (
                self.px(60),
                round(height * 0.50),
                width - self.px(120),
                self.px(150) * len(lines),
            )
            layer = Image.new("RGBA", image.size)
            pen = ImageDraw.Draw(layer)
            left, top, wide, tall = box
            pen.rounded_rectangle(
                (left, top, left + wide, top + tall), self.px(36), fill=self.colour("panel", 215)
            )
            self._block(pen, lines, font, box)
            image = Image.alpha_composite(image, layer)
        return image.convert("RGB")


def _wrapped(text: str, font: Font, width: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and font.getlength(f"{lines[-1]} {word}") <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return lines or [""]


def _lay(image: Image.Image, part: Image.Image, strength: float, lower: int) -> None:
    if strength < 1:
        part = part.copy()
        part.putalpha(part.getchannel("A").point(lambda alpha: round(alpha * strength)))
    image.alpha_composite(_moved(part, image.size, lower) if lower else part)


def _moved(part: Image.Image, size: tuple[int, int], lower: int) -> Image.Image:
    moved = Image.new("RGBA", size)
    moved.paste(part, (0, lower))
    return moved
