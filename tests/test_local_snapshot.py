from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import tempfile
import unittest
from pathlib import Path

from build_sample_vault import main as build_sample
from ingest import Config, ingest
from ingest.sources.local import fetch


ROOT = Path(__file__).resolve().parents[1]


class LocalSnapshotTest(unittest.TestCase):
    def test_caption_ingests_offline_with_local_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = Config(
                work_dir=root / "work",
                vault_dir=root / "vault",
                transcribe_provider="none",
                ocr_provider="none",
                classify_provider="none",
                embed_provider="none",
            )
            result = ingest(str(ROOT / "fixtures" / "local-caption.json"), cfg)

            self.assertIsNone(result.error)
            self.assertTrue(result.note_path.is_file())
            self.assertEqual(result.record.url, "https://example.invalid/reels/sample-caption")
            self.assertEqual(result.record.provenance["caption"], "local.caption")
            manifest = json.loads((cfg.work_dir / "sample-caption" / "manifest.json").read_text("utf-8"))
            self.assertEqual(manifest["url"], result.record.url)
            self.assertTrue(manifest["has_caption"])
            self.assertFalse(manifest["has_transcript"])

    def test_file_uri_resolves_manifest_relative_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "test-image.png"
            image.touch()
            manifest = root / "sample.json"
            manifest.write_text(json.dumps({"id": "relative-image", "images": [image.name]}), "utf-8")

            result = fetch(manifest.as_uri(), Config())

            self.assertEqual(result.shortcode, "relative-image")
            self.assertEqual(result.image_paths, [image])

    def test_sample_creates_notes_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "sample"
            with redirect_stdout(StringIO()):
                self.assertEqual(build_sample([str(output)]), 0)
            fixture = json.loads((ROOT / "fixtures" / "reels.sample.json").read_text("utf-8"))
            notes = list((output / "reels").glob("*.md"))
            self.assertEqual(len(notes), len(fixture))
            marker = output / "keep.txt"
            marker.write_text("keep", encoding="utf-8")

            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                build_sample([str(output)])

            self.assertEqual(marker.read_text("utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
