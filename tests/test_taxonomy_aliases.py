"""Aliases must survive a vault wipe.

The vault is gitignored and documented as safe to delete and regenerate. An alias map that
lived only inside it would evaporate on the first regeneration, and every label it retires
would re-mint on the next classification - which is the exact failure the aliases exist to
prevent.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from vault_writer.taxonomy import Taxonomy

class AliasSourcing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.vault = root / "vault"
        (self.vault / "clusters").mkdir(parents=True)
        for label in ("Paper Craft", "Bookbinding", "Lighting"):
            (self.vault / "clusters" / f"{label}.md").write_text(f"# {label}\n", encoding="utf-8")
        self.repo_aliases = root / "taxonomy-aliases.json"
        self.repo_aliases.write_text(
            json.dumps({"Paper Folding": "Paper Craft", "Spine Stitching": "Bookbinding"}),
            encoding="utf-8",
        )
        source_path = mock.patch("vault_writer.taxonomy.__file__", str(root / "vault_writer" / "taxonomy.py"))
        source_path.start()
        self.addCleanup(source_path.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_repo_level_aliases_apply_to_a_vault_that_has_none(self):
        tax = Taxonomy.from_vault(self.vault)
        self.assertTrue(tax.aliases, "repo-level taxonomy-aliases.json was not picked up")
        self.assertEqual(tax.resolve("Paper Folding").canonical, "Paper Craft")
        self.assertEqual(tax.resolve("Spine Stitching").canonical, "Bookbinding")

    def test_a_vault_local_file_wins(self):
        (self.vault / "taxonomy-aliases.json").write_text(
            json.dumps({"Paper Folding": "Lighting"}), encoding="utf-8")
        tax = Taxonomy.from_vault(self.vault)
        self.assertEqual(tax.resolve("Paper Folding").canonical, "Lighting")

    def test_a_malformed_alias_file_does_not_break_ingestion(self):
        (self.vault / "taxonomy-aliases.json").write_text("{not json", encoding="utf-8")
        tax = Taxonomy.from_vault(self.vault)
        self.assertEqual(tax.aliases, {})
        self.assertEqual(tax.resolve("Paper Craft").canonical, "Paper Craft")

    def test_an_alias_does_not_mint(self):
        """The whole point: a retired label collapses instead of creating a cluster."""
        tax = Taxonomy.from_vault(self.vault)
        before = set(tax.canonicals)
        res = tax.resolve("Paper Folding")
        self.assertFalse(res.is_new, "alias resolution must not mint a new cluster")
        self.assertEqual(set(tax.canonicals), before)

    def test_example_aliases_do_not_form_chains(self):
        """Every alias target should itself be a plausible canonical, not another alias."""
        data = json.loads(self.repo_aliases.read_text("utf-8"))
        self.assertIsInstance(data, dict)
        keys = {k.casefold() for k in data}
        for src, target in data.items():
            self.assertTrue(target.strip(), f"{src} has an empty target")
            self.assertNotIn(
                target.casefold(), keys,
                f"{src} -> {target}, but {target} is itself aliased; resolve() does not "
                "follow chains, so this would silently not collapse",
            )


if __name__ == "__main__":
    unittest.main()
