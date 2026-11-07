"""Tests for the vault dashboard, and for the frontmatter reader underneath it.

The reader parses what writer.py emits. These two must not drift apart, so the tests
round-trip through the real writer rather than hand-written YAML.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vault_writer import ReelRecord, Taxonomy, write_dashboard, write_reel
from vault_writer.dashboard import _read_frontmatter
from vault_writer.models import SOURCE_CLASSIFIER, SOURCE_SCRAPED_CAPTION


def _rec(rid, topics=(), products=(), places=(), scraped=False):
    r = ReelRecord(rid, f"https://e.invalid/{rid}", datetime(2026, 3, 2, tzinfo=timezone.utc),
                   "S", title="t", topics=list(topics), products=list(products),
                   places=list(places))
    if topics:
        r.attribute("topics", SOURCE_CLASSIFIER)
    if scraped:
        r.caption = "a caption"
        r.attribute("caption", SOURCE_SCRAPED_CAPTION)
    return r


class TestFrontmatterRoundTrip(unittest.TestCase):
    def test_reads_back_what_writer_emitted(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            rec = _rec("1", topics=["Coffee", "Fashion"], products=["Timemore C3"],
                       places=["Shibuya, Tokyo"], scraped=True)
            path = write_reel(rec, vault, Taxonomy())
            fm = _read_frontmatter(path)

            self.assertEqual(fm["reel_video_id"], "1")
            self.assertEqual(fm["topics"], ["Coffee", "Fashion"])
            self.assertEqual(fm["products"], ["Timemore C3"])
            self.assertEqual(fm["places"], ["Shibuya, Tokyo"])
            self.assertIsInstance(fm["provenance"], dict)
            self.assertEqual(fm["provenance"]["caption"], SOURCE_SCRAPED_CAPTION)

    def test_empty_lists_parse_as_lists(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_reel(_rec("1"), Path(td), Taxonomy())
            fm = _read_frontmatter(path)
            self.assertEqual(fm["products"], [])
            self.assertEqual(fm["places"], [])


class TestDashboard(unittest.TestCase):
    def test_none_when_vault_is_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(write_dashboard(Path(td)))

    def test_counts_and_ratio(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(drift_log=vault / "drift.jsonl")
            for rid, topics in [("1", ["coffee"]), ("2", ["coffee"]), ("3", ["fashion"])]:
                r = _rec(rid, topics=tax.resolve_all(topics))
                write_reel(r, vault, tax)
            md = write_dashboard(vault).read_text("utf-8")

            self.assertIn("| Reels | 3 |", md)
            self.assertIn("| Clusters | 2 |", md)
            self.assertIn("0.67", md)          # 2 clusters / 3 reels
            self.assertIn("[[Coffee]] - 2", md)

    def test_flags_fragmentation(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(drift_log=vault / "drift.jsonl")
            for i, topic in enumerate(["coffee", "fashion", "travel", "books"]):
                write_reel(_rec(str(i), topics=tax.resolve_all([topic])), vault, tax)
            md = write_dashboard(vault).read_text("utf-8")
            self.assertIn("fragmenting", md)

    def test_counts_scraped_dependence(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            write_reel(_rec("1", topics=["Coffee"], scraped=True), vault, Taxonomy())
            write_reel(_rec("2", topics=["Coffee"]), vault, Taxonomy())
            md = write_dashboard(vault).read_text("utf-8")
            self.assertIn("| Reels depending on scraped data | 1 / 2 |", md)

    def test_surfaces_recent_mints(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(drift_log=vault / "drift.jsonl")
            write_reel(_rec("1", topics=tax.resolve_all(["espresso"])), vault, tax)
            md = write_dashboard(vault).read_text("utf-8")
            self.assertIn("Recent new labels", md)
            self.assertIn("Espresso", md)


if __name__ == "__main__":
    unittest.main()
