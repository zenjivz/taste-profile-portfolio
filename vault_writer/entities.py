"""Force reuse of product and place names, the way Taxonomy does for cluster labels.

WHY A SECOND RESOLVER AND NOT JUST Taxonomy

The mechanism is the same -- normalise, alias, match, mint -- but the two vocabularies
fail differently, and one shared threshold would have to be wrong for one of them:

  Cluster labels are chosen from a deliberately small vocabulary and the classifier is
  shown the whole list in its prompt. Fuzzy matching at 0.86 is doing light cleanup.

  Product names are never shown to the model as a vocabulary (there are hundreds and they
  would eat the prompt), they carry model numbers, and the SAME product arrives as
  "Timemore C3", "Timemore C3 grinder" and "TIMEMORE C3". SequenceMatcher scores
  "timemore c3" against "timemore c3 grinder" at ~0.73 -- well under any threshold that is
  safe to use, because by the time the threshold is low enough to catch that, "Sony A7
  III" also matches "Sony A7 IV".

So the extra rule here is not a lower threshold. It is a narrow containment rule with an
explicit list of category nouns, described below.

WHAT WAS DELIBERATELY NOT BUILT

A general token-subset rule -- "collapse A into B when A's tokens are a subset of B's" --
is the obvious version of this, and it is wrong. It merges "iPhone 15" into "iPhone 15
Pro", "Sony A7 III" into "Sony A7 III Body Only", and every base model into its own
variant. Those are different products, and a graph claiming three people recommended the
Pro when one recommended the base model is worse than no graph at all.

Collapsing therefore happens only when every extra token is a generic category noun
carrying no distinguishing information. That list is explicit, short and inspectable
below: when it is wrong it is wrong visibly, in one place, and a person can fix it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from .taxonomy import normalize

KINDS = ("product", "place")

# Above this, treat as the same thing. Higher than Taxonomy's 0.86 on purpose: a product
# vocabulary is dense with near-misses that are genuinely different products, so this
# resolver should be more reluctant to merge, not less.
DEFAULT_THRESHOLD = 0.92

# Category nouns that add no distinguishing information to a product name. Extending this
# list makes the resolver MORE aggressive, so extend it only with words that could never
# be the distinguishing part of a name.
#
# "pro", "max", "plus", "mini", "air", "lite" are deliberately absent: those are exactly
# the tokens that separate one product from another.
GENERIC_SUFFIXES = frozenset({
    "grinder", "machine", "maker", "kettle", "scale", "brewer", "press",
    "camera", "lens", "body", "kit", "bundle", "set",
    "phone", "laptop", "tablet", "headphone", "earbud", "speaker", "monitor",
    "bag", "backpack", "wallet", "jacket", "shoe", "sneaker", "boot", "watch",
    "serum", "cream", "cleanser", "moisturiser", "moisturizer", "sunscreen",
    "perfume", "fragrance", "cologne",
    "app", "tool", "software", "plugin", "preset",
})


@dataclass(frozen=True)
class EntityResolution:
    canonical: str
    kind: str
    is_new: bool
    matched_via: str  # exact | alias | generic-suffix | fuzzy | minted
    score: float = 1.0
    candidate: str | None = None


def display_form(raw: str) -> str:
    """Preserve the author's capitalisation; collapse whitespace only.

    NOT titleize(). Lowercase-then-capitalize turns "iPhone" into "Iphone" and "A7 III"
    into "A7 Iii". Product and place names carry meaningful casing that a normaliser has
    no business inventing, so the first spelling seen wins and later variants collapse
    onto it.
    """
    return " ".join(raw.split()).strip()


def _tokens(normalized: str) -> list[str]:
    return [t for t in normalized.split() if t]


def _token_wise_ratio(a: str, b: str, threshold: float) -> float:
    """Similarity of two names compared token by token, or 0.0 if they cannot match.

    WHY NOT SequenceMatcher OVER THE WHOLE STRING

    Measured against the live corpus of 101 product names, whole-string similarity fired
    exactly once and was wrong: it merged

        "Orien Mugwort Zero Film Cleansing Oil"
        "Orien Mugwort Zero Film Cleansing Foam"

    at 0.933 - the oil and the foam of the same double-cleanse range, two products someone
    would own at the same time. The cause is structural, not a threshold being a shade too
    low: four shared tokens of brand and range swamp the one short token that carries the
    entire distinction. Product names are *mostly* shared prefix by construction, so the
    more alike two products' families are, the higher they score.

    Token-wise comparison inverts that. Names must have the same number of tokens, and
    every token must independently be identical or a near-miss of its opposite number. A
    typo stays a match ("comandante" / "commandante"); a different word does not
    ("oil" / "foam" scores 0.0 however long the shared prefix is).

    Returns the mean token similarity, so callers can still rank candidates.
    """
    ta, tb = _tokens(a), _tokens(b)
    if not ta or len(ta) != len(tb):
        return 0.0
    scores = []
    for x, y in zip(ta, tb):
        if x == y:
            scores.append(1.0)
            continue
        s = SequenceMatcher(None, x, y).ratio()
        # One genuinely different word is enough to make these different things, no
        # matter how much of the rest agrees.
        if s < threshold:
            return 0.0
        scores.append(s)
    return sum(scores) / len(scores)


def _generic_suffix_match(a: str, b: str) -> bool:
    """True when a and b differ only by trailing generic category nouns.

    Requires the shared part to be at least two tokens. A one-token overlap would let
    "Nike" absorb every Nike product ever named, which is a brand page, not a product.
    """
    ta, tb = _tokens(a), _tokens(b)
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(short) < 2 or short == long_:
        return False
    if short != long_[:len(short)]:
        # Prefix only. "c3 timemore grinder" sharing tokens with "timemore c3" in a
        # different order is a different string and probably a different thing.
        return False
    return all(t in GENERIC_SUFFIXES for t in long_[len(short):])


class EntityResolver:
    """One vocabulary, of one kind. Deterministic, model-free, logged."""

    def __init__(
        self,
        kind: str,
        canonicals: dict[str, str] | None = None,
        aliases: dict[str, str] | None = None,
        threshold: float = DEFAULT_THRESHOLD,
        drift_log: Path | None = None,
    ) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown entity kind {kind!r}; expected one of {KINDS}")
        self.kind = kind
        # normalized -> display
        self.canonicals: dict[str, str] = dict(canonicals or {})
        self.aliases: dict[str, str] = {
            normalize(k): normalize(v) for k, v in (aliases or {}).items()
        }
        # normalized target -> the target's display spelling, as written in the alias file.
        #
        # Without this the alias map is normalized on both sides, so resolving an alias
        # whose TARGET has never been seen yields the normalized form as the display name:
        # `{"Timemore Chestnut C3": "Timemore C3"}` produced a graph node called
        # "timemore c3". Taxonomy does not have this problem because it titleizes, and
        # titleizing is exactly what this resolver must not do - it turns "iPhone" into
        # "Iphone". So the author's spelling has to be carried rather than reconstructed.
        self.alias_display: dict[str, str] = {
            normalize(v): display_form(v) for v in (aliases or {}).values()
        }
        self.threshold = threshold
        self.drift_log = drift_log

    # ---- persistence -------------------------------------------------

    @classmethod
    def load(cls, kind: str, canonicals: dict[str, str] | None = None,
             aliases_path: Path | None = None, **kw) -> "EntityResolver":
        """Aliases come from entity-aliases.json at the repo root.

        Same reasoning as taxonomy-aliases.json, which was moved out of the vault after
        nearly being lost to a regeneration: an alias is a decision someone made, not
        derived data, so it lives somewhere checked in and diffable.
        """
        path = aliases_path or (Path(__file__).resolve().parent.parent / "entity-aliases.json")
        blob: dict = {}
        if path.is_file():
            try:
                blob = json.loads(path.read_text("utf-8"))
            except ValueError:
                blob = {}  # a malformed alias file must not break ingestion
        return cls(kind=kind, canonicals=canonicals,
                   aliases=blob.get(kind) or {}, **kw)

    # ---- the one operation that matters ------------------------------

    def resolve(self, raw: str) -> EntityResolution:
        norm = normalize(raw)
        if not norm:
            raise ValueError("empty entity name")

        if norm in self.canonicals:
            return EntityResolution(self.canonicals[norm], self.kind, False, "exact")

        if norm in self.aliases:
            target = self.aliases[norm]
            # Already-known spelling first, then the alias file's own spelling, and only
            # then the normalized form - which is the spelling of last resort, not a
            # default.
            shown = (self.canonicals.get(target)
                     or self.alias_display.get(target)
                     or display_form(target))
            self.canonicals.setdefault(target, shown)
            return EntityResolution(shown, self.kind, False, "alias")

        for existing in list(self.canonicals):
            if _generic_suffix_match(norm, existing):
                # The SHORTER name wins -- "Timemore C3", not "Timemore C3 grinder" --
                # because the category noun carries no information, and a graph node
                # called "Timemore C3" reads as a product while one called "Timemore C3
                # grinder" reads as a sentence fragment.
                if len(_tokens(norm)) < len(_tokens(existing)):
                    # The incoming name is shorter: re-home the existing entry onto it,
                    # and leave an alias behind so the longer spelling keeps resolving.
                    shown = display_form(raw)
                    self.canonicals.pop(existing, None)
                    self.canonicals[norm] = shown
                    self.aliases[existing] = norm
                else:
                    shown = self.canonicals[existing]
                    self.aliases[norm] = existing
                return EntityResolution(shown, self.kind, False, "generic-suffix",
                                        1.0, existing)

        best, best_score = None, 0.0
        for existing in self.canonicals:
            score = _token_wise_ratio(norm, existing, self.threshold)
            if score > best_score:
                best, best_score = existing, score

        if best is not None and best_score >= self.threshold:
            return EntityResolution(self.canonicals[best], self.kind, False,
                                    "fuzzy", best_score, best)

        shown = display_form(raw)
        self.canonicals[norm] = shown
        self._log_mint(raw, norm, shown, best, best_score)
        return EntityResolution(shown, self.kind, True, "minted", best_score, best)

    def resolve_all(self, names: list[str]) -> list[str]:
        """Resolve a list, preserving order and dropping duplicates after collapse.

        Names that normalise to nothing are DROPPED here rather than raising, even though
        resolve() raises on them. The two behaviours are both right for their caller:
        resolve() is asked about one name and must not silently invent an answer, while
        resolve_all() is handed whatever the classifier produced and must survive it.

        This is not hypothetical. The live corpus contains a product recorded as "[" -
        punctuation only, so normalize() returns "". Without this check the entity
        backfill dies on that row, and every reel after it in the batch goes unprocessed
        because of one character in one array.
        """
        out: list[str] = []
        for name in names:
            if not normalize(name or ""):
                continue
            canonical = self.resolve(name).canonical
            if canonical not in out:
                out.append(canonical)
        return out

    # ---- drift instrumentation ---------------------------------------

    def _log_mint(self, raw, norm, shown, nearest, score) -> None:
        """Same file and same shape as Taxonomy's mint log, plus `kind`.

        One instrument, not two: "how often does the resolver fail to reuse something?"
        is the same question for products as for clusters, and a second log is a second
        thing nobody checks.
        """
        if not self.drift_log:
            return
        self.drift_log.parent.mkdir(parents=True, exist_ok=True)
        with self.drift_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "at": datetime.now(timezone.utc).isoformat(),
                "kind": self.kind,
                "raw": raw,
                "normalized": norm,
                "minted": shown,
                "nearest_existing": nearest,
                "nearest_score": round(score, 4),
                "threshold": self.threshold,
                "vocabulary_size_after": len(self.canonicals),
            }) + "\n")
