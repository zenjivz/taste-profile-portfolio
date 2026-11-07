"""Tests for the vault writer and taxonomy. stdlib unittest - no install step.

Run:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vault_writer import ReelRecord, Taxonomy, normalize, render_reel, write_all, write_reel
from vault_writer.models import (
    SOURCE_CLASSIFIER,
    SOURCE_SCRAPED_CAPTION,
    SOURCE_WEBHOOK_TITLE,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "reels.sample.json"


def load_fixtures() -> list[tuple[ReelRecord, list[str]]]:
    out = []
    for d in json.loads(FIXTURES.read_text("utf-8")):
        rec = ReelRecord(
            reel_video_id=d["id"],
            url=d["url"],
            shared_at=datetime.fromisoformat(d["date"]),
            sender_id="synthetic-sample",
            title=d["title"],
        )
        if rec.title:
            rec.attribute("title", SOURCE_WEBHOOK_TITLE)
        out.append((rec, d["topics"]))
    return out


class TestNormalize(unittest.TestCase):
    def test_case_punctuation_whitespace(self):
        for raw in ("Coffee Gear", "coffee-gear", "  COFFEE   gear ", "coffee/gear"):
            self.assertEqual(normalize(raw), "coffee gear", raw)

    def test_naive_singularise(self):
        self.assertEqual(normalize("grinders"), "grinder")
        self.assertEqual(normalize("bars"), "bar")

    def test_leaves_short_and_double_s_alone(self):
        self.assertEqual(normalize("gas"), "gas")       # too short to trim
        self.assertEqual(normalize("dress"), "dress")   # -ss is not a plural


class TestTaxonomyResolution(unittest.TestCase):
    def setUp(self):
        self.tax = Taxonomy(canonicals={"coffee": "Coffee", "coffee gear": "Coffee Gear"})

    def test_exact_after_normalize(self):
        r = self.tax.resolve("  COFFEE-Gear ")
        self.assertEqual(r.canonical, "Coffee Gear")
        self.assertFalse(r.is_new)
        self.assertEqual(r.matched_via, "exact")

    def test_alias(self):
        tax = Taxonomy(canonicals={"coffee": "Coffee"}, aliases={"espresso": "coffee"})
        r = tax.resolve("Espresso")
        self.assertEqual(r.canonical, "Coffee")
        self.assertFalse(r.is_new)
        self.assertEqual(r.matched_via, "alias")

    def test_fuzzy_catches_typo(self):
        r = self.tax.resolve("cofee gear")
        self.assertEqual(r.canonical, "Coffee Gear")
        self.assertEqual(r.matched_via, "fuzzy")
        self.assertGreaterEqual(r.score, self.tax.threshold)

    def test_mints_when_nothing_close(self):
        r = self.tax.resolve("fashion")
        self.assertEqual(r.canonical, "Fashion")
        self.assertTrue(r.is_new)
        self.assertEqual(r.matched_via, "minted")

    def test_resolve_all_collapses_duplicates(self):
        got = self.tax.resolve_all(["coffee", "Coffee", "COFFEE "])
        self.assertEqual(got, ["Coffee"])

    def test_empty_label_rejected(self):
        with self.assertRaises(ValueError):
            self.tax.resolve("   ")

    def test_drift_log_records_mints(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "drift.jsonl"
            tax = Taxonomy(canonicals={"coffee": "Coffee"}, drift_log=log)
            tax.resolve("coffee")   # reuse - must not log
            tax.resolve("fashion")  # mint - must log
            entries = [json.loads(x) for x in log.read_text("utf-8").splitlines()]
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["minted"], "Fashion")
            self.assertEqual(entries[0]["nearest_existing"], "coffee")


class PathSeparators(unittest.TestCase):
    """A label is a name, never a path.

    `ensure_cluster` writes `clusters/<label>.md` with the label verbatim, so a separator
    relocates the note instead of naming it - silently on POSIX, as an OSError from an
    unrelated layer on Windows. The taxonomy is the chokepoint because every label the
    writer sees came out of `resolve_all`, so closing it here closes it everywhere.

    Both separators are checked on every route, not just the platform's own: the vault is
    synced between machines and the alias file is checked in, so a backslash written on
    Windows has to be caught when it is read on Linux.
    """

    def test_a_proposed_label_with_a_separator_is_rejected(self):
        tax = Taxonomy(canonicals={"coffee": "Coffee"})
        for raw in ("Film/TV", "Film\\TV"):
            with self.subTest(raw=raw), self.assertRaises(ValueError) as ctx:
                tax.resolve(raw)
            self.assertIn("path separator", str(ctx.exception))

    def test_rejection_beats_normalisation(self):
        """normalize() would strip the separator, so the guard has to run before it.

        Otherwise "Film/TV" quietly becomes "Film Tv" and the malformed proposal is never
        visible - the label is fine, but nothing records that the model produced a path.
        """
        tax = Taxonomy()
        with self.assertRaises(ValueError):
            tax.resolve("Film/TV")
        self.assertEqual(tax.canonicals, {})

    def test_a_canonical_with_a_separator_is_rejected_at_construction(self):
        """Display forms are not normalised, so this is the route that could survive."""
        with self.assertRaises(ValueError):
            Taxonomy(canonicals={"film tv": "Film/TV"})

    def test_an_alias_with_a_separator_is_rejected_at_construction(self):
        with self.assertRaises(ValueError):
            Taxonomy(aliases={"film/tv": "Editing"})
        with self.assertRaises(ValueError):
            Taxonomy(aliases={"telly": "Film/TV"})

    def test_a_nested_cluster_note_is_not_part_of_the_vocabulary(self):
        """The consequence of the writer's old behaviour, pinned so it stays visible.

        A note written to `clusters/Film/TV.md` is invisible to the non-recursive glob, so
        the label would be absent from the vocabulary the classifier is shown and would
        re-mint on the next reel. This is what the rejection above prevents, stated from
        the reading side.
        """
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            (vault / "clusters" / "Film").mkdir(parents=True)
            (vault / "clusters" / "TV.md").write_text("x", encoding="utf-8")
            (vault / "clusters" / "Film" / "TV.md").write_text("x", encoding="utf-8")
            self.assertEqual(sorted(Taxonomy.from_vault(vault).canonicals.values()), ["TV"])

    def test_ordinary_punctuation_still_resolves(self):
        """The guard names two characters. It must not become a general punctuation ban."""
        tax = Taxonomy()
        self.assertEqual(tax.resolve("Bar & Grill #2").canonical, "Bar Grill 2")
        self.assertEqual(tax.resolve("hi-fi").canonical, "Hi Fi")


class TestNearSynonymsAreNotCaughtByFuzzy(unittest.TestCase):
    """Documents the real limit of string similarity - see fixtures/README.md.

    These assertions exist to fail loudly if someone lowers the threshold far enough to
    'fix' near-synonyms, because doing so collapses genuinely distinct labels instead.
    """

    def test_espresso_and_cafes_score_far_below_threshold(self):
        for word in ("espresso", "cafe"):
            score = SequenceMatcher(None, word, "coffee").ratio()
            self.assertLess(score, 0.7, f"{word} vs coffee = {score:.3f}")

    def test_they_mint_separate_clusters(self):
        tax = Taxonomy(canonicals={"coffee": "Coffee"})
        self.assertTrue(tax.resolve("espresso").is_new)
        self.assertTrue(tax.resolve("cafes").is_new)


class TestRender(unittest.TestCase):
    def _record(self, **kw):
        base = dict(
            reel_video_id="1",
            url="https://example.invalid/reel/x",
            shared_at=datetime(2026, 3, 2, 9, 14, tzinfo=timezone.utc),
            sender_id="S",
        )
        base.update(kw)
        return ReelRecord(**base)

    def test_no_content_degrades_honestly(self):
        md = render_reel(self._record(), [])
        self.assertIn("No classifiable content was available", md)

    def test_content_note_has_no_disclaimer(self):
        rec = self._record(title="t", summary="A reel about pour over.")
        md = render_reel(rec, ["Coffee"])
        self.assertNotIn("No classifiable content", md)
        self.assertIn("[[Coffee]]", md)

    def test_frontmatter_quotes_and_escapes(self):
        rec = self._record(title='he said "hi"', summary='he said "hi"')
        md = render_reel(rec, [])
        self.assertTrue(md.startswith("---\n"))
        self.assertIn('reel_video_id: "1"', md)

    def test_provenance_is_emitted(self):
        rec = self._record(title="t", topics=["Coffee"])
        rec.attribute("title", SOURCE_WEBHOOK_TITLE)
        rec.attribute("topics", SOURCE_CLASSIFIER)
        md = render_reel(rec, ["Coffee"])
        self.assertIn("provenance:", md)
        self.assertIn(SOURCE_WEBHOOK_TITLE, md)


class TestProvenanceGuards(unittest.TestCase):
    def test_unknown_source_rejected(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S")
        with self.assertRaises(ValueError):
            rec.attribute("title", "oembed.title")

    def test_unknown_field_rejected(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S")
        with self.assertRaises(ValueError):
            rec.attribute("nonexistent_field", SOURCE_WEBHOOK_TITLE)

    def test_scraped_sources_are_flagged(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S", caption="c")
        rec.attribute("caption", SOURCE_SCRAPED_CAPTION)
        self.assertTrue(rec.depends_on_non_compliant_source)

    def test_compliant_only_record_is_not_flagged(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S", title="t")
        rec.attribute("title", SOURCE_WEBHOOK_TITLE)
        self.assertFalse(rec.depends_on_non_compliant_source)

    def test_caption_and_on_screen_count_as_content(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S")
        self.assertFalse(rec.has_classifiable_content)
        rec.caption = "a caption"
        self.assertTrue(rec.has_classifiable_content)
        rec.caption = None
        rec.on_screen_text = "TIMEMORE C3"
        self.assertTrue(rec.has_classifiable_content)

    def test_has_classifiable_content(self):
        rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S")
        self.assertFalse(rec.has_classifiable_content)
        rec.title = "   "
        self.assertFalse(rec.has_classifiable_content)
        rec.title = "something"
        self.assertTrue(rec.has_classifiable_content)


class TestWriteVault(unittest.TestCase):
    def test_write_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            rec = ReelRecord("1", "https://e.invalid/r", datetime(2026, 3, 2, tzinfo=timezone.utc),
                             "S", title="t", topics=["coffee"])
            p1 = write_reel(rec, vault)
            first = p1.read_text("utf-8")
            rec2 = ReelRecord("1", "https://e.invalid/r", datetime(2026, 3, 2, tzinfo=timezone.utc),
                              "S", title="t", topics=["coffee"])
            p2 = write_reel(rec2, vault)
            self.assertEqual(p1, p2)
            self.assertEqual(first, p2.read_text("utf-8"))

    def test_cluster_note_not_clobbered(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            rec = ReelRecord("1", "u", datetime.now(timezone.utc), "S", topics=["coffee"])
            write_reel(rec, vault)
            note = vault / "clusters" / "Coffee.md"
            note.write_text(note.read_text("utf-8") + "\nmy own notes here\n", encoding="utf-8")
            rec2 = ReelRecord("2", "u", datetime.now(timezone.utc), "S", topics=["Coffee"])
            write_reel(rec2, vault)
            self.assertIn("my own notes here", note.read_text("utf-8"))

    def test_taxonomy_rebuilds_from_vault(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            write_reel(ReelRecord("1", "u", datetime.now(timezone.utc), "S",
                                  topics=["Coffee Gear"]), vault)
            # A second, independent run must reuse the label rather than mint a variant.
            rec = ReelRecord("2", "u", datetime.now(timezone.utc), "S", topics=["coffee-gear"])
            write_reel(rec, vault)
            clusters = sorted(p.stem for p in (vault / "clusters").glob("*.md"))
            self.assertEqual(clusters, ["Coffee Gear"])


class TestFixturesEndToEnd(unittest.TestCase):
    def test_all_fixtures_write_and_collapse(self):
        pairs = load_fixtures()
        self.assertEqual(len(pairs), 6)
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(drift_log=vault / "drift.jsonl")
            records = []
            for rec, raw_topics in pairs:
                rec.topics = tax.resolve_all(raw_topics) if raw_topics else []
                records.append(rec)
            write_all(records, vault)

            notes = sorted(p.stem for p in (vault / "reels").glob("*.md"))
            self.assertEqual(len(notes), 6)

            clusters = sorted(p.stem for p in (vault / "clusters").glob("*.md"))
            self.assertEqual(
                set(clusters),
                {"Paper Craft", "Lighting", "Bookbinding", "Small Space", "Ceramic", "Texture"},
            )

    def test_crossover_reel_links_both_clusters(self):
        pairs = load_fixtures()
        rec, raw = next(p for p in pairs if p[0].reel_video_id == "sample-lantern")
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            rec.topics = raw
            md = write_reel(rec, vault).read_text("utf-8")
            self.assertIn("[[Paper Craft]]", md)
            self.assertIn("[[Lighting]]", md)

    def test_empty_reel_degrades(self):
        rec = ReelRecord("empty-sample", "https://example.invalid/reels/empty",
                         datetime.now(timezone.utc), "synthetic-sample")
        self.assertFalse(rec.has_classifiable_content)
        with tempfile.TemporaryDirectory() as td:
            md = write_reel(rec, Path(td)).read_text("utf-8")
            self.assertIn("No classifiable content", md)


if __name__ == "__main__":
    unittest.main()
