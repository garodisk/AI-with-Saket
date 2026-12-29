"""Stands in for Chrome: files of the right kind and size, with nothing on them."""

from collections.abc import Sequence
from hashlib import sha256
from io import BytesIO

from PIL import Image


class MadeUpPrinter:
    def pdf(self, page: str) -> bytes:
        return f"%PDF-1.4 made-up, from {len(page)} characters".encode()

    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]:
        return [self._png(page, width, height) for page in pages]

    @staticmethod
    def _png(page: str, width: int, height: int) -> bytes:
        """One plain colour, which depends on the page: different pages are different files."""
        result, seen = BytesIO(), sha256(page.encode()).digest()
        Image.new("RGB", (width, height), (seen[0], seen[1], seen[2])).save(result, "PNG")
        return result.getvalue()
