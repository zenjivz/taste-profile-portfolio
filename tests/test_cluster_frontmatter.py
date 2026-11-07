"""Cluster notes carry `type: cluster`, and backfilling one never eats its body."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from vault_writer.writer import ensure_cluster

LEGACY = """# Fashion

Reels filed here appear under **Backlinks** - Obsidian maintains that list, so this note
stays a stub on purpose. Anything written below the line survives regeneration.

---

My own notes: this cluster is really two things and should be split.
"""


class ClusterFrontmatter(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_cluster_gets_type_and_label(self):
        text = ensure_cluster(self.vault, "Fashion").read_text("utf-8")
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("type: cluster", text)
        self.assertIn('label: "Fashion"', text)
        self.assertIn("# Fashion", text)

    def test_legacy_note_is_backfilled_without_losing_the_body(self):
        path = self.vault / "clusters" / "Fashion.md"
        path.parent.mkdir(parents=True)
        path.write_text(LEGACY, encoding="utf-8")

        ensure_cluster(self.vault, "Fashion")
        text = path.read_text("utf-8")

        self.assertIn("type: cluster", text)
        self.assertIn("My own notes: this cluster is really two things", text)
        self.assertIn("# Fashion", text)

    def test_backfill_is_idempotent(self):
        ensure_cluster(self.vault, "Fashion")
        once = (self.vault / "clusters" / "Fashion.md").read_text("utf-8")
        for _ in range(3):
            ensure_cluster(self.vault, "Fashion")
        self.assertEqual((self.vault / "clusters" / "Fashion.md").read_text("utf-8"), once)
        self.assertEqual(once.count("type: cluster"), 1)

    def test_existing_frontmatter_is_left_alone(self):
        path = self.vault / "clusters" / "Fashion.md"
        path.parent.mkdir(parents=True)
        custom = '---\ntype: cluster\nlabel: "Fashion"\ncolor: red\n---\n\n# Fashion\n'
        path.write_text(custom, encoding="utf-8")
        ensure_cluster(self.vault, "Fashion")
        self.assertEqual(path.read_text("utf-8"), custom)

    def test_label_is_written_as_a_quoted_yaml_scalar(self):
        """Labels come from an LLM, so the scalar must survive punctuation."""
        text = ensure_cluster(self.vault, "Bar & Grill #2").read_text("utf-8")
        label_line = next(l for l in text.splitlines() if l.startswith("label:"))
        self.assertEqual(label_line, 'label: "Bar & Grill #2"')

    def test_a_path_separator_would_relocate_the_note_rather_than_name_it(self):
        """Which is why the taxonomy rejects one before the writer ever sees it.

        This used to assert an OSError, which only happens on Windows: `Film"TV` is a
        legal POSIX filename, so the test passed on the machine it was written on and
        failed everywhere else. Worse, it documented the wrong behaviour - the dangerous
        character is the separator, and on POSIX that one does not raise at all. It
        silently writes a directory deeper, out of the flat `clusters/` vocabulary that
        `Taxonomy.from_vault` globs, so the label survives in the note and disappears from
        the vocabulary.

        The behaviour is pinned here rather than fixed here. `ensure_cluster` trusts its
        caller by design; see its docstring and `test_vault_writer.PathSeparators` for the
        layer that enforces the rule.
        """
        path = ensure_cluster(self.vault, "Film/TV")
        self.assertEqual(path, self.vault / "clusters" / "Film" / "TV.md")
        self.assertEqual(list((self.vault / "clusters").glob("*.md")), [])


if __name__ == "__main__":
    unittest.main()
