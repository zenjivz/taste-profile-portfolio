"""Emit an Obsidian vault: one note per reel, one note per cluster, links between.

No platform dependency, no network, no model. This is the half of Prong 2 that is fully
unblocked, so it is built and tested against fixtures while the probe answers whether
there will be anything to put in it.

Layout:
    vault/
      reels/<reel_video_id>.md      one note per shared reel
      clusters/<Label>.md           one note per topic; membership comes from backlinks
      taxonomy-aliases.json         hand-maintained alias table, read by Taxonomy
      drift.jsonl                   append-only log of every newly minted label
"""

from __future__ import annotations

from pathlib import Path

from .models import ReelRecord
from .taxonomy import Taxonomy

_CLUSTER_FRONTMATTER = """---
type: cluster
label: {label_yaml}
---
"""

_CLUSTER_STUB = _CLUSTER_FRONTMATTER + """
# {label}

Reels filed here appear under **Backlinks** - Obsidian maintains that list, so this note
stays a stub on purpose. Anything written below the line survives regeneration.

---
"""


def _yaml_scalar(value: str) -> str:
    """Quote a scalar for YAML. Narrow by design - frontmatter here is machine-written."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{escaped}"'


def _yaml_block(data: dict) -> str:
    lines = []
    for key, value in data.items():
        if isinstance(value, list):
            if not value:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                lines.extend(f"  - {_yaml_scalar(str(v))}" for v in value)
        elif isinstance(value, dict):
            if not value:
                lines.append(f"{key}: {{}}")
            else:
                lines.append(f"{key}:")
                lines.extend(f"  {k}: {_yaml_scalar(str(v))}" for k, v in value.items())
        else:
            lines.append(f"{key}: {_yaml_scalar(str(value))}")
    return "\n".join(lines)


def ensure_cluster(vault: Path, label: str) -> Path:
    """Create a cluster note if absent, and backfill frontmatter on ones that predate it.

    `type: cluster` exists so cluster notes are identifiable by property rather than by
    which folder they happen to sit in - that survives a folder rename, drives Obsidian
    graph colour groups via ["type":"cluster"], and makes clusters queryable by Dataview.

    Never overwrites a body. Cluster notes promise that anything written below the line
    survives regeneration, and a hand-written note on a cluster is exactly the kind of
    thing that is painful to lose and easy to clobber with a naive rewrite.

    `label` is used verbatim as the path, so a separator in it would relocate the note
    rather than name it. That is not checked here: `write_reel` only ever passes labels
    that came out of `Taxonomy.resolve_all`, and the taxonomy rejects separators on every
    route into its vocabulary - see `reject_path_separators`. Re-checking here would be a
    second implementation of the same rule, free to drift from the first; the one place
    that decides what a label may be should stay the only one.
    """
    path = vault / "clusters" / f"{label}.md"
    frontmatter = _CLUSTER_FRONTMATTER.format(label_yaml=_yaml_scalar(label))

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            _CLUSTER_STUB.format(label=label, label_yaml=_yaml_scalar(label)),
            encoding="utf-8")
        return path

    try:
        text = path.read_text("utf-8", errors="replace")
    except OSError:
        return path
    if not text.startswith("---"):
        # Pre-existing stub with no frontmatter: prepend, leave every byte of the body.
        path.write_text(frontmatter + "\n" + text.lstrip("\n"), encoding="utf-8")
    return path


_ILLEGAL = r'<>:"/\|?*'


def note_name(record: ReelRecord) -> str:
    """Filename stem for a reel note.

    Obsidian labels graph nodes by filename, so a vault of DemoReel015 nodes is a graph
    you cannot read. The classifier's headline becomes the name; the shortcode stays in
    frontmatter as the stable identity.
    """
    raw = (record.headline or "").strip()
    if not raw:
        return record.reel_video_id

    cleaned = "".join(" " if c in _ILLEGAL else c for c in raw)
    cleaned = " ".join(cleaned.split()).strip(". ")
    cleaned = cleaned[:70].strip(". ")
    return cleaned or record.reel_video_id


def render_reel(record: ReelRecord, clusters: list[str]) -> str:
    fm = record.to_frontmatter()
    parts = ["---", _yaml_block(fm), "---", ""]

    if record.headline:
        parts += [f"# {record.headline}", ""]

    if record.summary:
        parts += [record.summary, ""]
    elif not record.has_classifiable_content:
        # Say it plainly in the note rather than emitting a confidently empty one.
        parts += ["> No classifiable content was available for this reel.", ""]

    # Facts worth seeing without opening Instagram. Skipped entirely when unknown rather
    # than rendered as a row of dashes.
    facts = []
    if record.author:
        facts.append(f"**@{record.author}**")
    if record.posted_at and len(record.posted_at) == 8:
        p = record.posted_at
        facts.append(f"posted {p[:4]}-{p[4:6]}-{p[6:]}")
    if record.duration_s:
        facts.append(f"{int(record.duration_s)}s")
    if record.media_kind and record.media_kind != "video":
        facts.append(f"*{record.media_kind}*")
    if record.like_count:
        facts.append(f"{record.like_count:,} likes")
    if record.view_count:
        facts.append(f"{record.view_count:,} views")
    if facts:
        parts += [" · ".join(facts), ""]

    if record.frame_files:
        parts += ["## Frames", ""]
        parts += [f"![[{f}]]" for f in record.frame_files]
        parts.append("")

    if clusters:
        parts += ["## Clusters", ""]
        parts += [f"- [[{c}]]" for c in clusters]
        parts.append("")

    if record.products:
        parts += ["## Products", ""] + [f"- {p}" for p in record.products] + [""]

    if record.places:
        parts += ["## Places", ""] + [f"- {p}" for p in record.places] + [""]

    if record.user_note:
        parts += ["## Note", "", record.user_note, ""]

    if record.caption:
        parts += ["## Caption", "", "> " + record.caption.replace("\n", "\n> "), ""]

    if record.on_screen_text:
        parts += ["## On screen", "", "```", record.on_screen_text, "```", ""]

    if record.transcript:
        parts += ["## Transcript", "", record.transcript, ""]

    parts += ["---", ""]
    if record.author:
        parts.append(f"Posted by **@{record.author}**")
        parts.append("")
    parts += [f"[Open on Instagram]({record.url})", ""]
    return "\n".join(parts)


def write_reel(record: ReelRecord, vault: Path, taxonomy: Taxonomy | None = None) -> Path:
    """Write one reel note plus any cluster notes it needs. Idempotent."""
    tax = taxonomy or Taxonomy.from_vault(vault, drift_log=vault / "drift.jsonl")

    clusters = tax.resolve_all(record.topics) if record.topics else []
    record.topics = clusters  # persist the canonical forms, not what the classifier said

    for label in clusters:
        ensure_cluster(vault, label)

    reels_dir = vault / "reels"
    reels_dir.mkdir(parents=True, exist_ok=True)

    stem = note_name(record)
    path = reels_dir / f"{stem}.md"

    # Two different reels can produce the same headline. Only disambiguate when the
    # collision is real, so ordinary notes keep clean names.
    if path.exists() and _note_id(path) not in (None, record.reel_video_id):
        path = reels_dir / f"{stem} ({record.reel_video_id}).md"

    # A re-classified reel can get a new headline, which would otherwise leave the old
    # note behind as a duplicate node in the graph.
    for stale in reels_dir.glob("*.md"):
        if stale != path and _note_id(stale) == record.reel_video_id:
            stale.unlink()

    path.write_text(render_reel(record, clusters), encoding="utf-8")
    return path


def _note_id(path: Path) -> str | None:
    """Read reel_video_id out of a note's frontmatter without parsing the whole file."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for _ in range(12):
                line = fh.readline()
                if not line:
                    break
                if line.startswith("reel_video_id:"):
                    return line.split(":", 1)[1].strip().strip('"')
    except OSError:
        return None
    return None


def write_all(
    records: list[ReelRecord], vault: Path, taxonomy: Taxonomy | None = None
) -> list[Path]:
    """Write a batch through one shared taxonomy, so labels collapse across the batch.

    Pass `taxonomy` if the caller already resolved labels with one. Building a second
    taxonomy here would re-resolve the same labels and double-count them in the drift
    log, which quietly corrupts the one number this module exists to measure.
    """
    tax = taxonomy or Taxonomy.from_vault(vault, drift_log=vault / "drift.jsonl")
    return [write_reel(r, vault, tax) for r in records]
