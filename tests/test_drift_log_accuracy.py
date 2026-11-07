"""The drift log is the instrument for the doc's named label-drift risk.

An instrument that double-counts is worse than no instrument, because it reads as data.
These tests exist because write_all originally built its own Taxonomy and silently
re-resolved labels the caller had already resolved, logging every mint twice.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vault_writer import ReelRecord, Taxonomy, write_all


def _rec(rid: str, topics: list[str]) -> ReelRecord:
    return ReelRecord(rid, "https://e.invalid/r", datetime.now(timezone.utc), "S",
                      title="t", topics=topics)


class TestDriftLogAccuracy(unittest.TestCase):
    def test_one_mint_event_per_new_label(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(drift_log=vault / "drift.jsonl")
            records = [_rec("1", tax.resolve_all(["coffee", "fashion"])),
                       _rec("2", tax.resolve_all(["coffee"]))]
            write_all(records, vault, taxonomy=tax)

            events = [json.loads(x) for x in (vault / "drift.jsonl").read_text("utf-8").splitlines()]
            clusters = sorted(p.stem for p in (vault / "clusters").glob("*.md"))

            self.assertEqual(clusters, ["Coffee", "Fashion"])
            self.assertEqual(len(events), 2, f"expected 1 event per label, got {events}")
            self.assertEqual(sorted(e["minted"] for e in events), ["Coffee", "Fashion"])

    def test_caller_taxonomy_is_not_replaced(self):
        """A caller-supplied alias table must survive into write_all."""
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            tax = Taxonomy(canonicals={"coffee": "Coffee"},
                           aliases={"espresso": "coffee"},
                           drift_log=vault / "drift.jsonl")
            write_all([_rec("1", tax.resolve_all(["espresso"]))], vault, taxonomy=tax)
            clusters = sorted(p.stem for p in (vault / "clusters").glob("*.md"))
            self.assertEqual(clusters, ["Coffee"])
            self.assertFalse((vault / "drift.jsonl").exists(),
                             "aliased label should not count as drift")

    def test_default_taxonomy_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            write_all([_rec("1", ["coffee"])], vault)
            self.assertTrue((vault / "clusters" / "Coffee.md").exists())


if __name__ == "__main__":
    unittest.main()
