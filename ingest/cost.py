"""What a reel cost to ingest.

WHY THIS EXISTS

Transcription and vision are the two costed stages, and both sit behind adapters
specifically so they can be swapped (see the style note in ../CLAUDE.md). Nothing
recorded what either one actually cost, which made every swap an argument from intuition:
"Haiku would probably be cheaper here" is not a measurement, and neither is "the bill went
up a bit last month".

DESIGN

Rates are a table keyed by model id, and an UNKNOWN MODEL RETURNS None RATHER THAN A
GUESS. A cost tracker that silently prices an unrecognised model at some neighbour's rate
produces numbers that look authoritative and are wrong, which is worse than a blank - a
blank prompts someone to add the row.

Prices are USD per million tokens, first-party Anthropic API rates.
Source: the claude-api skill's model table, cached 2026-06-24.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Rate:
    """USD per 1M tokens."""
    input_usd: float
    output_usd: float


# Standard rates. Keep keyed by the exact model id the config passes through, since that
# string is what ends up in cost_detail and is what anyone reconciling against an invoice
# will search for.
RATES: dict[str, Rate] = {
    "claude-fable-5-1":  Rate(10.00, 50.00),
    "claude-fable-5":    Rate(10.00, 50.00),
    "claude-opus-5-5":   Rate(4.00, 20.00),
    "claude-opus-5":     Rate(5.00, 25.00),
    "claude-opus-4-8":   Rate(5.00, 25.00),
    "claude-opus-4-7":   Rate(5.00, 25.00),
    "claude-opus-4-6":   Rate(5.00, 25.00),
    "claude-sonnet-5-5": Rate(2.00, 10.00),
    # $2/$10 was announced as introductory pricing through 2026-08-31. It is now the
    # standard price: the scheduled rise to $3/$15 on 1 September was cancelled. Verified
    # against platform.claude.com/docs/en/about-claude/pricing on 2026-11-01.
    "claude-sonnet-5":   Rate(2.00, 10.00),
    "claude-sonnet-4-6": Rate(3.00, 15.00),
    # Prompts up to 100K tokens. Over that it is $0.50/$2.50, which this pipeline never
    # reaches: a classify call is a caption, a transcript and a few hundred words of
    # on-screen text.
    "claude-haiku-5-5":  Rate(0.10, 0.50),
    "claude-haiku-4-5":  Rate(1.00, 5.00),
}

# Promotional rates with an end date, applied ahead of RATES while current.
#
# Empty, and worth keeping rather than deleting. The one entry it held was Claude Sonnet 5
# at $2/$10 "through 2026-08-31", encoded so the table would revert to $3/$15 on its own
# when the promotion lapsed. The promotion did not lapse - it became the standard price,
# and the increase was cancelled - so from 1 September the fallback quietly took over and
# this module over-reported every costed call by 50% for two months. `[cost] $0.0843` on a
# real reel was actually $0.056.
#
# The lesson is about the direction of the guess, not the date. A rate that expires INTO a
# higher number is a silent, self-inflicted error with nothing to notice it; the honest
# failure mode is rate_for returning None for a model it does not know, which the rest of
# this module already handles and which shows up as "not priceable" rather than as a
# plausible wrong number.
INTRO_RATES: dict[str, tuple[Rate, date]] = {}


def rate_for(model: str, on: date | None = None) -> Rate | None:
    """Rate for a model id, or None if it is not in the table.

    `model` may carry a provider prefix ("anthropic:claude-sonnet-5"), which is the form
    classify.py and ocr.py report, so strip it.
    """
    key = (model or "").strip()
    if ":" in key:
        key = key.rsplit(":", 1)[-1]
    if not key:
        return None

    intro = INTRO_RATES.get(key)
    if intro:
        rate, until = intro
        if (on or date.today()) <= until:
            return rate

    return RATES.get(key)


@dataclass
class Usage:
    """One model call's token usage, and what it cost."""
    stage: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    # None means "not priceable" - an unknown model, or a stage that costs no money at
    # all (local faster-whisper). Distinct from 0.0, which means "priced, and free".
    usd: float | None = None

    @classmethod
    def from_response(cls, stage: str, model: str, resp) -> "Usage":
        """Build from an Anthropic Message. Tolerates a missing usage block."""
        usage = getattr(resp, "usage", None)
        # Cache reads and writes are billed differently, but this pipeline sends a fresh
        # prompt per reel and never sets cache_control, so they are always zero here.
        # Counted anyway: if caching is ever added, silently under-reporting is the
        # failure that would take longest to notice.
        raw_in = (getattr(usage, "input_tokens", 0) or 0) \
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        raw_out = getattr(usage, "output_tokens", 0) or 0
        return cls(stage=stage, model=model,
                   input_tokens=raw_in, output_tokens=raw_out,
                   usd=estimate(model, raw_in, raw_out))

    def to_dict(self) -> dict:
        return {"model": self.model, "in": self.input_tokens,
                "out": self.output_tokens, "usd": self.usd}


def estimate(model: str, input_tokens: int, output_tokens: int,
             on: date | None = None) -> float | None:
    rate = rate_for(model, on)
    if rate is None:
        return None
    return round(
        (input_tokens / 1_000_000) * rate.input_usd
        + (output_tokens / 1_000_000) * rate.output_usd,
        6,
    )


@dataclass
class Ledger:
    """Every model call made for one reel."""
    entries: list[Usage] = field(default_factory=list)

    def add(self, usage: Usage | None) -> None:
        if usage is not None:
            self.entries.append(usage)

    @property
    def total_usd(self) -> float | None:
        """None when nothing priceable ran - not 0.0.

        The difference matters on the status page: a corpus total of $0.00 reads as "this
        is free", and a blank reads as "nobody has measured this yet".
        """
        priced = [e.usd for e in self.entries if e.usd is not None]
        return round(sum(priced), 6) if priced else None

    def to_detail(self) -> dict:
        """Shape stored in reels.cost_detail. Keyed by stage; last call per stage wins.

        Stages run once per reel today. If one ever runs twice, the key collides and the
        detail under-reports while the total stays right - so the totals are summed from
        `entries`, never from this dict.
        """
        return {e.stage: e.to_dict() for e in self.entries}
