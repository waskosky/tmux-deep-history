from __future__ import annotations

import unittest

from tmux_deep_history.normalizer import TranscriptNormalizer


class TranscriptNormalizerTests(unittest.TestCase):
    def normalize(self, *chunks: bytes) -> bytes:
        normalizer = TranscriptNormalizer()
        output = b"".join(normalizer.feed(chunk) for chunk in chunks)
        return output + normalizer.finish()

    def test_strips_color_and_resolves_carriage_return(self) -> None:
        result = self.normalize(b"hello\nprogress 1\rprogress 2\n\x1b[31mred\x1b[0m\n")
        self.assertEqual(result, b"hello\nprogress 2\nred\n")

    def test_escape_sequences_may_span_chunks(self) -> None:
        result = self.normalize(b"a\x1b[3", b"1mred\x1b]0;title", b"\x07\x1b[0m\n")
        self.assertEqual(result, b"ared\n")

    def test_utf8_may_span_chunks(self) -> None:
        snowman = "☃".encode()
        result = self.normalize(b"x" + snowman[:1], snowman[1:] + b"y\n")
        self.assertEqual(result, "x☃y\n".encode())

    def test_horizontal_cursor_and_erase(self) -> None:
        result = self.normalize(b"abcdef\r\x1b[3CXY\x1b[K\n")
        self.assertEqual(result, b"abcXY\n")

    def test_backspace_overwrites(self) -> None:
        result = self.normalize(b"abc\bX\n")
        self.assertEqual(result, b"abX\n")


if __name__ == "__main__":
    unittest.main()
