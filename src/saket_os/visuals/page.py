"""Puts SVG pages in a web page with the font inside, ready for Chrome."""

import base64
from collections.abc import Sequence
from functools import cache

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
    fonts = font_faces(LATIN)
    if any(DEVANAGARI.search(svg) for svg in svgs):
        fonts += font_faces(HINDI)
    style = (
        f"{fonts}@page{{size:{width}px {height}px;margin:0}}"
        "html,body{margin:0;padding:0}svg{display:block;break-after:page}svg:last-child{break-after:auto}"
    )
    body = "".join(svgs)
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{style}</style></head>'
        f"<body>{body}</body></html>"
    )
