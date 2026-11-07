"""The embedding adapter: what it embeds, and how it declines to run.

The declining half matters more than it looks. This stage is switched on ahead of its key
being available, which is a normal intermediate state - and the difference between "not
wired up yet" (skip) and "tried and failed" (mark) is what decides whether every drain
grows a [FAIL] line that everyone learns to ignore.
"""

import os
import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace

from ingest import embed as embed_module
from ingest.embed import (BGE_QUERY_PREFIX, EMBED_DIM, PROVIDER_DEFAULT_MODEL, Embedding,
                          EmbedError, embed, embed_query, missing_credential, model_name,
                          text_for)


@dataclass
class FakeCfg:
    embed_provider: str = "voyage"
    embed_model: str = "voyage-3.5"



def record(**kw):
    base = dict(headline=None, summary=None, user_note=None, topics=[], products=[],
                places=[], on_screen_text=None, transcript=None)
    base.update(kw)
    return SimpleNamespace(**base)


class TestMissingCredential(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("VOYAGE_API_KEY", None)

    def tearDown(self):
        if self._saved is not None:
            os.environ["VOYAGE_API_KEY"] = self._saved
        else:
            os.environ.pop("VOYAGE_API_KEY", None)

    def test_reports_a_missing_key_for_a_configured_provider(self):
        msg = missing_credential(FakeCfg())
        self.assertIsNotNone(msg)
        self.assertIn("VOYAGE_API_KEY", msg)

    def test_provider_none_needs_no_credential(self):
        self.assertIsNone(missing_credential(FakeCfg(embed_provider="none")))
        self.assertIsNone(missing_credential(FakeCfg(embed_provider="")))

    def test_satisfied_once_the_key_exists(self):
        os.environ["VOYAGE_API_KEY"] = "placeholder-not-a-real-key"
        self.assertIsNone(missing_credential(FakeCfg()))

    def test_embed_is_a_no_op_when_switched_off(self):
        self.assertIsNone(embed("anything", FakeCfg(embed_provider="none")))

    def test_empty_text_never_calls_a_provider(self):
        # No key is set here, so reaching the provider would raise. It must not.
        self.assertIsNone(embed("   ", FakeCfg()))


class TestDimensionGuard(unittest.TestCase):
    def test_wrong_width_fails_with_an_explanation(self):
        with self.assertRaises(EmbedError) as ctx:
            Embedding(vector=[0.0] * 512, model="something-512d")
        msg = str(ctx.exception)
        self.assertIn("512", msg)
        self.assertIn(str(EMBED_DIM), msg)
        # Must say it is a migration, not a config change - that is the whole point.
        self.assertIn("migration", msg)

    def test_correct_width_is_accepted(self):
        e = Embedding(vector=[0.1] * EMBED_DIM, model="voyage-3.5")
        self.assertEqual(len(e.vector), EMBED_DIM)


class TestTextFor(unittest.TestCase):
    def test_leads_with_the_compressed_signals(self):
        text = text_for(record(headline="Timemore C3 review", summary="A grinder demo.",
                               user_note="content idea", transcript="hello " * 500))
        self.assertTrue(text.startswith("Timemore C3 review"))
        self.assertIn("content idea", text)

    def test_truncates_the_transcript(self):
        """A three-minute transcript would otherwise drag the vector toward
        'someone talking' and away from what the reel is about."""
        text = text_for(record(headline="Short", transcript="word " * 5000))
        self.assertLess(len(text), 2500)

    def test_empty_record_yields_nothing_to_embed(self):
        self.assertEqual(text_for(record()), "")

    def test_skips_blank_fields_without_leaving_gaps(self):
        text = text_for(record(headline="A", summary=None, user_note="B"))
        self.assertEqual(text, "A\nB")


class StubModel:
    """Stands in for a SentenceTransformer, recording what it was asked to encode.

    Injected into the module's model cache so these tests never download the real 1.3GB
    model or touch the network - the suite's whole premise is that it needs neither.
    """

    def __init__(self):
        self.seen = []

    def encode(self, text, **kw):
        self.seen.append((text, kw))
        return [0.01] * EMBED_DIM


class TestModelName(unittest.TestCase):
    def test_empty_resolves_to_the_provider_default(self):
        self.assertEqual(model_name(FakeCfg(embed_provider="local", embed_model="")),
                         PROVIDER_DEFAULT_MODEL["local"])
        self.assertEqual(model_name(FakeCfg(embed_provider="voyage", embed_model="")),
                         PROVIDER_DEFAULT_MODEL["voyage"])

    def test_explicit_model_is_respected(self):
        self.assertEqual(
            model_name(FakeCfg(embed_provider="local", embed_model="intfloat/e5-large-v2")),
            "intfloat/e5-large-v2")

    def test_catches_a_voyage_model_left_on_the_local_provider(self):
        """The mistake this two-provider setup invites: switch EMBED_PROVIDER, forget
        EMBED_MODEL. Without this the local loader tries to download a repo called
        'voyage-3.5' and fails somewhere deep in a networking stack."""
        with self.assertRaises(EmbedError) as ctx:
            model_name(FakeCfg(embed_provider="local", embed_model="voyage-3.5"))
        self.assertIn("voyage-3.5", str(ctx.exception))

    def test_catches_a_local_model_left_on_the_voyage_provider(self):
        with self.assertRaises(EmbedError):
            model_name(FakeCfg(embed_provider="voyage", embed_model="BAAI/bge-large-en-v1.5"))


class TestLocalProvider(unittest.TestCase):
    def setUp(self):
        self.cfg = FakeCfg(embed_provider="local", embed_model="")
        self.name = PROVIDER_DEFAULT_MODEL["local"]
        self.stub = StubModel()
        embed_module._LOADED[self.name] = self.stub

    def tearDown(self):
        embed_module._LOADED.pop(self.name, None)

    def test_returns_a_correctly_sized_vector(self):
        got = embed("a pour-over recipe", self.cfg)
        self.assertEqual(len(got.vector), EMBED_DIM)
        self.assertEqual(got.model, self.name)

    def test_documents_are_embedded_without_a_prefix(self):
        embed("a pour-over recipe", self.cfg)
        text, _ = self.stub.seen[-1]
        self.assertEqual(text, "a pour-over recipe")

    def test_queries_get_the_bge_instruction_prefix(self):
        """bge is trained asymmetrically. Getting this wrong is silent - results stay
        plausible and quietly get worse - which is why it is pinned here."""
        embed_query("comparison", self.cfg)
        text, _ = self.stub.seen[-1]
        self.assertTrue(text.startswith(BGE_QUERY_PREFIX))
        self.assertTrue(text.endswith("comparison"))

    def test_vectors_are_normalised(self):
        # Keeps similarity numbers comparable between the local and API providers.
        embed("anything", self.cfg)
        _, kw = self.stub.seen[-1]
        self.assertTrue(kw.get("normalize_embeddings"))

    def test_a_non_bge_local_model_gets_no_prefix(self):
        cfg = FakeCfg(embed_provider="local", embed_model="intfloat/e5-large-v2")
        embed_module._LOADED["intfloat/e5-large-v2"] = (stub := StubModel())
        try:
            embed_query("comparison", cfg)
            text, _ = stub.seen[-1]
            self.assertEqual(text, "comparison")
        finally:
            embed_module._LOADED.pop("intfloat/e5-large-v2", None)

    def test_local_never_asks_for_a_key(self):
        """Passes whether or not sentence-transformers is installed.

        The suite promises to need no optional packages, so this asserts the invariant
        that holds either way: the local provider may report a missing PACKAGE, but it
        must never demand a key.
        """
        saved = os.environ.pop("VOYAGE_API_KEY", None)
        try:
            self.assertNotIn("VOYAGE_API_KEY", missing_credential(self.cfg) or "")
        finally:
            if saved is not None:
                os.environ["VOYAGE_API_KEY"] = saved

    def test_model_is_loaded_once_and_reused(self):
        """A 1.3GB load per call would turn a one-minute backfill into hours."""
        before = embed_module._LOADED[self.name]
        embed("one", self.cfg)
        embed("two", self.cfg)
        self.assertIs(embed_module._LOADED[self.name], before)
        self.assertEqual(len(self.stub.seen), 2)


if __name__ == "__main__":
    unittest.main()
