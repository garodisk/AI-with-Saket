"""Stands in for Chrome: files of the right kind and size, with nothing on them."""

from collections.abc import Sequence
from io import BytesIO

from PIL import Image


class MadeUpPrinter:
    def pdf(self, page: str) -> bytes:
        return f"%PDF-1.4 made-up, from {len(page)} characters".encode()

    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]:
        result = BytesIO()
        Image.new("RGB", (width, height), "white").save(result, "PNG")
        return [result.getvalue() for _ in pages]
