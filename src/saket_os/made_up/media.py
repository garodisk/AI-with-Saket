"""Made-up speech, recordings and avatars, for offline runs."""

from datetime import timedelta
from pathlib import Path

from saket_os.inbox.folder import CLIPS
from saket_os.speech import Transcript, evenly_timed
from saket_os.video.avatar import Look, Progress
from saket_os.video.ffmpeg import run
from saket_os.video.settings import AvatarSettings

MEMO = (
    "I think small teams should usually start with the free plan. "
    "I tried it for my own notes and it was enough for me. "
    "The paid plan costs 20 dollars a month."
)
TALK = (
    "Umm most people should usually try the free plan first, unless they handle client files. "
    "Wait let me start again. "
    "The paid plan the paid plan costs 20 dollars a month. "
    "What would you try first?"
)


class MadeUpSpeech:
    def transcribe(self, media: Path) -> Transcript:
        media.stat()  # an offline run should notice a missing file too
        return evenly_timed(TALK if media.suffix in (*CLIPS, ".wav") else MEMO)


def made_up_recording(path: Path, seconds: float = 13, size: str = "540x960") -> Path:
    """A moving test picture with a tone."""
    picture = f"testsrc2=size={size}:rate=30:duration={seconds}"
    sound = f"sine=frequency=220:duration={seconds}"
    path.parent.mkdir(parents=True, exist_ok=True)
    run(
        "making a made-up recording",
        [
            *("-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", sound),
            *("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"),
            str(path.resolve()),
        ],
        path.parent,
    )
    return path


class MadeUpAvatars:
    repeat_within: timedelta | None = None

    def credits_left(self) -> int | None:
        return 100

    def find(self, key: str) -> str | None:
        return None

    def balance(self) -> str:
        return "0 made-up dollars"

    def order(self, script: str, settings: AvatarSettings, key: str) -> str:
        return key

    def look(self, video: str) -> Look:
        return Look(Progress.READY, f"https://example.com/made-up/{video}.mp4")

    def fetch(self, url: str, to: Path) -> None:
        made_up_recording(to)

    def choices(self) -> list[str]:
        return ["avatar made-up-avatar: Made-up person", "voice made-up-voice: Made-up voice"]
