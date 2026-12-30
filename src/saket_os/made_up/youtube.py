"""Made-up lengths for offline runs."""

from collections.abc import Sequence

from saket_os.research.youtube import VideoFacts


class MadeUpYouTube:
    def facts(self, ids: Sequence[str]) -> dict[str, VideoFacts]:
        return {name: VideoFacts(minutes=12, views=1000, finished=True) for name in ids}
