"""Reel -> vector, behind an adapter, off by default.

WHAT THIS IS FOR

Not "more like this" -- that is the pleasant side effect. The load-bearing use is
duplicate detection. At 81 reels and climbing, the fact worth surfacing is "you have now
saved five versions of this same tip", and no cluster label can say that: the taxonomy is
deliberately coarse, so "Coffee" is the only thing relating two reels that might be about
the same grinder or the same five-second technique.

TWO PROVIDERS, AND THE LOCAL ONE IS THE DEFAULT CHOICE

Every other costed stage in this pipeline can point at Anthropic. This one cannot -- the
Messages API has no embedding endpoint -- so an API route here means a second vendor, a
second key and a second bill for a project whose economics are already the reason
transcription runs on local faster-whisper.

  local   BAAI/bge-large-en-v1.5 on this machine. No key, no vendor, no per-reel cost,
          and nothing leaves the box. ~1.3GB downloaded once into the same HuggingFace
          cache faster-whisper already uses, then offline forever.
  voyage  An API. Somewhat better vectors, at the cost of the above.

The privacy argument is the one that decides it: the text being embedded includes the
user's own note explaining why they saved a reel, which is the most personal field in the
system. Sending that to a third party to enable a search feature is a poor trade when a
local model does the same job.

EMBED_PROVIDER=none remains supported, and supabase/migrations/0008 ships
`related_by_cluster` so the feature degrades to something real rather than an empty panel.

THE DIMENSION IS NOT A CONFIG KNOB

reels.embedding is vector(1024). A provider returning a different width will not fit, and
the failure is a Postgres type error at insert rather than anything subtle -- which is the
right failure, but it does mean swapping to a 1536-wide provider is a migration. Checked
here too so it fails in Python with a sentence explaining itself, rather than in a driver.
"""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass

from .config import Config

# Fixed by supabase/migrations/0008_embeddings.sql.
EMBED_DIM = 1024


class EmbedError(RuntimeError):
    pass


@dataclass
class Embedding:
    vector: list[float]
    model: str

    def __post_init__(self) -> None:
        if len(self.vector) != EMBED_DIM:
            raise EmbedError(
                f"{self.model} returned a {len(self.vector)}-dimensional vector but "
                f"reels.embedding is vector({EMBED_DIM}). Changing the width is a "
                f"migration, not a config change -- see 0008_embeddings.sql."
            )


def text_for(record) -> str:
    """What actually gets embedded, and in what order.

    Headline and summary first because they are the model's own compression of the reel
    and carry the most meaning per token. The user's note is included for the reason 0003
    gives -- it is the only signal describing why the reel was kept -- but it is short, so
    it never dominates.

    The transcript is deliberately TRUNCATED rather than omitted. A three-minute reel's
    transcript is thousands of tokens of speech-to-text; embedding all of it drags the
    vector toward "someone talking" and away from what the reel is about. The first slice
    is where the hook and the subject are.
    """
    parts = [
        (record.headline or "").strip(),
        (record.summary or "").strip(),
        (record.user_note or "").strip(),
        " ".join(record.topics or []),
        " ".join(record.products or []),
        " ".join(record.places or []),
        (record.on_screen_text or "").strip()[:600],
        (record.transcript or "").strip()[:1200],
    ]
    return "\n".join(p for p in parts if p).strip()


# Per-provider defaults, so EMBED_MODEL can be left empty and still be correct. Both
# output 1024 dimensions, which is what reels.embedding is typed as -- that is why these
# two models specifically, not because they are the best of their kind.
PROVIDER_DEFAULT_MODEL = {
    "voyage": "voyage-3.5",
    "local": "BAAI/bge-large-en-v1.5",
}

# bge models are trained asymmetrically: a search query carries an instruction prefix and
# a stored document does not. Same distinction Voyage draws with input_type, arrived at
# from the other direction -- and just as silent when got wrong, since results stay
# plausible and merely get worse.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

# Loaded models, kept for the life of the process. A local model is ~1.3GB and takes
# seconds to load; the backfill calls embed() once per reel, so loading per call would
# mean 102 loads of the same file and a backfill measured in hours instead of a minute.
_LOADED: dict[str, object] = {}


def model_name(cfg: Config) -> str:
    """The model to use, resolving an empty EMBED_MODEL to the provider's default.

    Also catches the one mistake this two-provider setup invites: switching
    EMBED_PROVIDER and forgetting EMBED_MODEL, so a Voyage model name gets handed to a
    local loader that will try to download a repo of that name and fail somewhere deep in
    a networking stack. Better to say so here.
    """
    provider = (cfg.embed_provider or "none").lower()
    configured = (cfg.embed_model or "").strip()
    default = PROVIDER_DEFAULT_MODEL.get(provider, "")

    if not configured:
        return default
    if provider == "local" and configured.lower().startswith("voyage"):
        raise EmbedError(
            f"EMBED_PROVIDER=local but EMBED_MODEL={configured!r} is a Voyage model.\n"
            f"Clear EMBED_MODEL to use {default!r}, or name a local one."
        )
    if provider == "voyage" and "/" in configured:
        raise EmbedError(
            f"EMBED_PROVIDER=voyage but EMBED_MODEL={configured!r} looks like a local "
            f"model repo. Clear EMBED_MODEL to use {default!r}."
        )
    return configured


def missing_credential(cfg: Config) -> str | None:
    """Why this provider cannot run yet, or None if it can.

    Separate from embed() so the pipeline can tell "switched on but not wired up yet"
    apart from "tried and failed". The first is a normal state while a key is being
    obtained -- or a model downloaded -- and deserves a skip; the second is a real
    failure and deserves a mark.
    """
    provider = (cfg.embed_provider or "none").lower()
    if provider in {"none", ""}:
        return None
    if provider == "voyage" and not os.environ.get("VOYAGE_API_KEY"):
        return "EMBED_PROVIDER=voyage but VOYAGE_API_KEY is not set"
    if provider == "local" and importlib.util.find_spec("sentence_transformers") is None:
        # find_spec rather than a real import: importing sentence_transformers pulls in
        # torch, which costs ~25 seconds the first time in a process. This function is
        # called on every ingest and by the test suite, and it only needs to answer "is
        # the package there?" -- a question that does not require loading it.
        #
        # A missing package is the same kind of state as a missing key: switched on, not
        # usable yet, and not worth failing a reel over.
        return ("EMBED_PROVIDER=local but sentence-transformers is not installed "
                "(pip install sentence-transformers)")
    return None


def embed(text: str, cfg: Config) -> Embedding | None:
    """Embed one stored document. Returns None when embedding is switched off."""
    return _dispatch(text, cfg, is_query=False)


def embed_query(text: str, cfg: Config) -> Embedding | None:
    """Embed a search string rather than a stored document.

    Separate function rather than a flag, because the asymmetry is easy to forget and
    silent when got wrong -- results stay plausible and get quietly worse.
    """
    return _dispatch(text, cfg, is_query=True)


def _dispatch(text: str, cfg: Config, *, is_query: bool) -> Embedding | None:
    provider = (cfg.embed_provider or "none").lower()
    if provider in {"none", ""} or not (text or "").strip():
        return None
    if provider == "voyage":
        return _voyage(text, cfg, is_query=is_query)
    if provider == "local":
        return _local(text, cfg, is_query=is_query)
    raise EmbedError(f"unknown EMBED_PROVIDER {cfg.embed_provider!r}")


def _voyage(text: str, cfg: Config, *, is_query: bool) -> Embedding:
    try:
        import voyageai
    except ImportError as exc:
        raise EmbedError(
            "voyageai not installed.  pip install voyageai\n"
            "Or set EMBED_PROVIDER=local, which needs no key and no vendor."
        ) from exc

    if not os.environ.get("VOYAGE_API_KEY"):
        raise EmbedError("VOYAGE_API_KEY is not set, but EMBED_PROVIDER=voyage")

    name = model_name(cfg)
    client = voyageai.Client()
    res = client.embed([text], model=name,
                       input_type="query" if is_query else "document",
                       output_dimension=EMBED_DIM)
    return Embedding(vector=list(res.embeddings[0]), model=name)


def _local(text: str, cfg: Config, *, is_query: bool) -> Embedding:
    """Embed on this machine. No key, no vendor, no per-reel cost, nothing leaves the box.

    The same trade the pipeline already makes for transcription: faster-whisper runs here
    rather than at an API because the economics of a per-reel charge did not justify
    themselves. The argument is stronger for embeddings, because the text being sent is
    the user's own note explaining why they saved something -- the most personal field in
    the system.
    """
    name = model_name(cfg)
    model = _load_local(name)

    payload = text
    if is_query and "bge" in name.lower():
        payload = BGE_QUERY_PREFIX + text

    # normalize_embeddings=True is what bge expects for cosine retrieval, and it makes the
    # similarity numbers /reel displays comparable between the two providers.
    vector = model.encode(payload, normalize_embeddings=True, show_progress_bar=False)
    return Embedding(vector=[float(x) for x in vector], model=name)


def _load_local(name: str):
    if name in _LOADED:
        return _LOADED[name]
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise EmbedError(
            "sentence-transformers not installed.  pip install sentence-transformers\n"
            "Or set EMBED_PROVIDER=none -- /reel falls back to related_by_cluster."
        ) from exc
    # First call downloads the model (~1.3GB for the default) into the same HuggingFace
    # cache faster-whisper already uses. Every call after that is offline.
    _LOADED[name] = SentenceTransformer(name)
    return _LOADED[name]
