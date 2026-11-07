"""Environment-driven settings for the ingestion pipeline.

Every provider here is an adapter choice, so the expensive parts (transcription,
vision) can be swapped without touching pipeline code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None, *, override: bool = False) -> int:
    """Read .env into os.environ. Returns how many keys were set.

    Reads values silently and uses only the standard library.

    Real environment variables win over the file unless override=True, so a one-off
    `$env:WHISPER_MODEL = "small"` still beats what's on disk.
    """
    path = path or (REPO_ROOT / ".env")
    if not path.is_file():
        return 0

    count = 0
    for raw in path.read_text("utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key or (key in os.environ and not override):
            continue
        os.environ[key] = _parse_value(value)
        count += 1
    return count


def _parse_value(raw: str) -> str:
    """Strip surrounding quotes and trailing inline comments.

    .env.example documents every setting with trailing comments, and a copied .env
    inherits them - so `SCENE_THRESHOLD=0.25  # lower = more frames` must yield "0.25",
    not the whole line. Without this, float() blows up before the CLI can even print an
    error, which is exactly what happened on the first real .env.

    A quoted value is taken verbatim, so secrets containing '#' survive.

    In an unquoted value, '#' starts a comment when it is the first character or is
    preceded by whitespace. So 'abc#def' keeps its hash, '0.25  # note' does not, and
    '# note' alone is an empty value. A value that must genuinely begin with '#' - a hex
    colour, say - needs quoting; that is what quotes are for.
    """
    value = raw.strip()
    if not value:
        return ""

    if value[0] in "\"'":
        quote = value[0]
        end = value.find(quote, 1)
        if end != -1:
            return value[1:end]
        return value[1:]  # unterminated quote - take the rest

    cut = len(value)
    for i, ch in enumerate(value):
        if ch == "#" and (i == 0 or value[i - 1] in " \t"):
            cut = i
            break
    return value[:cut].strip()


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _flag(key: str, default: bool = False) -> bool:
    raw = _env(key)
    return raw.lower() in {"1", "true", "yes", "on"} if raw else default


@dataclass
class Config:
    # --- working dirs ---
    work_dir: Path = field(default_factory=lambda: Path(_env("WORK_DIR", "work")))
    vault_dir: Path = field(default_factory=lambda: Path(_env("VAULT_DIR", "vault")))

    # --- transcription ---
    # "faster-whisper" (local, free, no key) | "openai" (API) | "none"
    transcribe_provider: str = field(default_factory=lambda: _env("TRANSCRIBE_PROVIDER", "none"))
    whisper_model: str = field(default_factory=lambda: _env("WHISPER_MODEL", "base"))
    whisper_device: str = field(default_factory=lambda: _env("WHISPER_DEVICE", "cpu"))
    whisper_compute: str = field(default_factory=lambda: _env("WHISPER_COMPUTE", "int8"))

    # --- keyframes + on-screen text ---
    # Scene-change detection beats a fixed interval: a 30s reel with one static shot
    # yields 1 frame instead of 10 near-identical ones, and a fast-cut reel yields the
    # cuts rather than whatever happened to land on the 3s boundary.
    scene_threshold: float = field(default_factory=lambda: float(_env("SCENE_THRESHOLD", "0.25")))
    max_frames: int = field(default_factory=lambda: int(_env("MAX_FRAMES", "12")))
    fallback_interval_s: float = field(default_factory=lambda: float(_env("FALLBACK_INTERVAL_S", "2")))
    # "vision" (LLM over keyframes) | "tesseract" (local, free) | "none"
    ocr_provider: str = field(default_factory=lambda: _env("OCR_PROVIDER", "none"))

    # --- classification ---
    # "anthropic" | "none"
    classify_provider: str = field(default_factory=lambda: _env("CLASSIFY_PROVIDER", "none"))
    anthropic_model: str = field(default_factory=lambda: _env("ANTHROPIC_MODEL", "claude-sonnet-5"))
    vision_model: str = field(default_factory=lambda: _env("VISION_MODEL", "claude-sonnet-5"))

    # --- embeddings ---
    # "local" | "voyage" | "none". Defaults to none, and that is a considered default
    # rather than an unfinished one -- the feature it powers degrades to
    # related_by_cluster rather than to nothing.
    #
    # "local" runs the model on this machine: no key, no vendor, no per-reel cost, and the
    # user's notes never leave the box. Same trade the pipeline already makes for
    # transcription. "voyage" is an API and gives somewhat better vectors, at the cost of
    # a second key and a second bill -- this is the one stage that cannot point at
    # Anthropic, because the Messages API has no embedding endpoint.
    embed_provider: str = field(default_factory=lambda: _env("EMBED_PROVIDER", "none"))
    # Empty means "the provider's default", resolved in embed.model_name(). Both defaults
    # output 1024 dimensions, which is what reels.embedding is typed as; a model of a
    # different width is a migration, not a config change.
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL"))

    # --- local output ---
    write_vault: bool = field(default_factory=lambda: _flag("WRITE_VAULT", True))
    # Copy keyframes into the vault so Obsidian can embed them. Costs disk (~100 KB per
    # frame) in exchange for notes you can actually look at.
    copy_frames_to_vault: bool = field(default_factory=lambda: _flag("COPY_FRAMES_TO_VAULT", True))

    def resolve_paths(self) -> None:
        if not self.work_dir.is_absolute():
            self.work_dir = REPO_ROOT / self.work_dir
        if not self.vault_dir.is_absolute():
            self.vault_dir = REPO_ROOT / self.vault_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)


def load(*, use_dotenv: bool = True) -> Config:
    if use_dotenv:
        load_dotenv()
    cfg = Config()
    cfg.resolve_paths()
    return cfg
