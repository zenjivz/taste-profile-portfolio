"""Read a local JSON manifest, media file, or image directory."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import url2pathname

from . import FetchError, FetchResult

# Extensions treated as slides when a manifest names a directory or a bare path is passed.
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}

# Anything that is not safe in a filename or a wikilink. The shortcode becomes a work/
# directory name and a vault path, so it has to survive both.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _to_path(url: str) -> Path:
    """Accept file:// URLs and bare paths alike.

    A bare path is accepted because the CLI's other half is a human typing, and requiring
    file:// for a local file is friction with no payoff.
    """
    raw = (url or "").strip()
    if not raw:
        raise FetchError("empty path")
    if raw.startswith("file://"):
        parsed = urlparse(raw)
        if parsed.netloc not in {"", "localhost"}:
            raise FetchError("only local file URIs are supported")
        raw = url2pathname(parsed.path)
    return Path(raw).expanduser()


def shortcode_from_url(url: str) -> str:
    """A stable id for a local file: the manifest's `id`, else the filename stem.

    Derived rather than random because the pipeline is resumable -- `work/<shortcode>/`
    has to be the same directory on a re-run, or every retry starts from nothing.
    """
    path = _to_path(url)

    if path.suffix.lower() == ".json" and path.is_file():
        try:
            data = json.loads(path.read_text("utf-8", errors="replace"))
        except ValueError as exc:
            raise FetchError(f"{path.name} is not valid JSON: {exc}") from exc
        if isinstance(data, dict) and str(data.get("id", "")).strip():
            return _slug(str(data["id"]))

    stem = path.stem if path.suffix else path.name
    if not stem:
        raise FetchError(f"could not derive an id from {url!r}")
    return _slug(stem)


def _slug(value: str) -> str:
    cleaned = _UNSAFE.sub("-", value.strip()).strip("-.")
    if not cleaned:
        raise FetchError(f"id {value!r} has no usable characters")
    return cleaned


def _resolve_media(base: Path, names: Any) -> list[Path]:
    """Resolve manifest media entries against the manifest's directory.

    A named file that does not exist is an error, not a skip: silently ingesting a post
    with its images missing produces a confidently wrong classification, which is worse
    than a failed job.
    """
    if not names:
        return []
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, (list, tuple)):
        raise FetchError(f"expected a filename or list of filenames, got {type(names).__name__}")

    out = []
    for name in names:
        candidate = Path(str(name)).expanduser()
        resolved = candidate if candidate.is_absolute() else base / candidate
        if not resolved.is_file():
            raise FetchError(f"manifest names {name!r} but {resolved} does not exist")
        out.append(resolved)
    return out


def fetch(url: str, cfg: Any) -> FetchResult:
    """Read a manifest or a bare media file into the same shape a scraper would return."""
    path = _to_path(url)
    if not path.exists():
        raise FetchError(f"{path} does not exist")

    if path.suffix.lower() == ".json":
        return _from_manifest(path, url)
    if path.is_dir():
        return _from_directory(path, url)
    return _from_media(path, url)


def _from_manifest(path: Path, url: str) -> FetchResult:
    try:
        data = json.loads(path.read_text("utf-8", errors="replace"))
    except ValueError as exc:
        raise FetchError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise FetchError(f"{path.name} must contain a JSON object, got {type(data).__name__}")

    base = path.parent
    videos = _resolve_media(base, data.get("video"))
    images = _resolve_media(base, data.get("images"))

    return FetchResult(
        shortcode=shortcode_from_url(str(path)),
        # The manifest may record where the post originally came from. That is what the
        # vault should link to; the local path is an implementation detail of ingestion.
        url=str(data.get("url") or url),
        video_path=videos[0] if videos else None,
        caption=_clean(data.get("caption")),
        author=_clean(data.get("author")),
        duration_s=_number(data.get("duration_s")),
        posted_at=_clean(data.get("posted_at")),
        like_count=_int(data.get("like_count")),
        view_count=_int(data.get("view_count")),
        image_paths=images,
        media_kind=_kind(videos, images),
        raw={"source": "local", "manifest": str(path), **data},
    )


def _from_directory(path: Path, url: str) -> FetchResult:
    """A folder of images is a carousel. Sorted by name so slide order is reproducible."""
    images = sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    if not images:
        raise FetchError(f"{path} contains no images")
    return FetchResult(
        shortcode=shortcode_from_url(str(path)),
        url=url,
        video_path=None,
        caption=_sidecar_caption(path / path.name),
        author=None,
        duration_s=None,
        posted_at=None,
        like_count=None,
        view_count=None,
        image_paths=images,
        media_kind="images",
        raw={"source": "local", "directory": str(path)},
    )


def _from_media(path: Path, url: str) -> FetchResult:
    suffix = path.suffix.lower()
    if suffix not in VIDEO_SUFFIXES and suffix not in IMAGE_SUFFIXES:
        raise FetchError(
            f"{path.name} is not a recognised media file. "
            f"Pass a .json manifest, a directory of images, or one of: "
            f"{', '.join(sorted(VIDEO_SUFFIXES | IMAGE_SUFFIXES))}"
        )
    is_video = suffix in VIDEO_SUFFIXES
    return FetchResult(
        shortcode=shortcode_from_url(str(path)),
        url=url,
        video_path=path if is_video else None,
        caption=_sidecar_caption(path),
        author=None,
        duration_s=None,
        posted_at=None,
        like_count=None,
        view_count=None,
        image_paths=[] if is_video else [path],
        media_kind="video" if is_video else "images",
        raw={"source": "local", "path": str(path)},
    )


def _sidecar_caption(path: Path) -> str | None:
    """`clip.mp4` takes its caption from `clip.txt`, if one is sitting beside it."""
    sidecar = path.with_suffix(".txt")
    if sidecar.is_file():
        return _clean(sidecar.read_text("utf-8", errors="replace"))
    return None


def _kind(videos: list[Path], images: list[Path]) -> str:
    if videos:
        return "video"
    return "images" if images else "none"


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
