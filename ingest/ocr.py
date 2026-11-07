"""On-screen text from keyframes.

Default is a vision model rather than tesseract. Reel typography - script fonts, text over
busy video, heavy drop shadows, animated captions - is close to the worst case for classical
OCR, and tesseract's output on it tends to be unusable rather than merely noisy.

All keyframes go in ONE request. Per-frame calls cost ~max_frames times as much for no
gain, and batching lets the model use continuity between frames to resolve text that is
partially occluded in any single one.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import cost
from .config import Config
from .frames import Keyframe


class OCRError(RuntimeError):
    pass


@dataclass
class OnScreenText:
    per_frame: list[str]
    combined: str
    provider: str
    # Token usage for this call, or None for a provider that costs nothing (tesseract).
    # Carried on the result rather than returned alongside it so the pipeline's existing
    # cache round-trip through on_screen.json keeps working unchanged.
    usage: dict | None = None


_PROMPT = """These are keyframes from a single short-form video, in order.

For each frame, transcribe any text visible ON SCREEN - burned-in captions, product names,
price tags, storefront signage, handwritten notes, UI overlays.

Rules:
- Transcribe only text you can actually read. Never guess at partially visible words.
- Ignore Instagram's own UI chrome (like/comment counts, @handles in the corner, "Follow").
- If a frame has no readable on-screen text, return an empty string for it.
- Text repeated across consecutive frames is normal; transcribe it each time it appears.

Return one entry per frame, in order."""

_TOOL = {
    "name": "report_on_screen_text",
    "description": "Report the on-screen text found in each frame, in order.",
    "input_schema": {
        "type": "object",
        "properties": {
            "frames": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "frame_index": {"type": "integer"},
                        "text": {"type": "string"},
                    },
                    "required": ["frame_index", "text"],
                },
            }
        },
        "required": ["frames"],
    },
}


def extract_on_screen_text(frames: list[Keyframe], cfg: Config) -> OnScreenText | None:
    provider = cfg.ocr_provider.lower()
    if provider in {"none", ""} or not frames:
        return None
    if provider == "vision":
        return _vision(frames, cfg)
    if provider == "tesseract":
        return _tesseract(frames)
    raise OCRError(f"unknown OCR_PROVIDER {cfg.ocr_provider!r}")


# The four types the vision API accepts, keyed by their magic bytes.
_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)

# Base64 payloads above this are rejected by the API, so catching it here turns a 400
# into a skipped frame rather than a failed reel.
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _media_type(data: bytes) -> str | None:
    """Identify an image from its bytes. None means the API will not accept it.

    Sniffed rather than derived from the extension because the extension lies. Instagram
    serves some carousels as WebP, carousel.download_slides writes every slide as
    slide_NNN.jpg regardless, and this function previously hardcoded image/jpeg to match
    the name. The API compared the declared type against the actual bytes and rejected the
    whole request with

        messages.0.content.1.image.source.base64: <media type mismatch>

    which failed the entire reel - twenty perfectly readable slides lost to a filename.
    """
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    for magic, media in _MAGIC:
        if data.startswith(magic):
            return media
    # RIFF....WEBP - the size field sits between the two markers.
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _vision(frames: list[Keyframe], cfg: Config) -> OnScreenText:
    try:
        import anthropic
    except ImportError as exc:
        raise OCRError("anthropic not installed.  pip install anthropic") from exc

    content: list[dict] = []
    skipped: list[str] = []
    for i, kf in enumerate(frames):
        try:
            data = kf.path.read_bytes()
        except OSError as exc:
            skipped.append(f"{kf.path.name}: unreadable ({exc})")
            continue
        if not data:
            skipped.append(f"{kf.path.name}: empty file")
            continue
        if len(data) > _MAX_IMAGE_BYTES:
            skipped.append(f"{kf.path.name}: {len(data) // 1024}KB exceeds the 5MB limit")
            continue
        media = _media_type(data)
        if media is None:
            skipped.append(f"{kf.path.name}: unrecognised image format "
                           f"(first bytes {data[:4]!r})")
            continue

        # Labelled with the ORIGINAL index so a skipped frame does not shift the mapping
        # back onto per_frame below.
        label = f"Frame {i}" + (f" (t={kf.timestamp_s:.1f}s)" if kf.timestamp_s else "")
        content.append({"type": "text", "text": label})
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media,
                "data": base64.b64encode(data).decode(),
            },
        })

    if not content:
        raise OCRError(
            "no usable keyframes to send to the vision model:\n  "
            + "\n  ".join(skipped or ["(no frames supplied)"])
        )
    if skipped:
        print(f"  [ocr] skipped {len(skipped)} unusable frame(s): {skipped[0]}")

    content.append({"type": "text", "text": _PROMPT})

    # Scaled with frame count, because the output is one transcription per frame and a
    # dense carousel slide can carry a paragraph. The old flat 2048 was not enough for
    # eight frames of a text-heavy reel: the model hit the ceiling mid-tool-call, the
    # block came back with an empty input, and the reel failed.
    n_images = len(content) // 2
    max_tokens = min(16384, max(8192, 700 * n_images))

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=cfg.vision_model,
        max_tokens=max_tokens,
        tools=[_TOOL],
        tool_choice={"type": "tool", "name": "report_on_screen_text"},
        messages=[{"role": "user", "content": content}],
    )

    payload = next((b.input for b in resp.content if b.type == "tool_use"), None)
    if not payload:
        # A truncated tool_use IS present but carries an empty input, so the falsy check
        # above catches both cases and they need different fixes. Reporting "no tool_use
        # block" for a truncation sent a real debugging session chasing a model refusal
        # that never happened - say which one it actually was.
        if resp.stop_reason == "max_tokens":
            raise OCRError(
                f"vision output hit the {max_tokens}-token ceiling over {n_images} frame(s) "
                "and was cut off mid-answer, so nothing could be read back. Lower MAX_FRAMES, "
                "or raise the ceiling in ingest/ocr.py."
            )
        raise OCRError(
            f"vision model returned no usable tool_use block (stop_reason="
            f"{resp.stop_reason!r}, blocks={[b.type for b in resp.content]})"
        )

    per_frame = [""] * len(frames)
    for entry in payload.get("frames", []):
        idx = entry.get("frame_index", -1)
        if 0 <= idx < len(per_frame):
            per_frame[idx] = (entry.get("text") or "").strip()

    return OnScreenText(
        per_frame=per_frame,
        combined=_dedupe_join(per_frame),
        provider=f"anthropic:{cfg.vision_model}",
        usage=cost.Usage.from_response("on-screen-text", cfg.vision_model, resp).to_dict(),
    )


def _tesseract(frames: list[Keyframe]) -> OnScreenText:
    exe = shutil.which("tesseract")
    if not exe:
        raise OCRError("tesseract not found on PATH. Install it, or set OCR_PROVIDER=vision.")
    per_frame = []
    for kf in frames:
        proc = subprocess.run([exe, str(kf.path), "stdout"], capture_output=True, text=True)
        per_frame.append((proc.stdout or "").strip() if proc.returncode == 0 else "")
    return OnScreenText(per_frame=per_frame, combined=_dedupe_join(per_frame), provider="tesseract")


def _dedupe_join(chunks: list[str]) -> str:
    """Collapse text repeated across consecutive frames - a caption held for 4 seconds
    should appear once in the classifier's input, not four times."""
    out: list[str] = []
    for chunk in chunks:
        norm = " ".join(chunk.split()).strip()
        if norm and norm not in out:
            out.append(norm)
    return "\n".join(out)
