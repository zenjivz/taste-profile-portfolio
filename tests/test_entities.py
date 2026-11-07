"""EntityResolver: what it must collapse, and what it must never collapse.

The second half is the important one. A resolver that merges too eagerly turns "iPhone 15"
and "iPhone 15 Pro" into one node, and a graph claiming three reels recommended the Pro
when one recommended the base model is worse than having no product graph at all. Every
"must not merge" case here is a real product pair, not a synthetic string.
"""

import json
import tempfile
import unittest
from pathlib import Path

from vault_writer.entities import (
    EntityResolver,
    _generic_suffix_match,
    display_form,
)
from vault_writer.taxonomy import normalize


class TestDisplayForm(unittest.TestCase):
    def test_preserves_meaningful_casing(self):
        # titleize() would give "Iphone 15" and "A7 Iii". Product names carry casing a
        # normaliser has no business inventing.
        self.assertEqual(display_form("iPhone 15"), "iPhone 15")
        self.assertEqual(display_form("Sony A7 III"), "Sony A7 III")
        self.assertEqual(display_form("  DaVinci   Resolve "), "DaVinci Resolve")


class TestGenericSuffix(unittest.TestCase):
    def test_matches_only_trailing_category_nouns(self):
        self.assertTrue(_generic_suffix_match("timemore c3", "timemore c3 grinder"))
        self.assertTrue(_generic_suffix_match("fellow stagg", "fellow stagg kettle"))

    def test_rejects_distinguishing_suffixes(self):
        # "pro" is deliberately absent from GENERIC_SUFFIXES.
        self.assertFalse(_generic_suffix_match("iphone 15", "iphone 15 pro"))
        self.assertFalse(_generic_suffix_match("sony a7", "sony a7 iv"))

    def test_requires_two_shared_tokens(self):
        # Otherwise a brand absorbs its entire catalogue.
        self.assertFalse(_generic_suffix_match("nike", "nike bag"))

    def test_requires_a_prefix_not_a_bag_of_tokens(self):
        self.assertFalse(_generic_suffix_match("timemore c3", "c3 timemore grinder"))


class TestResolver(unittest.TestCase):
    def setUp(self):
        self.r = EntityResolver("product")

    def test_collapses_case_and_category_noun(self):
        first = self.r.resolve("Timemore C3")
        self.assertTrue(first.is_new)
        self.assertEqual(first.canonical, "Timemore C3")

        for variant in ("TIMEMORE C3", "Timemore C3 grinder", "timemore c3 grinder"):
            got = self.r.resolve(variant)
            self.assertFalse(got.is_new, f"{variant!r} minted a rival entity")
            self.assertEqual(got.canonical, "Timemore C3")

        self.assertEqual(len(self.r.canonicals), 1)

    def test_keeps_distinct_products_distinct(self):
        for name in ("iPhone 15", "iPhone 15 Pro", "Sony A7 III", "Sony A7 IV"):
            self.r.resolve(name)
        self.assertEqual(sorted(self.r.canonicals.values()),
                         ["Sony A7 III", "Sony A7 IV", "iPhone 15", "iPhone 15 Pro"])

    def test_a_threshold_low_enough_to_collapse_variants_would_merge_real_products(self):
        """The measurement that justifies the containment rule over a lower threshold.

        Collapsing "Timemore C3" into "Timemore C3 grinder" by fuzzy matching alone needs
        a threshold at or below their similarity. At that threshold, "Sony A7 III" and
        "Sony A7 IV" - two different cameras - also merge, because they score far higher.

        So there is no threshold that catches the variants without also destroying real
        distinctions, which is why GENERIC_SUFFIXES exists.
        """
        from difflib import SequenceMatcher

        def sim(a, b):
            return SequenceMatcher(None, normalize(a), normalize(b)).ratio()

        variant = sim("Timemore C3", "Timemore C3 grinder")
        distinct = sim("Sony A7 III", "Sony A7 IV")

        self.assertLess(variant, distinct,
                        "the pair that must merge is less similar than the pair that "
                        "must not - no threshold can separate them")
        # And both resolvers' thresholds sit safely above the distinct pair.
        from vault_writer.entities import DEFAULT_THRESHOLD as ENTITY_THRESHOLD
        from vault_writer.taxonomy import DEFAULT_THRESHOLD as TOPIC_THRESHOLD
        self.assertLess(distinct, ENTITY_THRESHOLD)
        self.assertLess(distinct, TOPIC_THRESHOLD)

    def test_shorter_name_wins_even_when_seen_second(self):
        self.r.resolve("Fellow Stagg kettle")
        got = self.r.resolve("Fellow Stagg")
        self.assertFalse(got.is_new)
        self.assertEqual(got.canonical, "Fellow Stagg")
        self.assertEqual(list(self.r.canonicals.values()), ["Fellow Stagg"])
        # The longer spelling must keep resolving after being re-homed.
        self.assertEqual(self.r.resolve("Fellow Stagg kettle").canonical, "Fellow Stagg")

    def test_resolve_all_dedupes_after_collapse(self):
        out = self.r.resolve_all(["Timemore C3", "Timemore C3 grinder", "", "  "])
        self.assertEqual(out, ["Timemore C3"])

    def test_resolve_all_survives_punctuation_only_names(self):
        """The live corpus really does contain a product recorded as "[".

        One character in one array must not abort a backfill over the whole corpus, so
        resolve_all drops what normalises to nothing instead of raising - while resolve()
        on its own still raises, because a caller asking about one name deserves an error
        rather than a silent empty answer.
        """
        out = self.r.resolve_all(["Hario V60", "[", "]", "...", "Comandante"])
        self.assertEqual(out, ["Hario V60", "Comandante"])
        with self.assertRaises(ValueError):
            self.r.resolve("[")

    def test_empty_name_is_an_error_not_a_silent_mint(self):
        with self.assertRaises(ValueError):
            self.r.resolve("   ")

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            EntityResolver("topic")


class TestTokenWiseFuzzy(unittest.TestCase):
    """Regression cases taken from the live corpus on 2026-08-19, not invented.

    Whole-string SequenceMatcher fired exactly once across 101 real product names and was
    wrong. These lock in both halves of the replacement: the merge it must not make, and
    the merge it must still make.
    """

    def test_does_not_merge_the_oil_and_the_foam(self):
        r = EntityResolver("product")
        r.resolve("Orien Mugwort Zero Film Cleansing Foam")
        got = r.resolve("Orien Mugwort Zero Film Cleansing Oil")
        self.assertTrue(got.is_new, "oil merged into foam - two products, one node")
        self.assertEqual(len(r.canonicals), 2)

    def test_whole_string_similarity_would_have_merged_them(self):
        # Proves the case is a real trap and not one this threshold happens to dodge.
        from difflib import SequenceMatcher
        from vault_writer.entities import DEFAULT_THRESHOLD
        score = SequenceMatcher(
            None,
            normalize("Orien Mugwort Zero Film Cleansing Foam"),
            normalize("Orien Mugwort Zero Film Cleansing Oil"),
        ).ratio()
        self.assertGreater(score, DEFAULT_THRESHOLD)

    def test_still_absorbs_a_typo(self):
        r = EntityResolver("product")
        r.resolve("Comandante")
        got = r.resolve("Commandante")
        self.assertFalse(got.is_new)
        self.assertEqual(got.matched_via, "fuzzy")
        self.assertEqual(got.canonical, "Comandante")

    def test_differing_token_counts_never_fuzzy_match(self):
        r = EntityResolver("product")
        r.resolve("The Ordinary")
        got = r.resolve("The Ordinary Glycolic Acid 7% Exfoliating Toner")
        self.assertTrue(got.is_new)

    def test_sibling_variants_stay_apart(self):
        r = EntityResolver("product")
        r.resolve("HARIO Alpha Dripper Ceramic")
        got = r.resolve("HARIO Alpha Dripper Tritan")
        self.assertTrue(got.is_new)


class TestAliasFile(unittest.TestCase):
    def test_loads_the_kind_it_was_asked_for(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "entity-aliases.json"
            path.write_text(json.dumps({
                "product": {"Timemore Chestnut C3": "Timemore C3"},
                "place": {"Shimokita": "Shimokitazawa"},
            }), encoding="utf-8")

            prod = EntityResolver.load("product", aliases_path=path)
            self.assertEqual(prod.resolve("Timemore Chestnut C3").canonical, "Timemore C3")

            place = EntityResolver.load("place", aliases_path=path)
            self.assertEqual(place.resolve("Shimokita").canonical, "Shimokitazawa")
            # A product alias must not leak into the place vocabulary.
            self.assertNotIn(normalize("Timemore Chestnut C3"), place.aliases)

    def test_malformed_file_does_not_break_ingestion(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "entity-aliases.json"
            path.write_text("{ not json", encoding="utf-8")
            r = EntityResolver.load("product", aliases_path=path)
            self.assertEqual(r.aliases, {})
            self.assertEqual(r.resolve("Timemore C3").canonical, "Timemore C3")

    def test_missing_file_is_fine(self):
        r = EntityResolver.load("product", aliases_path=Path("does-not-exist.json"))
        self.assertEqual(r.aliases, {})


class TestDriftLog(unittest.TestCase):
    def test_mints_are_logged_with_their_kind(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "drift.jsonl"
            r = EntityResolver("product", drift_log=log)
            r.resolve("Timemore C3")
            r.resolve("Timemore C3 grinder")  # collapses - must NOT be logged as a mint

            lines = [json.loads(l) for l in log.read_text("utf-8").splitlines()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]["kind"], "product")
            self.assertEqual(lines[0]["minted"], "Timemore C3")


if __name__ == "__main__":
    unittest.main()
