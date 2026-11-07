"""Corrections are the last word on a reel's topics, and must survive a vault wipe."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from vault_writer.corrections import Correction, Corrections


class Apply(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "corrections.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def _with(self, *lines: dict) -> Corrections:
        self.path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
        return Corrections.load(self.path)

    def test_no_correction_leaves_topics_untouched(self):
        fixes = Corrections.load(self.path)
        self.assertEqual(fixes.apply("ABC", ["Travel", "Editing"]), ["Travel", "Editing"])

    def test_add_appends_preserving_order(self):
        fixes = self._with({"shortcode": "ABC", "add": ["Editing"]})
        self.assertEqual(fixes.apply("ABC", ["Travel"]), ["Travel", "Editing"])

    def test_remove_drops(self):
        fixes = self._with({"shortcode": "ABC", "remove": ["Travel"]})
        self.assertEqual(fixes.apply("ABC", ["Travel", "Editing"]), ["Editing"])

    def test_matching_is_case_insensitive(self):
        """A correction is typed by hand; canonical casing is not the typist's problem."""
        fixes = self._with({"shortcode": "ABC", "remove": ["travel"], "add": ["EDITING"]})
        self.assertEqual(fixes.apply("ABC", ["Travel"]), ["EDITING"])

    def test_add_does_not_duplicate_an_existing_label(self):
        fixes = self._with({"shortcode": "ABC", "add": ["editing"]})
        self.assertEqual(fixes.apply("ABC", ["Editing"]), ["Editing"])

    def test_remove_then_add_the_same_label_keeps_it(self):
        """Removals run first, so the outcome does not depend on dict ordering."""
        fixes = self._with({"shortcode": "ABC", "remove": ["Travel"], "add": ["Travel"]})
        self.assertEqual(fixes.apply("ABC", ["Travel", "Editing"]), ["Editing", "Travel"])

    def test_only_the_named_reel_is_affected(self):
        fixes = self._with({"shortcode": "ABC", "remove": ["Travel"]})
        self.assertEqual(fixes.apply("XYZ", ["Travel"]), ["Travel"])

    def test_last_entry_wins_per_shortcode(self):
        """Append-only: a changed mind supersedes, and the history stays on disk."""
        fixes = self._with(
            {"shortcode": "ABC", "add": ["Travel"]},
            {"shortcode": "ABC", "add": ["Editing"]},
        )
        self.assertEqual(fixes.apply("ABC", []), ["Editing"])
        self.assertEqual(len(self.path.read_text("utf-8").strip().splitlines()), 2)


class Robustness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "corrections.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def test_absent_file_is_empty_not_an_error(self):
        self.assertEqual(len(Corrections.load(self.path)), 0)

    def test_one_broken_line_does_not_cost_the_others(self):
        """The file is hand-editable by design, so assume it will be hand-broken."""
        self.path.write_text(
            '{"shortcode": "ABC", "add": ["Editing"]}\n'
            "{ this is not json\n"
            '{"shortcode": "XYZ", "add": ["Travel"]}\n',
            encoding="utf-8",
        )
        fixes = Corrections.load(self.path)
        self.assertEqual(len(fixes), 2)
        self.assertEqual(fixes.apply("ABC", []), ["Editing"])

    def test_bare_string_is_not_split_into_letters(self):
        """Same defence as the classifier's - "add": "Editing" is what a person writes."""
        self.path.write_text('{"shortcode": "ABC", "add": "Editing"}', encoding="utf-8")
        self.assertEqual(Corrections.load(self.path).apply("ABC", []), ["Editing"])

    def test_entry_without_a_shortcode_is_skipped(self):
        self.path.write_text('{"add": ["Editing"]}', encoding="utf-8")
        self.assertEqual(len(Corrections.load(self.path)), 0)

    def test_blank_and_comment_lines_are_ignored(self):
        self.path.write_text(
            "# notes to self\n\n" '{"shortcode": "ABC", "add": ["Editing"]}\n',
            encoding="utf-8",
        )
        self.assertEqual(len(Corrections.load(self.path)), 1)


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "corrections.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def test_record_then_reload(self):
        fixes = Corrections.load(self.path)
        fixes.record(Correction("ABC", add=["Editing"], remove=["Travel"], note="why"))
        again = Corrections.load(self.path)
        self.assertEqual(again.apply("ABC", ["Travel"]), ["Editing"])
        self.assertEqual(again.for_reel("ABC").note, "why")

    def test_record_creates_the_file(self):
        self.assertFalse(self.path.exists())
        Corrections.load(self.path).record(Correction("ABC", add=["Editing"]))
        self.assertTrue(self.path.is_file())

    def test_recorded_entry_is_timestamped(self):
        Corrections.load(self.path).record(Correction("ABC", add=["Editing"]))
        row = json.loads(self.path.read_text("utf-8").strip())
        self.assertIn("at", row)
        self.assertTrue(row["at"])

    def test_as_eval_cases_captures_both_directions(self):
        """The payoff: the eval set grows without anyone sitting down to label."""
        fixes = self._loaded({"shortcode": "ABC", "add": ["Editing"], "remove": ["Travel"]})
        cases = fixes.as_eval_cases()
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["must_include"], ["Editing"])
        self.assertEqual(cases[0]["must_exclude"], ["Travel"])

    def _loaded(self, *lines):
        self.path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
        return Corrections.load(self.path)


class Confirmations(unittest.TestCase):
    """Agreements are recorded the same way disagreements are, and must not act like them."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "corrections.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def _loaded(self, *lines: dict) -> Corrections:
        self.path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
        return Corrections.load(self.path)

    def test_confirmation_changes_no_labels(self):
        fixes = self._loaded({"shortcode": "ABC", "confirmed": ["Travel", "Editing"]})
        self.assertEqual(fixes.apply("ABC", ["Travel", "Editing"]), ["Travel", "Editing"])

    def test_confirmation_after_correction_does_not_revert_it(self):
        """The bug a single last-wins map would have shipped.

        Correct a reel, then agree with the result you are looking at. If the confirmation
        landed in the same map, its empty add/remove would evict the correction and the
        label would come back on the next re-ingest - the tool undoing an edit at the exact
        moment the user endorsed it.
        """
        fixes = self._loaded(
            {"shortcode": "ABC", "add": ["Editing"], "remove": ["Travel"]},
            {"shortcode": "ABC", "confirmed": ["Editing"]},
        )
        self.assertEqual(fixes.apply("ABC", ["Travel"]), ["Editing"])

    def test_confirmation_is_distinguishable_from_an_empty_correction(self):
        fixes = self._loaded(
            {"shortcode": "ABC", "confirmed": []},
            {"shortcode": "XYZ", "add": [], "remove": []},
        )
        self.assertIsNotNone(fixes.confirmation_for("ABC"))
        self.assertIsNone(fixes.confirmation_for("XYZ"))

    def test_empty_confirmation_is_a_real_answer(self):
        """'Belongs in no cluster' is a judgement, and the only way to settle an
        unlabelled reel."""
        fixes = self._loaded({"shortcode": "ABC", "confirmed": []})
        confirmation = fixes.confirmation_for("ABC")
        self.assertIsNotNone(confirmation)
        self.assertEqual(confirmation.confirmed, [])
        self.assertTrue(confirmation.is_confirmation)

    def test_round_trip_through_the_file(self):
        fixes = Corrections.load(self.path)
        fixes.record(Correction("ABC", confirmed=["Coffee"], note="looks right"))
        reloaded = Corrections.load(self.path)
        self.assertEqual(reloaded.confirmation_for("ABC").confirmed, ["Coffee"])
        self.assertEqual(reloaded.confirmation_for("ABC").note, "looks right")
        self.assertEqual(reloaded.latest, {})

    def test_eval_cases_gain_a_denominator(self):
        """Corrections alone say how often the classifier was wrong, never how often it
        was asked. Confirmations are the other half."""
        fixes = self._loaded(
            {"shortcode": "ABC", "add": ["Editing"]},
            {"shortcode": "XYZ", "confirmed": ["Coffee", "Design"]},
        )
        cases = {c["shortcode"]: c for c in fixes.as_eval_cases()}
        self.assertEqual(len(cases), 2)
        self.assertEqual(cases["XYZ"]["must_include"], ["Coffee", "Design"])
        self.assertTrue(cases["XYZ"]["confirmed"])
        self.assertNotIn("confirmed", cases["ABC"])

    def test_a_corrected_reel_is_not_counted_twice(self):
        fixes = self._loaded(
            {"shortcode": "ABC", "add": ["Editing"]},
            {"shortcode": "ABC", "confirmed": ["Editing"]},
        )
        self.assertEqual(len(fixes.as_eval_cases()), 1)


if __name__ == "__main__":
    unittest.main()
