"""Process a local source into an Obsidian note.

Every stage is resumable. Intermediate artefacts land in work/<shortcode>/ and are reused
on re-run, so a failure in transcription does not reopen every output and a failure in
classification does not re-transcribe. Re-running a fully-ingested reel is a no-op that
still rewrites the vault note, which makes the vault safe to delete and regenerate.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from vault_writer import ReelRecord, Taxonomy, write_dashboard, write_reel
from vault_writer.corrections import Corrections
from vault_writer.entities import EntityResolver
from vault_writer.models import (
    SOURCE_AUDIO_TRANSCRIPT,
    SOURCE_CLASSIFIER,
    SOURCE_KEYFRAME_OCR,
    SOURCE_LOCAL_CAPTION,
    SOURCE_LOCAL_MEDIA,
    SOURCE_USER_CORRECTION,
    SOURCE_USER_NOTE,
)

from . import classify as classify_mod
from . import cost as cost_mod
from . import embed as embed_mod
from .sources import local as fetch_mod
from . import frames as frames_mod
from . import ocr as ocr_mod
from . import transcribe as transcribe_mod
from .config import Config


@dataclass
class StageResult:
    name: str
    ok: bool
    seconds: float
    detail: str = ""
    skipped: bool = False


@dataclass
class IngestResult:
    url: str
    shortcode: str
    stages: list[StageResult] = field(default_factory=list)
    record: ReelRecord | None = None
    note_path: Path | None = None
    error: str | None = None
    ledger: "cost_mod.Ledger" = field(default_factory=lambda: cost_mod.Ledger())

    @property
    def ok(self) -> bool:
        return self.error is None

    def summary_lines(self) -> list[str]:
        out = [f"{self.shortcode}  {self.url}"]
        for s in self.stages:
            mark = "skip" if s.skipped else ("ok" if s.ok else "FAIL")
            out.append(f"  [{mark:>4}] {s.name:<16} {s.seconds:6.2f}s  {s.detail}")
        total = self.ledger.total_usd
        if total is not None:
            stages = " ".join(f"{k}=${v['usd']:.4f}" for k, v in self.ledger.to_detail().items()
                              if v.get("usd") is not None)
            out.append(f"  [cost] ${total:.4f}  {stages}")
        if self.error:
            out.append(f"  ERROR: {self.error}")
        return out


def _usage(stage: str, blob: dict | None) -> "cost_mod.Usage | None":
    """Rebuild a Usage from the dict a stage carried back, or None.

    None is the honest answer for a cached stage: re-reading transcript.json or
    on_screen.json costs nothing, and charging the reel again for a call that did not
    happen this run would make the corpus total wrong in the direction nobody checks.
    """
    if not blob:
        return None
    return cost_mod.Usage(
        stage=stage,
        model=blob.get("model", ""),
        input_tokens=blob.get("in", 0) or 0,
        output_tokens=blob.get("out", 0) or 0,
        usd=blob.get("usd"),
    )


def _sample_evenly(items: list, cap: int) -> list:
    """Pick at most `cap` items spread across the sequence, always keeping first and last.

    Carousels routinely run 15-20 slides against a max_frames of 12, so which ones get
    dropped is a real editorial choice, not a rounding detail.
    """
    if cap <= 0 or len(items) <= cap:
        return list(items)
    if cap == 1:
        return [items[0]]
    step = (len(items) - 1) / (cap - 1)
    return [items[round(i * step)] for i in range(cap)]


class _Timer:
    def __init__(self, result: IngestResult, name: str):
        self.result, self.name = result, name

    def __enter__(self):
        self.t0 = time.monotonic()
        self.stage = StageResult(self.name, True, 0.0)
        return self.stage

    def __exit__(self, exc_type, exc, tb):
        self.stage.seconds = time.monotonic() - self.t0
        if exc is not None:
            self.stage.ok = False
            self.stage.detail = f"{exc_type.__name__}: {exc}"
        self.result.stages.append(self.stage)
        return False


def ingest(url: str, cfg: Config, taxonomy: Taxonomy | None = None,
           note: str | None = None, corrections: Corrections | None = None) -> IngestResult:
    # Must be inside the guard: the worker calls this in a loop, and one malformed URL
    # in the queue should fail that job, not kill the process draining the queue.
    result = IngestResult(url=url, shortcode="?")
    try:
        code = fetch_mod.shortcode_from_url(url)
        result.shortcode = code
    except Exception as exc:  # noqa: BLE001
        result.error = f"{type(exc).__name__}: {exc}"
        return result

    work = cfg.work_dir / code
    work.mkdir(parents=True, exist_ok=True)

    try:
        # --- 1. fetch video + caption -------------------------------------
        with _Timer(result, "fetch") as st:
            fetched = fetch_mod.fetch(url, cfg)
            media = (f"video" if fetched.video_path
                     else f"{len(fetched.image_paths)} image(s)" if fetched.image_paths
                     else "none")
            st.detail = (f"caption={'yes' if fetched.caption else 'no'} "
                         f"media={media} author={fetched.author or '?'}")

        record = ReelRecord(
            reel_video_id=code,
            url=fetched.url,
            shared_at=datetime.now(timezone.utc),
            sender_id="local-cli",
            author=fetched.author,
            media_kind=fetched.media_kind,
            duration_s=fetched.duration_s,
            posted_at=fetched.posted_at,
            like_count=fetched.like_count,
            view_count=fetched.view_count,
        )
        result.record = record

        if note and note.strip():
            record.user_note = note.strip()
            record.attribute("user_note", SOURCE_USER_NOTE)

        if fetched.caption:
            record.caption = fetched.caption
            record.attribute("caption", SOURCE_LOCAL_CAPTION)

        # --- 2. audio + transcript ----------------------------------------
        transcript = None
        cached_tx = work / "transcript.json"
        with _Timer(result, "transcribe") as st:
            if cfg.transcribe_provider.lower() in {"none", ""}:
                st.skipped, st.detail = True, "TRANSCRIBE_PROVIDER=none"
            elif not fetched.video_path:
                st.skipped, st.detail = True, (
                    "image post - no audio" if fetched.image_paths else "no video file")
            elif cached_tx.exists():
                data = json.loads(cached_tx.read_text("utf-8"))
                transcript = transcribe_mod.Transcript(**data)
                st.detail = f"cached, {len(transcript.text)} chars"
            else:
                audio = frames_mod.extract_audio(fetched.video_path, work)
                if audio is None:
                    st.skipped, st.detail = True, "video has no audio track"
                    transcript = None
                else:
                    transcript = transcribe_mod.transcribe(audio, cfg)
                if transcript:
                    cached_tx.write_text(json.dumps(asdict(transcript)), encoding="utf-8")
                    st.detail = f"{len(transcript.text)} chars via {transcript.provider}"

        if transcript and not transcript.is_empty:
            record.transcript = transcript.text
            record.attribute("transcript", SOURCE_AUDIO_TRANSCRIPT)

        # --- 3. keyframes + on-screen text --------------------------------
        keyframes: list = []
        with _Timer(result, "keyframes") as st:
            if fetched.video_path:
                keyframes = frames_mod.extract_keyframes(fetched.video_path, work, cfg)
                st.detail = f"{len(keyframes)} frames"
            elif fetched.image_paths:
                # Carousel slides are already the frames - no scene detection to do.
                # When there are more slides than the vision budget allows, sample evenly
                # rather than truncating to the first N, for the same reason
                # extract_keyframes does: the end of a carousel is where the payoff lives
                # ("swipe for the result"), and head-truncation drops it every time. On the
                # 18-slide reference post the old behaviour silently discarded slides 13-18.
                picked = _sample_evenly(fetched.image_paths, cfg.max_frames)
                keyframes = [frames_mod.Keyframe(p, None) for p in picked]
                st.detail = (f"{len(keyframes)} slide(s)"
                             + (f" (sampled from {len(fetched.image_paths)})"
                                if len(fetched.image_paths) > cfg.max_frames else ""))
            else:
                st.skipped, st.detail = True, "no media"

        on_screen = None
        cached_ocr = work / "on_screen.json"
        with _Timer(result, "on-screen-text") as st:
            if cfg.ocr_provider.lower() in {"none", ""}:
                st.skipped, st.detail = True, "OCR_PROVIDER=none"
            elif not keyframes:
                st.skipped, st.detail = True, "no keyframes"
            elif cached_ocr.exists():
                on_screen = ocr_mod.OnScreenText(**json.loads(cached_ocr.read_text("utf-8")))
                st.detail = "cached"
            else:
                on_screen = ocr_mod.extract_on_screen_text(keyframes, cfg)
                if on_screen:
                    cached_ocr.write_text(json.dumps(asdict(on_screen)), encoding="utf-8")
                    st.detail = f"{len(on_screen.combined)} chars via {on_screen.provider}"

        if on_screen:
            result.ledger.add(_usage("on-screen-text", getattr(on_screen, "usage", None)))
        if on_screen and on_screen.combined.strip():
            record.on_screen_text = on_screen.combined
            record.attribute("on_screen_text", SOURCE_KEYFRAME_OCR)

        # Slides are scraped just as hard as video is - harder, since carousel.py reads the
        # post page directly. Attributing only the video case left every carousel looking
        # compliant in `select ... where depends_on_non_compliant_source`, which is the one
        # query this project promises stays accurate.
        if fetched.has_media:
            record.attribute("url", SOURCE_LOCAL_MEDIA)

        # --- 4. classify, then force label reuse ---------------------------
        tax = taxonomy or Taxonomy.from_vault(cfg.vault_dir, drift_log=cfg.vault_dir / "drift.jsonl")
        with _Timer(result, "classify") as st:
            if cfg.classify_provider.lower() in {"none", ""}:
                st.skipped, st.detail = True, "CLASSIFY_PROVIDER=none"
            elif not record.has_classifiable_content:
                st.skipped, st.detail = True, "no signal to classify"
            else:
                cls = classify_mod.classify(
                    caption=record.caption,
                    transcript=record.transcript,
                    on_screen=record.on_screen_text,
                    vocabulary=sorted(tax.canonicals.values()),
                    cfg=cfg,
                    note=record.user_note,
                )
                if cls:
                    result.ledger.add(_usage("classify", cls.usage))
                    record.headline = cls.headline
                    record.summary = cls.summary
                    record.products = cls.products
                    record.places = cls.places
                    # The model's labels are a proposal. The taxonomy decides.
                    record.topics = tax.resolve_all(cls.topics) if cls.topics else []
                    for f in ("summary", "topics", "products", "places"):
                        record.attribute(f, SOURCE_CLASSIFIER)
                    st.detail = (f"topics={record.topics} products={len(cls.products)} "
                                 f"signals={cls.used_signals}")

        # --- 4b. the human overrules ---------------------------------------
        # Applied outside the classify guard so a correction still lands when
        # CLASSIFY_PROVIDER=none or the model returned nothing. A correction is a decision
        # someone made; it should not be contingent on a model having run.
        #
        # Resolved through the taxonomy like any other label, so a correction typed as
        # "video editing" collapses into Editing instead of minting a rival cluster -
        # hand-typed labels are exactly where fragmentation would otherwise creep back in.
        fixes = corrections if corrections is not None else Corrections.load()
        fix = fixes.for_reel(code)
        if fix:
            before = list(record.topics)
            proposed = fixes.apply(code, record.topics)
            record.topics = tax.resolve_all(proposed) if proposed else []
            if record.topics != before:
                record.attribute("topics", SOURCE_USER_CORRECTION)
            result.stages.append(StageResult(
                "correction", True, 0.0,
                f"{before} → {record.topics}"
                + (f"  ({fix.note})" if fix.note else ""),
            ))

        # --- 4c. resolve products and places into canonical entities -------
        #
        # After corrections, not before: a correction can only change topics today, but
        # placing this stage last means it stays correct the day corrections learn to
        # touch products too.
        #
        # The raw arrays are left alone. record.products stays exactly what the model
        # said; product_entities is what the resolver decided. See ReelRecord.
        with _Timer(result, "entities") as st:
            if not (record.products or record.places):
                st.skipped, st.detail = True, "no products or places"
            else:
                drift = cfg.vault_dir / "drift.jsonl"
                prod = EntityResolver.load("product", drift_log=drift)
                place = EntityResolver.load("place", drift_log=drift)
                record.product_entities = prod.resolve_all(record.products)
                record.place_entities = place.resolve_all(record.places)
                collapsed = ((len(record.products) - len(record.product_entities))
                             + (len(record.places) - len(record.place_entities)))
                st.detail = (f"{len(record.product_entities)} product(s), "
                             f"{len(record.place_entities)} place(s)"
                             + (f", {collapsed} collapsed" if collapsed else ""))

        # --- 4d. embed ------------------------------------------------------
        #
        # NON-FATAL, unlike every stage above it, and the asymmetry is deliberate.
        #
        # Transcription and vision feed the classifier, so losing one changes the answer
        # and the reel should fail loudly. An embedding feeds nothing - it is computed
        # last, from a record that is already complete, and `related_by_cluster` exists
        # precisely so its absence degrades rather than breaks.
        #
        # Letting it raise meant a vector provider being down, rate-limited, or simply
        # missing its key would discard the fetch, the transcript, the vision pass and the
        # classification that had already succeeded and already cost money - the row would
        # never reach Postgres at all. Trading a completed reel for a missing nice-to-have
        # is never the right exchange, so this stage swallows its own failure and says so.
        embedding = None
        with _Timer(result, "embed") as st:
            provider = cfg.embed_provider.lower()
            if provider in {"none", ""}:
                # Not a failure and not really a skip either -- this is the supported
                # default, and /reel falls back to related_by_cluster.
                st.skipped, st.detail = True, "EMBED_PROVIDER=none (cluster fallback in use)"
            elif (missing := embed_mod.missing_credential(cfg)):
                # Configured but not usable yet. A skip, not a failure: the switch being
                # on ahead of the key is a normal intermediate state, and it must not put
                # a [FAIL] line in every drain, because a failure everyone learns to
                # ignore is worse than no failure at all.
                st.skipped, st.detail = True, missing
            else:
                text = embed_mod.text_for(record)
                if not text:
                    st.skipped, st.detail = True, "nothing to embed"
                else:
                    try:
                        embedding = embed_mod.embed(text, cfg)
                        st.detail = (f"{len(embedding.vector)}d via {embedding.model}"
                                     if embedding else "provider returned nothing")
                    except Exception as exc:  # noqa: BLE001
                        st.ok = False
                        st.detail = (f"{type(exc).__name__}: {exc} "
                                     "- reel kept, neighbours fall back to clusters")

        # --- 5. persist ----------------------------------------------------
        with _Timer(result, "vault") as st:
            if not cfg.write_vault:
                st.skipped, st.detail = True, "WRITE_VAULT=0"
            else:
                # Frames live under work/ and Obsidian cannot embed anything outside the
                # vault, so copy them in. Without this the notes are walls of text about
                # videos you cannot see, which defeats a visual medium.
                if keyframes and cfg.copy_frames_to_vault:
                    media_dir = cfg.vault_dir / "media" / code
                    media_dir.mkdir(parents=True, exist_ok=True)
                    names = []
                    for i, kf in enumerate(keyframes):
                        dest_img = media_dir / f"{code}_{i:03d}.jpg"
                        if not dest_img.exists():
                            try:
                                dest_img.write_bytes(kf.path.read_bytes())
                            except OSError:
                                continue
                        names.append(f"media/{code}/{dest_img.name}")
                    record.frame_files = names

                result.note_path = write_reel(record, cfg.vault_dir, tax)
                write_dashboard(cfg.vault_dir)
                st.detail = str(result.note_path.relative_to(cfg.vault_dir.parent))

        (work / "manifest.json").write_text(json.dumps({
            "shortcode": code,
            "url": fetched.url,
            "ingested_at": datetime.now(timezone.utc).isoformat(),
            "provenance": record.provenance,
            "topics": record.topics,
            "products": record.products,
            "places": record.places,
            "has_caption": bool(record.caption),
            "has_transcript": bool(record.transcript),
            "has_on_screen_text": bool(record.on_screen_text),
        }, indent=2), encoding="utf-8")

    except Exception as exc:  # noqa: BLE001 - the CLI reports, it does not crash
        result.error = f"{type(exc).__name__}: {exc}"

    return result
