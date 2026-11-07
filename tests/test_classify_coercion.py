"""A bare string where the schema declares an array must not become one label per letter.

Real incident: the classifier returned "PRODUCTIVITY" and "CRAFT" as strings rather than
single-element arrays. The list comprehension iterated them, and fifteen clusters named
A, C, D, F, I, O, P, R, T, U, V, Y entered the taxonomy. The pipeline reported success,
the suite passed, and the rows looked populated - it surfaced only when a shape check
counted singleton clusters.

These tests exercise the coercion through classify() with a stubbed client, so they cover
the real call path rather than a re-implementation of it.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from unittest import mock

from ingest import classify as classify_mod
from ingest.config import Config


@dataclass
class _Block:
    input: dict
    type: str = "tool_use"


def _run(payload: dict):
    """Call classify() with a stubbed Anthropic client returning `payload`."""
    fake = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kw: SimpleNamespace(content=[_Block(input=payload)])
        )
    )
    cfg = Config(classify_provider="anthropic")
    cfg.classify_provider = "anthropic"
    with mock.patch.object(classify_mod, "anthropic", create=True), \
         mock.patch("anthropic.Anthropic", return_value=fake):
        return classify_mod.classify(
            caption="a caption that provides signal",
            transcript=None,
            on_screen=None,
            vocabulary=["Editing"],
            cfg=cfg,
        )


class Coercion(unittest.TestCase):
    def test_bare_string_becomes_one_label_not_one_per_letter(self):
        res = _run({"subject": "Productivity", "craft": [], "products": [],
                    "places": [], "headline": "x", "summary": "y"})
        self.assertEqual(res.subject, ["Productivity"])
        self.assertEqual(res.topics, ["Productivity"])

    def test_the_exact_incident_shape(self):
        res = _run({"subject": "PRODUCTIVITY", "craft": "CRAFT", "products": [],
                    "places": [], "headline": "x", "summary": "y"})
        self.assertEqual(res.topics, ["PRODUCTIVITY", "CRAFT"])
        self.assertTrue(all(len(t) > 1 for t in res.topics), res.topics)

    def test_normal_arrays_are_unaffected(self):
        res = _run({"subject": ["Travel"], "craft": ["Editing"], "products": ["Sony A7"],
                    "places": ["Paris, France"], "headline": "x", "summary": "y"})
        self.assertEqual(res.topics, ["Travel", "Editing"])
        self.assertEqual(res.products, ["Sony A7"])
        self.assertEqual(res.places, ["Paris, France"])

    def test_non_string_members_are_dropped(self):
        res = _run({"subject": ["Travel", None, 42, {"a": 1}, "  "], "craft": [],
                    "products": [], "places": [], "headline": "x", "summary": "y"})
        self.assertEqual(res.topics, ["Travel"])

    def test_wrong_type_entirely_yields_nothing(self):
        res = _run({"subject": {"not": "a list"}, "craft": 7, "products": None,
                    "places": [], "headline": "x", "summary": "y"})
        self.assertEqual(res.topics, [])
        self.assertEqual(res.products, [])

    def test_empty_string_does_not_become_a_label(self):
        res = _run({"subject": "", "craft": "   ", "products": [], "places": [],
                    "headline": "x", "summary": "y"})
        self.assertEqual(res.topics, [])


if __name__ == "__main__":
    unittest.main()
