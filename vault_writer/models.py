"""The record that flows through the pipeline, and where each field came from.

Provenance is not decoration. Four of the five plausible sources for a reel's content
carry different permissions (see ../CLAUDE.md), and one of them - oEmbed - is prohibited
outright. Recording the source per field is what lets a compliance question be answered
by a query instead of an excavation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Where a field's value came from. Keep this list closed: an unrecognised source
# should be a loud failure, not a silent string.
SOURCE_WEBHOOK_TITLE = "webhook.attachment.title"
SOURCE_WEBHOOK_URL = "webhook.attachment.url"
SOURCE_AUDIO_TRANSCRIPT = "derived.audio_transcript"
SOURCE_KEYFRAME_OCR = "derived.keyframe_ocr"
SOURCE_CLASSIFIER = "derived.classifier"
SOURCE_USER_NOTE = "user.note"
SOURCE_LOCAL_CAPTION = "local.caption"
SOURCE_LOCAL_MEDIA = "local.media"
SOURCE_SYNTHETIC = "sample.fixture"
# A label a human fixed by hand. Distinct from the classifier's own output because
# "which labels did a person actually decide?" must stay a one-line query - the same
# reason scraped sources are named apart from compliant ones.
SOURCE_USER_CORRECTION = "user.correction"

# Preserve provenance labels when opening notes created by earlier versions.
SOURCE_SCRAPED_CAPTION = "scraped.caption"
SOURCE_SCRAPED_MEDIA = "scraped.media"

NON_COMPLIANT_SOURCES = frozenset({SOURCE_SCRAPED_CAPTION, SOURCE_SCRAPED_MEDIA})

VALID_SOURCES = frozenset({
    SOURCE_WEBHOOK_TITLE,
    SOURCE_WEBHOOK_URL,
    SOURCE_AUDIO_TRANSCRIPT,
    SOURCE_KEYFRAME_OCR,
    SOURCE_CLASSIFIER,
    SOURCE_USER_NOTE,
    SOURCE_USER_CORRECTION,
    SOURCE_LOCAL_CAPTION,
    SOURCE_LOCAL_MEDIA,
    SOURCE_SYNTHETIC,
}) | NON_COMPLIANT_SOURCES

# Still deliberately absent: any oEmbed source. oEmbed is a *separate* prohibition with
# its own App Review gate, and nothing in the current pipeline needs it - the scraped
# caption supersedes it. Do not add one without a reason.


@dataclass
class ReelRecord:
    """One shared reel, from webhook receipt through to vault note."""

    # --- observed, straight off the webhook ---
    reel_video_id: str
    url: str
    shared_at: datetime
    sender_id: str
    title: str | None = None

    # --- derived; empty until something fills them ---
    summary: str | None = None
    caption: str | None = None
    transcript: str | None = None
    on_screen_text: str | None = None
    topics: list[str] = field(default_factory=list)
    # RAW, exactly as the classifier returned them. Not resolved, deliberately.
    products: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)
    # RESOLVED through EntityResolver -- the canonical names that become graph nodes.
    #
    # Kept as separate fields rather than overwriting the two above, which is what
    # `topics` does. The difference is deliberate: the topic vocabulary is small and
    # re-deriving it is cheap, whereas re-running a changed product resolver over the
    # corpus can reuse the original model output.
    product_entities: list[str] = field(default_factory=list)
    place_entities: list[str] = field(default_factory=list)
    author: str | None = None
    user_note: str | None = None

    # --- presentation + media ---
    # A short human title. The note filename is derived from it, because a vault full of
    # files called DemoReel015 is unnavigable and the graph view labels nodes by filename.
    headline: str | None = None
    media_kind: str = "video"          # video | images | none
    duration_s: float | None = None
    posted_at: str | None = None       # YYYYMMDD as yt-dlp reports it
    like_count: int | None = None
    view_count: int | None = None
    # Vault-relative paths to copied frames, embedded in the note so Obsidian shows them.
    frame_files: list[str] = field(default_factory=list)

    # field name -> source constant
    provenance: dict[str, str] = field(default_factory=dict)

    def attribute(self, field_name: str, source: str) -> None:
        if source not in VALID_SOURCES:
            raise ValueError(
                f"unknown provenance source {source!r} for {field_name!r}; "
                f"add it to VALID_SOURCES deliberately"
            )
        if not hasattr(self, field_name):
            raise ValueError(f"no such field {field_name!r} on ReelRecord")
        self.provenance[field_name] = source

    @property
    def has_classifiable_content(self) -> bool:
        """Is there anything here worth running a classifier over?

        If this is False across the corpus, the probe answered question 2 badly and
        the product is a bookmark manager. Worth being able to measure directly.
        """
        return any(
            (v or "").strip()
            for v in (self.title, self.caption, self.transcript,
                      self.on_screen_text, self.user_note)
        )

    @property
    def depends_on_non_compliant_source(self) -> bool:
        """Does any field in this record trace back to scraping instagram.com?"""
        return bool(NON_COMPLIANT_SOURCES & set(self.provenance.values()))

    def to_frontmatter(self) -> dict[str, Any]:
        fm: dict[str, Any] = {
            "reel_video_id": self.reel_video_id,
            "url": self.url,
            "shared_at": self.shared_at.isoformat(),
            "topics": list(self.topics),
            # Canonical names in the note, raw only as a fallback for a record written
            # before the resolver ran. The vault is what a person reads, and reading
            # "Timemore C3 grinder" next to "Timemore C3" is the fragmentation itself,
            # made visible.
            "products": list(self.product_entities or self.products),
            "places": list(self.place_entities or self.places),
        }
        if self.author:
            fm["author"] = self.author
        if self.media_kind:
            fm["media"] = self.media_kind
        if self.posted_at:
            fm["posted"] = self.posted_at
        if self.duration_s:
            fm["duration_s"] = round(float(self.duration_s), 1)
        if self.like_count:
            fm["likes"] = self.like_count
        if self.view_count:
            fm["views"] = self.view_count
        # Provenance last: it is the longest block and the least read day to day.
        fm["provenance"] = dict(self.provenance)
        return fm
