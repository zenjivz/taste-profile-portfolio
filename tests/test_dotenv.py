"""Tests for the .env loader.

This file holds the Supabase service-role key and the Instagram cookie path, so the
loader's contracts matter: real env vars must win (so a one-off override works), and
nothing may be echoed.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingest.config import load_dotenv


class TestLoadDotenv(unittest.TestCase):
    def setUp(self):
        self._saved = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._saved)

    def _write(self, body: str) -> Path:
        d = Path(tempfile.mkdtemp())
        p = d / ".env"
        p.write_text(body, encoding="utf-8")
        return p

    def test_missing_file_is_not_an_error(self):
        self.assertEqual(load_dotenv(Path(tempfile.mkdtemp()) / ".env"), 0)

    def test_basic_parse(self):
        p = self._write("TP_A=1\nTP_B=hello world\n")
        self.assertEqual(load_dotenv(p), 2)
        self.assertEqual(os.environ["TP_A"], "1")
        self.assertEqual(os.environ["TP_B"], "hello world")

    def test_skips_comments_and_blanks(self):
        p = self._write("# a comment\n\n  \nTP_C=3\n")
        self.assertEqual(load_dotenv(p), 1)

    def test_strips_matching_quotes_only(self):
        p = self._write("TP_D=\"quoted\"\nTP_E='single'\nTP_F=un\"even\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_D"], "quoted")
        self.assertEqual(os.environ["TP_E"], "single")
        self.assertEqual(os.environ["TP_F"], 'un"even')

    def test_handles_export_prefix(self):
        p = self._write("export TP_G=7\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_G"], "7")

    def test_value_containing_equals_survives(self):
        # Base64-ish secrets and connection strings routinely contain '='.
        p = self._write("TP_H=abc=def==\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_H"], "abc=def==")

    def test_real_env_wins_by_default(self):
        os.environ["TP_I"] = "from-shell"
        p = self._write("TP_I=from-file\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_I"], "from-shell")

    def test_override_flips_precedence(self):
        os.environ["TP_J"] = "from-shell"
        p = self._write("TP_J=from-file\n")
        load_dotenv(p, override=True)
        self.assertEqual(os.environ["TP_J"], "from-file")

    def test_strips_inline_comments(self):
        # Regression: .env.example documents settings with trailing comments, and a
        # copied .env inherits them. Taking the comment as part of the value crashed
        # float() at import time on the first real .env.
        p = self._write("TP_SCENE=0.25        # lower = more frames = more cost\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_SCENE"], "0.25")
        self.assertEqual(float(os.environ["TP_SCENE"]), 0.25)

    def test_hash_without_leading_space_is_part_of_value(self):
        # Secrets and passwords legitimately contain '#'.
        p = self._write("TP_PW=abc#def\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_PW"], "abc#def")

    def test_quoted_value_keeps_hash_and_spacing(self):
        p = self._write('TP_Q="keep # this"   # but not this\n')
        load_dotenv(p)
        self.assertEqual(os.environ["TP_Q"], "keep # this")

    def test_empty_value(self):
        p = self._write("TP_EMPTY=\nTP_EMPTY2=   # just a comment\n")
        load_dotenv(p)
        self.assertEqual(os.environ["TP_EMPTY"], "")
        self.assertEqual(os.environ["TP_EMPTY2"], "")

    def test_leading_hash_needs_quoting(self):
        """Documented tradeoff: a bare leading '#' reads as a comment, not a value."""
        p = self._write('TP_HEX=#fff\nTP_HEXQ="#fff"\n')
        load_dotenv(p)
        self.assertEqual(os.environ["TP_HEX"], "")
        self.assertEqual(os.environ["TP_HEXQ"], "#fff")

    def test_real_example_file_parses(self):
        """.env.example must survive its own loader - it is what users copy."""
        from ingest.config import REPO_ROOT
        example = REPO_ROOT / ".env.example"
        self.assertTrue(example.is_file(), ".env.example is missing")
        n = load_dotenv(example, override=True)
        self.assertGreater(n, 0)
        # Every numeric setting documented in the example must actually parse.
        float(os.environ["SCENE_THRESHOLD"])
        int(os.environ["MAX_FRAMES"])
        float(os.environ["FALLBACK_INTERVAL_S"])

    def test_ignores_malformed_lines(self):
        p = self._write("no equals sign here\nTP_K=ok\n")
        self.assertEqual(load_dotenv(p), 1)
        self.assertEqual(os.environ["TP_K"], "ok")


if __name__ == "__main__":
    unittest.main()
