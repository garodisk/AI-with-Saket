"""Made-up speech, for offline runs."""

from pathlib import Path

from saket_os.speech import Transcript, evenly_timed

MEMO = (
    "I think small teams should usually start with the free plan. "
    "I tried it for my own notes and it was enough for me. "
    "The paid plan costs 20 dollars a month."
)


class MadeUpSpeech:
    def transcribe(self, media: Path) -> Transcript:
        media.stat()  # an offline run should notice a missing file too
        return evenly_timed(MEMO)
