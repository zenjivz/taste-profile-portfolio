"""Force label reuse, and make every failure to reuse visible.

The product doc names this risk directly: "coffee," "espresso," and "Coffee Gear" become
four clusters instead of one unless the system is forced to reuse existing labels.

The defence here is deliberately boring and inspectable: normalise, check an explicit
alias table, then fuzzy-match against labels that already exist. Only mint a new label
when nothing is close, and log it when that happens. The log is the instrument - drift
is measured by counting new-label events over time, not by eyeballing the graph.

Nothing in this module calls a model. A classifier that free-generates labels is exactly
the failure mode being defended against, so canonicalisation stays deterministic and
testable.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

# Above this similarity to an existing label, reuse it instead of minting a new one.
# 0.86 is a starting point, not a tuned value - the eval set in fixtures/ exists to
# tune it against measured drift rather than intuition.
DEFAULT_THRESHOLD = 0.86

_PUNCT = re.compile(r"[^a-z0-9 ]+")
_WS = re.compile(r"\s+")

# A label is a name, never a path. `ensure_cluster` writes `clusters/<label>.md`, so a
# separator in a label does not fail there - on POSIX it silently relocates the note to
# `clusters/Film/TV.md`, and on Windows it raises an OSError from a layer that knows
# nothing about labels. Neither is a good answer, and both are the writer inheriting a
# problem that belongs here: the taxonomy owns what a label may be.
#
# Rejected rather than stripped. `normalize` already removes these for MATCHING, which is
# what makes a raw "Film/TV" resolve to "Film Tv" and never reach the writer intact - but
# that is a side effect of punctuation handling, not a guarantee, and it does not cover
# the display forms, which are not normalized: `from_vault` takes them verbatim from
# filenames, the alias table takes them from a checked-in file, and a caller may hand
# `canonicals` in directly. Those routes are where a separator would actually survive, so
# the guard runs on the way in as well as on the raw label.
_PATH_SEPARATORS = ("/", "\\")


def reject_path_separators(label: str, origin: str) -> str:
    """Return `label`, or raise if it could be read as a path.

    `origin` names where the label came from, because the three sources fail for very
    different reasons: a classifier proposal is a bad model output, a vault filename is a
    file someone created by hand, and an alias is a line in a checked-in decision file.
    """
    for sep in _PATH_SEPARATORS:
        if sep in label:
            raise ValueError(
                f"{origin} label {label!r} contains the path separator {sep!r}, which "
                f"would make it a path rather than a name. Cluster labels become "
                f"`clusters/<label>.md`; rename it without a separator."
            )
    return label


@dataclass(frozen=True)
class Resolution:
    canonical: str
    is_new: bool
    matched_via: str  # "exact" | "alias" | "fuzzy" | "minted"
    score: float = 1.0
    candidate: str | None = None  # what it matched against, for fuzzy


def normalize(label: str) -> str:
    """Casefold, strip punctuation, collapse space, crude singularise.

    The singularisation is intentionally naive (trailing 's'); it catches
    "grinders"/"grinder" and leaves genuinely irregular plurals to the alias table.
    """
    s = _PUNCT.sub(" ", label.strip().lower())
    s = _WS.sub(" ", s).strip()
    words = s.split()
    if words and len(words[-1]) > 3 and words[-1].endswith("s") and not words[-1].endswith("ss"):
        words[-1] = words[-1][:-1]
    return " ".join(words)


def titleize(label: str) -> str:
    """Display form for a canonical label. 'coffee gear' -> 'Coffee Gear'."""
    return " ".join(w.capitalize() for w in label.split())


class Taxonomy:
    def __init__(
        self,
        canonicals: dict[str, str] | None = None,
        aliases: dict[str, str] | None = None,
        threshold: float = DEFAULT_THRESHOLD,
        drift_log: Path | None = None,
    ) -> None:
        # normalized form -> display form. The display form is the one that becomes a
        # filename, and it is the only one that is not normalized, so it is checked here:
        # at construction, where the offending vault file or hand-built dict is still
        # attributable, rather than at the resolve() that happens to return it.
        self.canonicals: dict[str, str] = {
            k: reject_path_separators(v, "canonical")
            for k, v in (canonicals or {}).items()
        }
        # normalized alias -> normalized canonical. Normalizing strips separators, so
        # these are checked before that happens - otherwise a typo in the checked-in alias
        # file would be silently absorbed instead of reported.
        self.aliases: dict[str, str] = {
            normalize(reject_path_separators(k, "alias")):
                normalize(reject_path_separators(v, "alias target"))
            for k, v in (aliases or {}).items()
        }
        self.threshold = threshold
        self.drift_log = drift_log

    # ---- persistence -------------------------------------------------

    @classmethod
    def from_vault(cls, vault: Path, **kw) -> "Taxonomy":
        """Rebuild the vocabulary from cluster notes already on disk.

        The vault is the source of truth for CANONICALS. Rebuilding them from it means the
        taxonomy can never silently disagree with what the graph actually contains.

        ALIASES are different: they are a decision, not derived data. The vault is
        gitignored and documented as safe to delete and regenerate, so an alias map that
        lived only there would evaporate on the first regeneration and every retired label
        would immediately re-mint. They therefore fall back to a repo-level file that is
        checked in. A vault-local file still wins when present, so a vault can override.

        A display form read from here is a filename someone or something created, so it is
        the least trusted of the three sources and __init__ checks it like the others. The
        glob is non-recursive on purpose: `clusters/*.md` is the whole vocabulary, and a
        note that ended up a directory deeper is not part of it.
        """
        clusters = vault / "clusters"
        canonicals: dict[str, str] = {}
        if clusters.is_dir():
            for note in sorted(clusters.glob("*.md")):
                canonicals[normalize(note.stem)] = note.stem

        aliases: dict = {}
        for candidate in (vault / "taxonomy-aliases.json",
                          Path(__file__).resolve().parent.parent / "taxonomy-aliases.json"):
            if candidate.is_file():
                try:
                    aliases = json.loads(candidate.read_text("utf-8"))
                except ValueError:
                    aliases = {}  # a malformed alias file must not break ingestion
                break
        return cls(canonicals=canonicals, aliases=aliases, **kw)

    # ---- the one operation that matters ------------------------------

    def resolve(self, raw: str) -> Resolution:
        # Before normalize(), which would strip the separator and hide the proposal that
        # contained one. A model returning "Film/TV" is proposing a label it has no
        # business proposing, and that is worth surfacing as a named failure on the job
        # rather than quietly accepting "Film Tv" on its behalf.
        reject_path_separators(raw, "proposed")

        norm = normalize(raw)
        if not norm:
            raise ValueError("empty label")

        if norm in self.canonicals:
            return Resolution(self.canonicals[norm], False, "exact")

        if norm in self.aliases:
            target = self.aliases[norm]
            display = self.canonicals.get(target, titleize(target))
            self.canonicals.setdefault(target, display)
            return Resolution(display, False, "alias")

        best, best_score = None, 0.0
        for existing in self.canonicals:
            score = SequenceMatcher(None, norm, existing).ratio()
            if score > best_score:
                best, best_score = existing, score

        if best is not None and best_score >= self.threshold:
            return Resolution(self.canonicals[best], False, "fuzzy", best_score, best)

        display = titleize(norm)
        self.canonicals[norm] = display
        self._log_mint(raw, norm, display, best, best_score)
        return Resolution(display, True, "minted", best_score, best)

    def resolve_all(self, labels: list[str]) -> list[str]:
        """Resolve a list, preserving order and dropping duplicates after collapse."""
        out: list[str] = []
        for label in labels:
            canonical = self.resolve(label).canonical
            if canonical not in out:
                out.append(canonical)
        return out

    # ---- drift instrumentation ---------------------------------------

    def _log_mint(self, raw, norm, display, nearest, score) -> None:
        if not self.drift_log:
            return
        self.drift_log.parent.mkdir(parents=True, exist_ok=True)
        with self.drift_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "at": datetime.now(timezone.utc).isoformat(),
                "raw": raw,
                "normalized": norm,
                "minted": display,
                "nearest_existing": nearest,
                "nearest_score": round(score, 4),
                "threshold": self.threshold,
                "vocabulary_size_after": len(self.canonicals),
            }) + "\n")
