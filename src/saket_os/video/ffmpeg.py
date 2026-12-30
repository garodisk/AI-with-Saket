"""Runs FFmpeg, which comes with the project, and reads what a file is."""

import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg

from saket_os.errors import OwnerError
from saket_os.visuals.pictures import size_of

IPHONE_PHOTOS = {".heic", ".heif"}
PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
HDR_CURVES = ("arib-std-b67", "smpte2084")  # what an iPhone and most HDR cameras record
# Mobius leaves everything but the brightest parts as it is. Hable makes the whole picture darker.
TO_NORMAL_COLOURS = (
    "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:param=0.8:desat=0,"
    "zscale=t=bt709:m=bt709:r=tv,"
)
LONGEST_RUN_SECONDS = 3600
SOUND_RATE = 48_000
ERRORS = "ffmpeg-error.txt"
CUT_OFF = ("partial file", "File ended prematurely")  # FFmpeg's words for a file without its end


@dataclass(frozen=True)
class About:
    seconds: float
    width: int
    height: int
    sound: bool
    hdr: bool


def in_any(times: Sequence[tuple[int, int]]) -> str:
    """Whether a frame is in one of these, by first and last. FFmpeg refuses over 100 in a row."""
    if len(times) == 1:
        return f"between(n,{times[0][0]},{times[0][1]})"
    half = len(times) // 2
    return f"({in_any(times[:half])}+{in_any(times[half:])})"


def _ffmpeg(arguments: Sequence[str], folder: Path | None = None) -> subprocess.CompletedProcess:
    tool = imageio_ffmpeg.get_ffmpeg_exe()
    return subprocess.run(  # noqa: S603 - a list of arguments, with no shell
        [tool, "-hide_banner", "-nostdin", *arguments],
        capture_output=True,
        text=True,
        errors="replace",
        cwd=folder,
        timeout=LONGEST_RUN_SECONDS,
        check=False,
    )


def run(step: str, arguments: Sequence[str], folder: Path, errors: Path | None = None) -> None:
    """Runs one step in a folder. What went wrong is written to a file, not to the log."""
    try:
        done = _ffmpeg(["-y", "-loglevel", "error", *arguments], folder)
    except subprocess.TimeoutExpired:
        raise OwnerError(f"FFmpeg took too long: {step}") from None
    if done.returncode != 0:
        (errors or folder).joinpath(ERRORS).write_text(done.stderr)
        raise OwnerError(f"FFmpeg couldn't finish: {step}. {ERRORS} in its folder says why")


def whole_frame(size: tuple[int, int], hdr: bool) -> str:
    """Fills the frame. What doesn't fit is cut off at the edges."""
    width, height = size
    return (
        f"{TO_NORMAL_COLOURS if hdr else ''}"
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )


def sound_of(path: Path, to: Path) -> None:
    """The sound as the video plays it. If it starts late, there is silence first."""
    lined_up = ["-af", "aresample=16000:async=1:first_pts=0", "-ac", "1"]
    run("reading the sound", ["-i", str(path), "-vn", *lined_up, str(to.resolve())], to.parent)


def _seconds(hours: str, minutes: str, seconds: str) -> float:
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _read_through(path: Path) -> float:
    """Where the file really ends, without decoding it. Its first lines can promise more."""
    text = _ffmpeg(["-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "null", "-"]).stderr
    if any(sign in text for sign in CUT_OFF):
        raise OwnerError("This file is cut off: its end is missing. Copy it again")
    ends = re.findall(r"time=(\d+):(\d+):([\d.]+)", text)
    return _seconds(*ends[-1]) if ends else 0.0


def look_at(path: Path) -> About:
    """What FFmpeg says about a file, as it will be shown: a turned phone's video is turned back."""
    if path.suffix.lower() in IPHONE_PHOTOS:  # FFmpeg sees only one tile of it
        width, height = size_of(path)
        return About(seconds=0, width=width, height=height, sound=False, hdr=False)
    text = _ffmpeg(["-i", str(path)]).stderr
    video = re.search(r"Stream #.*?Video: (.*)", text)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video[1]) if video else None
    if not video or not size:
        raise OwnerError("This file has no picture that FFmpeg can read")
    width, height = int(size[1]), int(size[2])
    turned = re.search(r"rotation of (-?\d+)", text)
    if turned and abs(int(turned[1])) % 180 == 90:
        width, height = height, width
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    seconds = 0.0
    if path.suffix.lower() not in PICTURES:
        ends = _read_through(path)
        seconds = _seconds(*length.groups()) if length else ends
    return About(
        seconds=seconds,
        width=width,
        height=height,
        sound=bool(re.search(r"Stream #.*?Audio:", text)),
        hdr=any(curve in video[1] for curve in HDR_CURVES),
    )
