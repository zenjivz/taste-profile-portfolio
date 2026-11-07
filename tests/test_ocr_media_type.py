"""Image bytes must be identified by content, never by filename.

Real incident: Instagram served a carousel as WebP, carousel.download_slides wrote every
slide as slide_NNN.jpg, and _vision declared image/jpeg to match the name. The API compared
the declared type against the actual bytes and rejected the whole request -

    messages.0.content.1.image.source.base64: <media type mismatch>

- failing the entire reel. Twenty readable slides lost to a filename.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ingest.frames import Keyframe
from ingest.ocr import OCRError, _media_type, _vision
from ingest.config import Config

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32
# RIFF, 4-byte size, WEBP - the exact shape found on disk.
WEBP = b"RIFF" + b"\xee\xc6\x01\x00" + b"WEBP" + b"VP8X" + b"\x00" * 24


class MediaType(unittest.TestCase):
    def test_jpeg(self):
        self.assertEqual(_media_type(JPEG), "image/jpeg")

    def test_png(self):
        self.assertEqual(_media_type(PNG), "image/png")

    def test_gif(self):
        self.assertEqual(_media_type(GIF), "image/gif")

    def test_webp_the_incident_format(self):
        self.assertEqual(_media_type(WEBP), "image/webp")

    def test_riff_that_is_not_webp_is_rejected(self):
        """A WAV is also RIFF; only the WEBP marker at offset 8 makes it an image."""
        wav = b"RIFF" + b"\x00\x00\x01\x00" + b"WAVE" + b"\x00" * 24
        self.assertIsNone(_media_type(wav))

    def test_empty_and_garbage_are_rejected(self):
        self.assertIsNone(_media_type(b""))
        self.assertIsNone(_media_type(b"not an image at all"))

    def test_truncated_riff_does_not_raise(self):
        self.assertIsNone(_media_type(b"RIFF"))


class VisionGuard(unittest.TestCase):
    """_vision must degrade to a skipped frame, never to a 400."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.cfg = Config()

    def tearDown(self):
        self._tmp.cleanup()

    def _frame(self, name: str, data: bytes) -> Keyframe:
        p = self.dir / name
        p.write_bytes(data)
        return Keyframe(p, None)

    def test_all_frames_unusable_raises_a_named_error_not_an_api_call(self):
        frames = [self._frame("a.jpg", b""), self._frame("b.jpg", b"junk")]
        with self.assertRaises(OCRError) as ctx:
            _vision(frames, self.cfg)
        msg = str(ctx.exception)
        self.assertIn("no usable keyframes", msg)
        self.assertIn("empty file", msg)
        self.assertIn("unrecognised image format", msg)

    def test_oversized_frame_is_named_in_the_error(self):
        frames = [self._frame("big.jpg", JPEG[:3] + b"\x00" * (5 * 1024 * 1024 + 1))]
        with self.assertRaises(OCRError) as ctx:
            _vision(frames, self.cfg)
        self.assertIn("exceeds the 5MB limit", str(ctx.exception))

    def test_missing_file_is_skipped_not_raised_through(self):
        frames = [Keyframe(self.dir / "gone.jpg", None)]
        with self.assertRaises(OCRError) as ctx:
            _vision(frames, self.cfg)
        self.assertIn("unreadable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
