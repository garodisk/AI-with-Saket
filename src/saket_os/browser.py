"""Turns our own pages into PDF and PNG files with the Chrome that is on this computer.

The pages are made by this program. Chrome gets a fresh profile, no network and no sign-in.
"""

import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from saket_os.errors import OwnerError

PLACES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
LONGEST_SECONDS = 120
PDF = ("--no-pdf-header-footer", "--generate-pdf-document-outline", "--print-to-pdf=out.pdf")
AT_ONCE = 4


class Printer(Protocol):
    def pdf(self, page: str) -> bytes: ...
    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]: ...


def find_chrome() -> str:
    for place in PLACES:
        if Path(place).is_file():
            return place
    for name in NAMES:
        if found := shutil.which(name):
            return found
    raise OwnerError("Google Chrome isn't on this computer. It makes the PDF and PNG files")


@dataclass(frozen=True)
class Chrome:
    program: str

    def pdf(self, page: str) -> bytes:
        return self._run(page, "out.pdf", PDF)

    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]:
        options = [f"--window-size={width},{height}", "--screenshot=out.png", "--hide-scrollbars"]
        with ThreadPoolExecutor(AT_ONCE) as pool:
            return list(pool.map(lambda page: self._run(page, "out.png", options), pages))

    def _run(self, page: str, result: str, options: Sequence[str]) -> bytes:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            folder = Path(place).resolve()
            (folder / "page.html").write_text(page)
            command = [
                self.program,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                "--disable-sync",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                f"--user-data-dir={folder / 'profile'}",
                *options,
                (folder / "page.html").as_uri(),
            ]
            try:
                subprocess.run(  # noqa: S603 - a list of arguments, with no shell
                    command, cwd=folder, capture_output=True, timeout=LONGEST_SECONDS, check=False
                )
            except (OSError, subprocess.TimeoutExpired):
                raise OwnerError("Chrome didn't finish. Run the command again") from None
            made = folder / result
            if not made.is_file() or not made.stat().st_size:
                raise OwnerError("Chrome made no file. Open Chrome once by hand, then try again")
            return made.read_bytes()
