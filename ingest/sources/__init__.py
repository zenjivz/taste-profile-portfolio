"""Source contract for files processed by the public snapshot."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class FetchError(RuntimeError):
    """A source manifest or media file could not be read."""


@dataclass
class FetchResult:
    shortcode: str
    url: str
    video_path: Path | None
    caption: str | None
    author: str | None
    duration_s: float | None
    posted_at: str | None
    like_count: int | None
    view_count: int | None
    image_paths: list[Path] = field(default_factory=list)
    media_kind: str = "none"
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def has_media(self) -> bool:
        return bool(self.video_path or self.image_paths)
