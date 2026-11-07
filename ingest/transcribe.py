"""Audio → text. Local faster-whisper by default; OpenAI Whisper API as an alternative.

faster-whisper is the default because it needs no API key and no per-reel cost, which
matters given the economics model: transcription is the single largest per-user cost line
and that model is already 87x underwater on the affiliate side.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import Config


class TranscribeError(RuntimeError):
    pass


@dataclass
class Transcript:
    text: str
    language: str | None
    provider: str
    duration_s: float | None = None

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()


def transcribe(audio: Path, cfg: Config) -> Transcript | None:
    provider = cfg.transcribe_provider.lower()
    if provider in {"none", ""}:
        return None
    if provider == "faster-whisper":
        return _faster_whisper(audio, cfg)
    if provider == "openai":
        return _openai(audio, cfg)
    raise TranscribeError(f"unknown TRANSCRIBE_PROVIDER {cfg.transcribe_provider!r}")


def _faster_whisper(audio: Path, cfg: Config) -> Transcript:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscribeError(
            "faster-whisper not installed.  pip install faster-whisper\n"
            "Or set TRANSCRIBE_PROVIDER=openai to use the API instead."
        ) from exc

    model = WhisperModel(cfg.whisper_model, device=cfg.whisper_device,
                         compute_type=cfg.whisper_compute)
    segments, info = model.transcribe(str(audio), vad_filter=True)
    text = " ".join(s.text.strip() for s in segments).strip()
    return Transcript(
        text=text,
        language=getattr(info, "language", None),
        provider=f"faster-whisper:{cfg.whisper_model}",
        duration_s=getattr(info, "duration", None),
    )


def _openai(audio: Path, cfg: Config) -> Transcript:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise TranscribeError("openai not installed.  pip install openai") from exc

    client = OpenAI()
    with audio.open("rb") as fh:
        resp = client.audio.transcriptions.create(model="whisper-1", file=fh)
    return Transcript(text=(resp.text or "").strip(), language=None, provider="openai:whisper-1")
