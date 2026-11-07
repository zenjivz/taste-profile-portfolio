"""Audio extraction and keyframe sampling via ffmpeg.

On keyframe strategy: the original proposal was a screenshot every 3 seconds. Scene-change
detection is strictly better for the same money. A 30s reel holding one static shot gives
1 useful frame instead of 10 near-duplicates; a fast-cut reel gives the actual cuts rather
than whatever happened to land on the interval boundary. Since every frame costs a vision
call downstream, redundant frames are the dominant avoidable cost in this pipeline.

Fixed-interval sampling remains as a fallback for reels where scene detection finds
nothing (a single continuous take with no cuts).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import Config


class FrameError(RuntimeError):
    pass


_PTS = re.compile(r"pts_time:([0-9.]+)")


@dataclass
class Keyframe:
    path: Path
    timestamp_s: float | None


def _require(tool: str) -> str:
    exe = shutil.which(tool)
    if not exe:
        raise FrameError(
            f"{tool} not found on PATH. Install ffmpeg - see docs/ingestion-setup.md"
        )
    return exe


def extract_audio(video: Path, out_dir: Path) -> Path | None:
    """16 kHz mono WAV - what Whisper wants, and small enough to keep around.

    Returns None when the video carries no audio track at all. That is a normal reel, not
    a broken one: plenty are captioned video over a muted or stripped soundtrack, and one
    such reel failed its whole job here on

        Output file does not contain any stream
        Error opening output file ... audio.wav

    which reads like a disk or path problem and is nothing of the sort. A silent video
    should skip transcription and keep its caption and on-screen text, which are the
    signals that were carrying it anyway.
    """
    ffmpeg = _require("ffmpeg")
    audio = out_dir / "audio.wav"
    if audio.exists():
        return audio
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(audio)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not audio.exists():
        stderr = proc.stderr or ""
        if "does not contain any stream" in stderr or "Output file is empty" in stderr:
            return None
        raise FrameError(f"audio extraction failed:\n{_salient_error(stderr)}")
    return audio


def _salient_error(stderr: str) -> str:
    """Pull the lines that say what went wrong out of ffmpeg's wall of output.

    ffmpeg prints the full stream layout before every error, so a raw tail is mostly
    codec metadata. Callers get the error lines, or the tail only as a fallback.
    """
    lines = [ln.strip() for ln in (stderr or "").splitlines()]
    hits = [ln for ln in lines
            if ("error" in ln.lower() or "failed" in ln.lower() or "invalid" in ln.lower())
            and "error code" not in ln.lower()]
    if hits:
        seen, out = set(), []
        for ln in hits:
            if ln not in seen:
                seen.add(ln)
                out.append(ln)
        return "\n".join(out[:6])
    return "\n".join(ln for ln in lines[-6:] if ln)


def _run_frames(video: Path, out_dir: Path, vf: str) -> tuple[list[Path], list[float]]:
    ffmpeg = _require("ffmpeg")
    for stale in out_dir.glob("frame_*.jpg"):
        stale.unlink()
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", str(video), "-vf", vf, "-vsync", "vfr", "-q:v", "3",
         # Instagram serves VP9 as limited-range yuv420p(tv). ffmpeg's mjpeg encoder
         # rejects non-full-range input outright ("ff_frame_thread_encoder_init failed"),
         # so every frame extraction fails without this. Observed 2026-07-30 on a real
         # reel; not an edge case - it is how Instagram encodes.
         "-pix_fmt", "yuvj420p",
         str(out_dir / "frame_%03d.jpg")],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise FrameError(f"frame extraction failed:\n{_salient_error(proc.stderr)}")
    frames = sorted(out_dir.glob("frame_*.jpg"))
    times = [float(m) for m in _PTS.findall(proc.stderr or "")]
    return frames, times


def extract_keyframes(video: Path, out_dir: Path, cfg: Config) -> list[Keyframe]:
    """Scene-change frames, falling back to fixed interval, capped at cfg.max_frames."""
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    times_path = frames_dir / "timestamps.json"

    existing = sorted(frames_dir.glob("frame_*.jpg"))
    if existing:
        # Timestamps are parsed out of ffmpeg's showinfo stderr, which only exists during
        # extraction. Without persisting them, every cached re-run silently downgraded
        # every frame to timestamp_s = None - and since re-runs are the common case, the
        # timestamps were almost never stored.
        cached_times: dict[str, float] = {}
        if times_path.is_file():
            try:
                cached_times = json.loads(times_path.read_text("utf-8"))
            except (ValueError, OSError):
                cached_times = {}
        return [Keyframe(p, cached_times.get(p.name))
                for p in existing[: cfg.max_frames]]

    frames, times = _run_frames(
        video, frames_dir,
        f"select='gt(scene,{cfg.scene_threshold})',showinfo",
    )

    if len(frames) < 2:
        # Single continuous take - scene detection has nothing to find.
        frames, times = _run_frames(
            video, frames_dir,
            f"fps=1/{cfg.fallback_interval_s},showinfo",
        )

    if len(frames) > cfg.max_frames:
        # Sample evenly across the reel rather than truncating to the opening seconds,
        # where a product reveal is least likely to be.
        step = len(frames) / cfg.max_frames
        picked = [frames[int(i * step)] for i in range(cfg.max_frames)]
        for f in frames:
            if f not in picked:
                f.unlink(missing_ok=True)
        frames = picked
        times = times[: len(frames)]

    keyframes = [
        Keyframe(p, times[i] if i < len(times) else None)
        for i, p in enumerate(frames)
    ]
    try:
        times_path.write_text(
            json.dumps({k.path.name: k.timestamp_s for k in keyframes}),
            encoding="utf-8",
        )
    except OSError:
        pass  # a lost cache file costs a re-extract, not correctness
    return keyframes
