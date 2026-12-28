"""Speech to text with the time of every word. It runs on this computer, never on a service."""

import importlib
from pathlib import Path
from typing import Any, Protocol

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.settings import CONFIG, SettingsModel, load_settings

SPEECH_FILE = CONFIG / "speech.toml"


class SpeechSettings(SettingsModel):
    model: str
    words: tuple[str, ...]


class Word(Record):
    text: str
    start: float  # seconds
    end: float
    sure: float  # from 0 to 1


class Transcript(Record):
    language: str  # such as "en" or "hi"
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


class Speech(Protocol):
    def transcribe(self, media: Path) -> Transcript: ...


class LocalSpeech:
    """faster-whisper. The model is downloaded the first time, and then stays on the computer."""

    def __init__(self, settings: SpeechSettings) -> None:
        self.settings = settings
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            try:
                library = importlib.import_module("faster_whisper")
            except ImportError:
                raise OwnerError(
                    "Speech to text isn't installed. Run `uv sync --extra transcribe`"
                ) from None
            self._model = library.WhisperModel(
                self.settings.model, device="cpu", compute_type="int8"
            )
        return self._model

    def transcribe(self, media: Path) -> Transcript:
        model = self._load()
        try:
            segments, about = model.transcribe(
                str(media),
                word_timestamps=True,
                # Without this, one misheard sentence can repeat to the end.
                condition_on_previous_text=False,
                hotwords=", ".join(self.settings.words) or None,
            )
            heard = [word for segment in segments for word in segment.words]
        except (OSError, ValueError, IndexError):  # what the library raises for a broken file
            raise OwnerError("The sound in this file couldn't be read") from None
        words = [
            Word(
                text=word.word.strip(),
                start=round(float(word.start), 3),
                end=round(float(word.end), 3),
                sure=round(float(word.probability), 3),
            )
            for word in heard
            if word.word.strip()
        ]
        return Transcript(language=about.language, words=words)


def local_speech(path: Path = SPEECH_FILE) -> LocalSpeech:
    return LocalSpeech(load_settings(path, SpeechSettings))


def evenly_timed(text: str, language: str = "en", pace: float = 0.3) -> Transcript:
    """A made-up transcript, for offline runs and tests."""
    words = [
        Word(text=word, start=round(i * pace, 3), end=round((i + 1) * pace - 0.02, 3), sure=1)
        for i, word in enumerate(text.split())
    ]
    return Transcript(language=language, words=words)
