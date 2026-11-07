"""User corrections - per-user ground truth that survives a vault wipe.

The classifier proposes, the taxonomy collapses, and this decides. It is the last word
on a reel's topics because it is the only layer a human actually wrote.

WHY THIS IS NOT STORED IN THE VAULT

The obvious place for a correction is the note you are looking at when you notice the
mistake. That was rejected: `write_reel` regenerates a note wholesale on every re-ingest,
so an edit made there is reverted the next time the reel is touched - the tool would
overwrite your judgement with the model's and call it a refresh. Making notes mergeable
instead would cost the property CLAUDE.md relies on, that the vault is disposable and
reproducible, and would leave two sources of truth free to diverge.

Keeping corrections beside the vault instead of inside it means the vault stays
regenerable from `record + corrections`, corrections survive `rm -rf vault/`, and they are
checked in - reviewable and diffable, the same shape that stopped taxonomy-aliases.json
from evaporating.

WHY APPEND-ONLY

One line per correction, last write wins per shortcode. Keeping superseded entries makes
a changed mind legible: "this was Travel, then Editing, then both" is a fact about taste
drift, and taste drift is the thing this project is trying to measure. A dict keyed by
shortcode would silently discard it.

WHAT THIS IS NOT

Not a label store. The classifier still runs and the taxonomy still resolves; a correction
is a diff applied on top. That keeps corrections sparse and legible - you record only
where the model was wrong, so the file is a list of disagreements rather than a duplicate
of the database.

CONFIRMATIONS

A file of disagreements alone makes errors countable and accuracy uncomputable: there is
no denominator, because nothing records the times the classifier was asked and got it
right. So agreements live here too, as entries carrying `confirmed` - the exact label set
a human affirmed. They change no labels and are kept in a separate map for that reason;
see Corrections.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = REPO_ROOT / "corrections.jsonl"


@dataclass
class Correction:
    """One recorded decision about a reel's labels - a change, or an agreement.

    `confirmed` carries the exact label set a human affirmed, and its presence is what
    makes this an agreement rather than a change. It holds the set, not just a flag,
    because a bare "this was fine" says nothing about the same reel once a re-ingest has
    relabelled it - the set is what lets a later reader decide whether the affirmation
    still refers to anything. An empty list is a real answer: this reel belongs nowhere.
    """

    shortcode: str
    add: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    note: str | None = None
    at: str | None = None
    confirmed: list[str] | None = None

    @property
    def is_confirmation(self) -> bool:
        return self.confirmed is not None

    def to_json(self) -> str:
        payload = {"shortcode": self.shortcode, "add": self.add, "remove": self.remove}
        if self.confirmed is not None:
            payload["confirmed"] = self.confirmed
        if self.note:
            payload["note"] = self.note
        payload["at"] = self.at or datetime.now(timezone.utc).isoformat()
        return json.dumps(payload, ensure_ascii=False)


class Corrections:
    """Every decision on file, collapsed to the latest per shortcode.

    Two maps, not one. `latest` holds changes and is the only thing `apply` consults;
    `confirmations` holds agreements. Keeping them apart is not tidiness - a confirmation
    has an empty add and remove, so a single last-wins map would let "I agree with this"
    land on top of an earlier correction and silently revert it. Confirming the labels you
    are looking at must never undo the edit that produced them.
    """

    def __init__(
        self,
        latest: dict[str, Correction] | None = None,
        path: Path | None = None,
        confirmations: dict[str, Correction] | None = None,
    ):
        self.latest = latest or {}
        self.confirmations = confirmations or {}
        self.path = path or DEFAULT_PATH

    @classmethod
    def load(cls, path: Path | None = None) -> "Corrections":
        path = path or DEFAULT_PATH
        latest: dict[str, Correction] = {}
        confirmations: dict[str, Correction] = {}
        if path.is_file():
            for raw in path.read_text("utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    # A single malformed line must not cost every other correction. This
                    # file is hand-editable by design, so assume it will be hand-broken.
                    continue
                code = data.get("shortcode")
                if not isinstance(code, str) or not code:
                    continue
                entry = Correction(
                    shortcode=code,
                    add=_strings(data.get("add")),
                    remove=_strings(data.get("remove")),
                    note=data.get("note") if isinstance(data.get("note"), str) else None,
                    at=data.get("at") if isinstance(data.get("at"), str) else None,
                    confirmed=(
                        _strings(data.get("confirmed"))
                        if isinstance(data.get("confirmed"), (list, str))
                        else None
                    ),
                )
                # Routed by what the line actually says rather than by an exclusive kind,
                # so a hand-written line carrying both an edit and an affirmation is filed
                # under both instead of being half-ignored. This file is hand-editable by
                # design; assume it will be hand-edited into shapes nothing emits.
                if entry.is_confirmation:
                    confirmations[code] = entry
                if entry.add or entry.remove:
                    latest[code] = entry
        return cls(latest, path, confirmations)

    def __len__(self) -> int:
        return len(self.latest)

    def for_reel(self, shortcode: str) -> Correction | None:
        return self.latest.get(shortcode)

    def apply(self, shortcode: str, topics: list[str]) -> list[str]:
        """Return topics with this reel's correction applied. Order preserved.

        Removals run before additions so a correction that both drops and re-adds a label
        ends with it present - otherwise the result would depend on dict ordering, which
        is not something anyone should have to reason about while fixing a label.

        Matching is case-insensitive because a correction is typed by hand and the
        taxonomy's canonical casing is not something the typist should have to remember.
        """
        correction = self.latest.get(shortcode)
        if not correction:
            return list(topics)

        drop = {t.casefold() for t in correction.remove}
        out = [t for t in topics if t.casefold() not in drop]

        present = {t.casefold() for t in out}
        for label in correction.add:
            if label.casefold() not in present:
                present.add(label.casefold())
                out.append(label)
        return out

    def confirmation_for(self, shortcode: str) -> Correction | None:
        return self.confirmations.get(shortcode)

    def record(self, correction: Correction) -> Path:
        """Append a decision. Creates the file if absent."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(correction.to_json() + "\n")
        # Same routing as load(), for the same reason: an agreement must not evict the
        # change it agrees with.
        if correction.is_confirmation:
            self.confirmations[correction.shortcode] = correction
        if correction.add or correction.remove:
            self.latest[correction.shortcode] = correction
        return self.path

    def as_eval_cases(self) -> list[dict]:
        """Decisions expressed as gold cases.

        This is the point of the whole layer: the eval set grows as a by-product of using
        the tool, without anyone sitting down to label anything. `remove` is the more
        valuable half - a label a human deleted is a confirmed false positive, and false
        positives are what a hand-written gold set is worst at capturing.

        Confirmations come in as must_include cases for the set that was affirmed. They
        are what gives the measurement a denominator: corrections alone say how often the
        classifier was wrong and never how often it was asked.
        """
        cases = [
            {
                "shortcode": c.shortcode,
                "must_include": sorted(c.add),
                "must_exclude": sorted(c.remove),
                "note": c.note,
            }
            for c in self.latest.values()
            if c.add or c.remove
        ]
        cases += [
            {
                "shortcode": c.shortcode,
                "must_include": sorted(c.confirmed or []),
                "must_exclude": [],
                "note": c.note,
                "confirmed": True,
            }
            for c in self.confirmations.values()
            # A shortcode with both is already represented by its correction, and the
            # affirmation of the corrected set would duplicate rather than add to it.
            if c.shortcode not in self.latest
        ]
        return cases


def _strings(value) -> list[str]:
    """Coerce a field to a list of non-empty strings.

    Same defence as the classifier's: a bare string here would otherwise be iterated one
    character at a time, and a correction reading `"add": "Editing"` is exactly the kind
    of thing a person writes by hand.
    """
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]
