"""Cost accounting: the distinctions that make the number trustworthy.

Two of them carry the weight:

  UNKNOWN MODEL -> None, never a guess. Pricing an unrecognised model at a neighbour's
  rate produces a figure that looks authoritative and is wrong, which is worse than a
  blank - a blank prompts someone to add the row.

  "NOT PRICED" -> None, never 0.0. A corpus total of $0.00 reads as "this is free". A
  blank reads as "nobody has measured this yet". They are opposite facts.
"""

import unittest
from datetime import date, timedelta

from ingest.cost import (INTRO_RATES, RATES, Ledger, Rate, Usage, estimate,
                         rate_for)


class TestRateLookup(unittest.TestCase):
    def test_known_model(self):
        r = rate_for("claude-opus-5")
        self.assertIsNotNone(r)
        self.assertEqual((r.input_usd, r.output_usd), (5.00, 25.00))

    def test_unknown_model_returns_none(self):
        self.assertIsNone(rate_for("gpt-9"))
        self.assertIsNone(rate_for(""))
        self.assertIsNone(rate_for("   "))

    def test_strips_provider_prefix(self):
        # classify.py and ocr.py both report "anthropic:<model>".
        self.assertEqual(rate_for("anthropic:claude-opus-5"), rate_for("claude-opus-5"))


class TestIntroPricing(unittest.TestCase):
    """The dated-rate mechanism, exercised against a fixture rather than a live promotion.

    These tests used to assert the real Claude Sonnet 5 promotion: $2/$10 "through
    2026-08-31", reverting to $3/$15 after. The promotion did not revert - it became the
    standard price and the increase was cancelled - so from 1 September the fallback took
    over and every costed call was reported 50% high for two months, with three green tests
    asserting that it should be.

    That is the hazard of testing a prediction about the outside world as though it were
    behaviour. The mechanism is ours and is worth testing; what a vendor will charge in
    September is not, so it is a fixture now and the real table is checked separately.
    """

    PROMO = Rate(1.00, 5.00)
    UNTIL = date(2099, 1, 1)

    def setUp(self):
        self._saved = dict(INTRO_RATES)
        INTRO_RATES["test-model"] = (self.PROMO, self.UNTIL)
        RATES["test-model"] = Rate(9.00, 45.00)
        self.addCleanup(RATES.pop, "test-model", None)

    def tearDown(self):
        INTRO_RATES.clear()
        INTRO_RATES.update(self._saved)

    def test_promo_rate_applies_inside_the_window(self):
        inside = rate_for("test-model", self.UNTIL)
        self.assertEqual((1.00, 5.00), (inside.input_usd, inside.output_usd))

    def test_standard_rate_applies_after_it(self):
        after = rate_for("test-model", self.UNTIL + timedelta(days=1))
        self.assertEqual((9.00, 45.00), (after.input_usd, after.output_usd))

    def test_the_two_actually_differ(self):
        self.assertNotEqual(rate_for("test-model", self.UNTIL),
                            rate_for("test-model", self.UNTIL + timedelta(days=1)))


class TestLivePrices(unittest.TestCase):
    """The models this pipeline actually bills against.

    Verified against platform.claude.com/docs/en/about-claude/pricing on 2026-11-01.
    """

    def test_no_live_promotions_are_currently_encoded(self):
        """A dated rate that expires INTO a higher number is a silent, self-inflicted bug.

        Nothing notices: the fallback is a plausible number, not an error. This lives here
        rather than on TestIntroPricing, whose setUp injects a fixture entry and would see
        its own. If an entry is added to INTRO_RATES again it should be because a price is
        genuinely scheduled to DROP, and this test is the place to say so.
        """
        self.assertEqual({}, INTRO_RATES)

    def test_sonnet_5_is_two_and_ten(self):
        """The pipeline's default for both classify and vision."""
        r = rate_for("claude-sonnet-5")
        self.assertEqual((2.00, 10.00), (r.input_usd, r.output_usd))

    def test_haiku_5_5_is_priceable(self):
        """The cheap option for the vision stage, which is ~87% of per-reel cost."""
        r = rate_for("claude-haiku-5-5")
        self.assertEqual((0.10, 0.50), (r.input_usd, r.output_usd))

    def test_haiku_is_far_cheaper_than_sonnet(self):
        sonnet, haiku = rate_for("claude-sonnet-5"), rate_for("claude-haiku-5-5")
        self.assertGreaterEqual(sonnet.input_usd / haiku.input_usd, 10)
        self.assertGreaterEqual(sonnet.output_usd / haiku.output_usd, 10)

    def test_both_configurable_defaults_are_priceable(self):
        """config.py defaults ANTHROPIC_MODEL and VISION_MODEL to this id."""
        self.assertIsNotNone(rate_for("claude-sonnet-5"))


class TestEstimate(unittest.TestCase):
    def test_arithmetic(self):
        # 1M in + 1M out on Opus 5 is exactly $5 + $25.
        self.assertEqual(estimate("claude-opus-5", 1_000_000, 1_000_000), 30.0)

    def test_unknown_model_is_unpriceable(self):
        self.assertIsNone(estimate("gpt-9", 1000, 1000))

    def test_zero_tokens_is_priced_at_zero_not_unpriced(self):
        self.assertEqual(estimate("claude-opus-5", 0, 0), 0.0)


class _FakeUsage:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class _FakeResponse:
    def __init__(self, usage):
        self.usage = usage


class TestUsageFromResponse(unittest.TestCase):
    def test_counts_cache_tokens_toward_input(self):
        resp = _FakeResponse(_FakeUsage(
            input_tokens=100, output_tokens=50,
            cache_creation_input_tokens=20, cache_read_input_tokens=30,
        ))
        u = Usage.from_response("classify", "claude-opus-5", resp)
        self.assertEqual(u.input_tokens, 150)
        self.assertEqual(u.output_tokens, 50)

    def test_tolerates_a_missing_usage_block(self):
        u = Usage.from_response("classify", "claude-opus-5", _FakeResponse(None))
        self.assertEqual((u.input_tokens, u.output_tokens), (0, 0))
        self.assertEqual(u.usd, 0.0)


class TestLedger(unittest.TestCase):
    def test_empty_ledger_is_none_not_zero(self):
        self.assertIsNone(Ledger().total_usd)

    def test_unpriceable_entries_alone_are_none(self):
        led = Ledger()
        led.add(Usage("transcribe", "faster-whisper:base", 0, 0, None))
        self.assertIsNone(led.total_usd)

    def test_sums_only_priced_entries(self):
        led = Ledger()
        led.add(Usage("classify", "claude-opus-5", 1000, 100, 0.0075))
        led.add(Usage("transcribe", "faster-whisper:base", 0, 0, None))
        self.assertEqual(led.total_usd, 0.0075)

    def test_add_ignores_none(self):
        led = Ledger()
        led.add(None)
        self.assertEqual(led.entries, [])

    def test_detail_is_keyed_by_stage(self):
        led = Ledger()
        led.add(Usage("classify", "claude-opus-5", 10, 5, 0.001))
        led.add(Usage("on-screen-text", "claude-opus-5", 20, 5, 0.002))
        detail = led.to_detail()
        self.assertEqual(sorted(detail), ["classify", "on-screen-text"])
        self.assertEqual(detail["classify"]["in"], 10)

    def test_total_survives_a_stage_key_collision(self):
        # to_detail() keeps the last call per stage, so a stage that ran twice would
        # under-report there. The total is summed from entries and must not.
        led = Ledger()
        led.add(Usage("classify", "claude-opus-5", 10, 5, 0.001))
        led.add(Usage("classify", "claude-opus-5", 10, 5, 0.001))
        self.assertEqual(len(led.to_detail()), 1)
        self.assertEqual(led.total_usd, 0.002)


if __name__ == "__main__":
    unittest.main()
