"""Caption + transcript + on-screen text → topics, products, places.

The single most important design choice here: the existing cluster vocabulary is passed
into the prompt and the model is told to reuse it. A classifier that free-generates labels
produces "coffee", "Coffee", "coffee gear", "Coffee Gear" and "specialty coffee" as five
clusters within a week - the exact failure the product doc names.

Two defences run in series, and the second is the one that holds:
  1. Ask the model to reuse existing labels (soft - models drift anyway).
  2. Push every returned label through Taxonomy.resolve (hard, deterministic, logged).

Never rely on (1) alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import cost
from .config import Config


class ClassifyError(RuntimeError):
    pass


@dataclass
class Classification:
    headline: str | None = None
    # The merged list the pipeline files on. `subject` and `craft` are kept alongside it
    # because the eval scores recall per axis, and merging them away would hide the exact
    # signal that justified splitting them.
    topics: list[str] = field(default_factory=list)
    subject: list[str] = field(default_factory=list)
    craft: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)
    summary: str | None = None
    provider: str = ""
    used_signals: list[str] = field(default_factory=list)
    # Token usage for the call that produced this, or None when no call was made.
    usage: dict | None = None


_TOOL = {
    "name": "file_reel",
    "description": "File a short-form video into the user's personal taste graph.",
    "input_schema": {
        "type": "object",
        "properties": {
            "headline": {
                "type": "string",
                "description": "A 3-7 word title naming what this specifically is, as a human "
                               "would refer to it later - 'Timemore C3 grinder review', "
                               "'Shimokitazawa listening bar'. Concrete nouns. No trailing "
                               "punctuation, no colons, no slashes. This becomes the note's "
                               "filename, so it must be distinctive enough to recognise in a "
                               "list of hundreds.",
            },
            "summary": {
                "type": "string",
                "description": "One sentence, max 25 words, describing what the video shows. "
                               "Plain and factual. No marketing language.",
            },
            # Split into two axes rather than one "1-3 topics" list.
            #
            # Measured cause: asked for "1-3 broad interest clusters", the model returned
            # exactly 1 for 16 of 21 reels and always chose the subject. Craft recall was
            # 50% against 100% on subject - three travel reels the owner had saved as
            # editing references were filed under Travel alone. A flat count could never
            # surface that: stored labels averaged 1.286 per reel and so did the gold set.
            #
            # Two fields force the second decision to be made rather than skipped: an
            # empty craft list is now an explicit answer instead of an omission.
            "subject": {
                "type": "array",
                "items": {"type": "string"},
                "description": "What the video is ABOUT - 1-2 broad interest clusters. "
                               "STRONGLY prefer a label already in the vocabulary. Only mint a "
                               "new one when no existing label is defensible, and never mint a "
                               "narrower sibling of one that already exists: a watch video is "
                               "'Fashion', not 'Watches'; a perfume video is 'Fashion', not "
                               "'Fragrance'. Splitting a broad cluster into narrow ones "
                               "fragments the graph, which is the specific failure this system "
                               "is built to avoid. Do not return two labels where one is a "
                               "narrower restatement of the other - 'Coding' and 'Github' are "
                               "one cluster; keep the broader. "
                               "NEVER a place: no cities, countries, neighbourhoods or venues. "
                               "'Tokyo' and 'Paris' belong in the places field, not here.",
            },
            "craft": {
                "type": "array",
                "items": {"type": "string"},
                "description": "What skill, medium or technique the video DEMONSTRATES, if any - "
                               "0-2 labels, and a genuinely different question from what it is "
                               "about. Reuse the vocabulary and stay broad: 'Editing', not "
                               "'Color grading'. "
                               "READ THE NOTE FIRST. If the note says the video was saved as a "
                               "content idea, inspiration, or reference, that is the owner "
                               "saying they want to MAKE something like this - so name the craft "
                               "it demonstrates, even though the subject is what the video is "
                               "nominally about. A travel recap or a street-footage clip saved "
                               "as a 'content idea' is Travel as subject AND Editing as craft, "
                               "because what is being kept is how it was shot and cut. Likewise "
                               "a fast-cut montage set to music demonstrates Editing whatever it "
                               "is selling. "
                               "Empty is still correct and common: a product review, an unboxing, "
                               "or a talking-head story usually demonstrates no craft worth "
                               "naming. Do not invent one to fill this in.",
            },
            "products": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Specific purchasable products named or clearly shown, as "
                               "'Brand Model' - e.g. 'Timemore C3', not 'grinder'. A bare "
                               "category noun with no brand is NOT a product; leave it out. "
                               "Empty if none, which is the correct answer for most videos. "
                               "Never infer a brand that is not stated or visible, and never "
                               "add a product mentioned only in the user's note.",
            },
            "places": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Real, specific, findable locations - 'Fuglen, Shibuya, Tokyo'. "
                               "Empty if the video is not about a place. A city mentioned in "
                               "passing is not a place.",
            },
        },
        "required": ["headline", "summary", "subject", "craft", "products", "places"],
    },
}


def _prompt(caption, transcript, on_screen, note, vocabulary) -> str:
    vocab = ", ".join(sorted(vocabulary)) if vocabulary else "(none yet - this is an early reel)"
    parts = [
        "Classify this short-form video for a personal knowledge graph.",
        "",
        f"EXISTING CLUSTER LABELS - reuse these verbatim where they fit:\n{vocab}",
        "",
        "SIGNALS:",
    ]
    # The user's own note goes first and is weighted highest. Every other signal is the
    # video telling us what it is; this one is the person telling us why they kept it,
    # which is the thing the graph is actually for. It is also the only signal that
    # survives when caption is engagement bait and the audio has no speech.
    if note:
        parts.append(
            f"\n[note from the user, written as they saved this]\n{note}\n"
            "The note is authoritative about INTENT - why this was saved, and which part "
            "of the video matters. Let it steer emphasis and topic choice.\n"
            "It is NOT evidence that something exists. If the note refers to a product, "
            "brand, or place you cannot find in the video signals, describe it in the "
            "summary and stop there - do not add it to products or places, and do not "
            "open a cluster for it. Notes are written quickly, from memory, sometimes "
            "about the wrong video."
        )
    if caption:
        parts.append(f"\n[caption]\n{caption}")
    if transcript:
        parts.append(f"\n[spoken audio transcript]\n{transcript}")
    if on_screen:
        parts.append(f"\n[text visible on screen]\n{on_screen}")
    parts += [
        "",
        "Base every field only on the signals above. If the signals are thin, return fewer "
        "labels rather than guessing - an empty products list is a correct answer for most "
        "videos. Do not invent brands, prices, or place names.",
        "",
        # These three rules each correspond to a measured failure in
        # fixtures/classifier_measurements.json rather than to a general worry.
        "Two rules about clusters specifically:",
        "  - `subject` and `craft` are separate questions, so answer them separately. A "
        "video can be about one thing and demonstrate another, and when it is, both belong. "
        "Do not let a strong subject stop you from naming the craft, or the reverse.",
        "  - Do not return a label that is just a narrower restatement of another label you "
        "are already returning. 'Coding' and 'Github' are one cluster, not two; keep the "
        "broader one.",
    ]
    return "\n".join(parts)


def classify(
    caption: str | None,
    transcript: str | None,
    on_screen: str | None,
    vocabulary: list[str],
    cfg: Config,
    note: str | None = None,
) -> Classification | None:
    provider = cfg.classify_provider.lower()
    if provider in {"none", ""}:
        return None

    signals = [n for n, v in
               (("user_note", note), ("caption", caption),
                ("transcript", transcript), ("on_screen_text", on_screen))
               if v and v.strip()]
    if not signals:
        # Nothing to classify. Returning an empty classification beats hallucinating one.
        return Classification(provider="skipped:no-signal")

    if provider != "anthropic":
        raise ClassifyError(f"unknown CLASSIFY_PROVIDER {cfg.classify_provider!r}")

    try:
        import anthropic
    except ImportError as exc:
        raise ClassifyError("anthropic not installed.  pip install anthropic") from exc

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=cfg.anthropic_model,
        # 1024 was tight for a reel with many products: the output is a headline, a
        # sentence, and up to four lists, and one capsule-wardrobe carousel produced
        # eighteen products on its own.
        max_tokens=4096,
        tools=[_TOOL],
        tool_choice={"type": "tool", "name": "file_reel"},
        messages=[{"role": "user",
                   "content": _prompt(caption, transcript, on_screen, note, vocabulary)}],
    )

    payload = next((b.input for b in resp.content if b.type == "tool_use"), None)
    if not payload:
        # Same distinction as ocr.py: a truncated tool_use is present but empty, and
        # calling that "no tool_use block" points debugging at a refusal that never
        # happened.
        if resp.stop_reason == "max_tokens":
            raise ClassifyError(
                "classifier output was cut off at the token ceiling mid-answer. The reel "
                "probably has an unusually long product or place list."
            )
        raise ClassifyError(
            f"classifier returned no usable tool_use block (stop_reason="
            f"{resp.stop_reason!r}, blocks={[b.type for b in resp.content]})"
        )

    def clean(key: str) -> list[str]:
        """Coerce a tool-input field to a list of non-empty strings.

        The schema declares these as arrays, but a model can return a bare string anyway,
        and iterating a string yields one entry per CHARACTER. Not hypothetical: this put
        the ten distinct letters of "PRODUCTIVITY" and the five of "CRAFT" into the
        taxonomy as fifteen separate clusters named A, C, D, F, I, O, P, R, T, U, V, Y.

        Nothing caught it. The pipeline succeeded, the tests passed, the rows looked
        populated, and every downstream consumer treated single letters as ordinary
        labels. It surfaced only when a shape check counted singleton clusters.
        """
        value = payload.get(key)
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return []
        return [v.strip() for v in value if isinstance(v, str) and v.strip()]

    subject, craft = clean("subject"), clean("craft")

    # Subject first, then craft, deduped case-insensitively while preserving order. If the
    # model puts the same label in both fields it is one cluster, not two - and subject
    # wins the position because that is what the note usually names.
    topics: list[str] = []
    seen: set[str] = set()
    for t in subject + craft:
        if t.casefold() not in seen:
            seen.add(t.casefold())
            topics.append(t)

    return Classification(
        topics=topics,
        subject=subject,
        craft=craft,
        products=clean("products"),
        places=clean("places"),
        headline=(payload.get("headline") or "").strip() or None,
        summary=(payload.get("summary") or "").strip() or None,
        provider=f"anthropic:{cfg.anthropic_model}",
        used_signals=signals,
        usage=cost.Usage.from_response("classify", cfg.anthropic_model, resp).to_dict(),
    )
