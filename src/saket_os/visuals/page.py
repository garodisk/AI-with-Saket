"""Puts SVG pages in a web page with the font inside, ready for Chrome."""

import base64
from collections.abc import Sequence
from functools import cache
from html import escape

from saket_os.visuals.settings import VisualSettings
from saket_os.visuals.svg import DEVANAGARI, FONTS, HINDI, LATIN, STYLES, WEIGHTS

NAMES = {LATIN: "IBM Plex Sans", HINDI: "IBM Plex Sans Devanagari"}


@cache
def font_faces(family: str) -> str:
    faces = []
    for name, style in STYLES.items():
        data = base64.b64encode((FONTS / f"{family}-{style}.ttf").read_bytes()).decode()
        faces.append(
            f"@font-face{{font-family:'{NAMES[family]}';font-weight:{WEIGHTS[name]};"
            f"src:url(data:font/ttf;base64,{data})}}"
        )
    return "".join(faces)


def sheet(svgs: Sequence[str], width: int, height: int) -> str:
    """One page for each picture, in exactly its size."""
    style = (
        f"@page{{size:{width}px {height}px;margin:0}}"
        "html,body{margin:0;padding:0}svg{display:block;break-after:page}svg:last-child{break-after:auto}"
    )
    body = "".join(svgs)
    return with_fonts(body, "", style)


def colours(look: VisualSettings) -> str:
    """The brand's colours under their names, for our own style sheets."""
    dark, light = look.dark.model_dump(), look.light.model_dump()
    names = {f"dark-{name}": colour for name, colour in dark.items()} | light
    return ":root{" + "".join(f"--{name}:{colour};" for name, colour in names.items()) + "}"


def with_fonts(body: str, title: str, style: str) -> str:
    """A whole page that needs nothing from outside. Hindi letters are added if it has any."""
    fonts = font_faces(LATIN) + (font_faces(HINDI) if DEVANAGARI.search(body) else "")
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
        f"<style>{fonts}{style}</style></head><body>{body}</body></html>"
    )
